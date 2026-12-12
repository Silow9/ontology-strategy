"""Per-node data views served through Cube or a SQL database, configured by ``data_binding``."""

from __future__ import annotations

import asyncio
from typing import Any, NoReturn, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel

from ..cube_client import (
    BINDING_PROPERTY,
    DEFAULT_ROW_LIMIT,
    MAX_ROW_LIMIT,
    CubeClient,
    CubeError,
    bounded_query,
    result_columns,
    validate_binding,
)
from ..dependencies import get_session
from ..node_sql_store import NodeSqlStore, resolve_node_sql_path
from ..session import GraphSession

router = APIRouter(prefix="/api/node-data", tags=["node-data"])


class BindingUpdate(BaseModel):
    node_id: str
    binding: Optional[dict[str, Any]] = None


class ViewQuery(BaseModel):
    node_id: str
    view_id: str


def get_cube_client(request: Request) -> CubeClient:
    override = getattr(request.app.state, "cube_client", None)
    if override is not None:
        return override
    store = getattr(request.app.state, "cube_settings", None)
    return store.client() if store is not None else CubeClient.from_env()


def get_node_sql_store(request: Request) -> NodeSqlStore:
    store = getattr(request.app.state, "node_sql_store", None)
    if store is None:
        store = NodeSqlStore(resolve_node_sql_path())
        request.app.state.node_sql_store = store
    return store


def _graph_key(request: Request) -> str:
    library = getattr(request.app.state, "graph_library", None)
    active = library.active() if library is not None else None
    if isinstance(active, dict) and active.get("id"):
        return str(active["id"])
    return "session"


def _attach_sql_connection(
    request: Request,
    session: GraphSession,
    node_id: str,
    binding: Optional[dict[str, Any]],
) -> Optional[dict[str, Any]]:
    """Move a connection out of the graph property and attach the stored one."""
    if not binding or binding.get("source") != "sql":
        return binding
    store = get_node_sql_store(request)
    graph_id = _graph_key(request)
    embedded = binding.get("connection")
    if isinstance(embedded, dict):
        store.put(graph_id, node_id, embedded)
        stored = {key: value for key, value in binding.items() if key != "connection"}
        session.set_node_property(node_id, BINDING_PROPERTY, stored)
        binding = stored
    saved = store.get(graph_id, node_id)
    if saved is None:
        return binding
    return {**binding, "connection": saved}


def _raise(status_code: int, code: str, message: str) -> NoReturn:
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _raise_cube(error: CubeError) -> NoReturn:
    _raise(error.status_code, error.code, error.message)


def _node_binding(session: GraphSession, node_id: str) -> Optional[dict[str, Any]]:
    node = session.get_node(node_id)
    if node is None:
        _raise(status.HTTP_404_NOT_FOUND, "node_not_found", f"Node '{node_id}' was not found.")
    raw = (node.get("properties") or {}).get(BINDING_PROPERTY)
    if raw is None:
        return None
    try:
        return validate_binding(raw)
    except ValueError as exc:
        _raise(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_binding", str(exc))


@router.get("/status")
def cube_status(cube: CubeClient = Depends(get_cube_client)) -> dict[str, Any]:
    return {"configured": cube.configured}


@router.get("/cubes")
async def list_cubes(cube: CubeClient = Depends(get_cube_client)) -> dict[str, Any]:
    try:
        meta = await cube.meta()
    except CubeError as error:
        _raise_cube(error)

    def members(items: Any) -> list[dict[str, Any]]:
        return [
            {"name": item.get("name"), "title": item.get("shortTitle") or item.get("title"), "type": item.get("type")}
            for item in items or []
            if isinstance(item, dict) and item.get("name")
        ]

    cubes = [
        {
            "name": item.get("name"),
            "title": item.get("title"),
            "measures": members(item.get("measures")),
            "dimensions": members(item.get("dimensions")),
        }
        for item in meta.get("cubes") or []
        if isinstance(item, dict) and item.get("name")
    ]
    return {"cubes": cubes}


@router.get("/binding")
def read_binding(
    request: Request,
    node_id: str = Query(...),
    session: GraphSession = Depends(get_session),
) -> dict[str, Any]:
    binding = _attach_sql_connection(request, session, node_id, _node_binding(session, node_id))
    return {"node_id": node_id, "binding": binding}


@router.put("/binding")
def write_binding(
    body: BindingUpdate,
    request: Request,
    session: GraphSession = Depends(get_session),
) -> dict[str, Any]:
    binding = None
    if body.binding is not None:
        try:
            binding = validate_binding(body.binding)
        except ValueError as exc:
            _raise(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_binding", str(exc))
    store = get_node_sql_store(request)
    graph_id = _graph_key(request)
    if binding and binding.get("source") == "sql":
        connection = binding.pop("connection", None)
        if connection is None and store.get(graph_id, body.node_id) is None:
            _raise(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_binding", "SQL binding needs a connection.")
        if connection is not None:
            connection = store.put(graph_id, body.node_id, connection)
        else:
            connection = store.get(graph_id, body.node_id)
    else:
        store.delete(graph_id, body.node_id)
        connection = None
    try:
        changed = session.set_node_property(body.node_id, BINDING_PROPERTY, binding)
    except KeyError:
        _raise(status.HTTP_404_NOT_FOUND, "node_not_found", f"Node '{body.node_id}' was not found.")
    public = dict(binding) if binding else None
    if public is not None and connection is not None:
        public["connection"] = connection
    return {"node_id": body.node_id, "binding": public, "changed": changed}


async def run_view_query(
    binding: dict[str, Any],
    view: dict[str, Any],
    cube: CubeClient,
    *,
    row_limit: Optional[int] = None,
    probe_extra: bool = False,
) -> tuple[list[dict[str, Any]], list[Any], int, bool]:
    source = (binding or {}).get("source") or "cube"
    capped_limit = None if row_limit is None else max(1, min(row_limit, MAX_ROW_LIMIT))
    runners = {
        "cube": lambda: _query_cube(cube, view, row_limit=capped_limit, probe_extra=probe_extra),
        "sql": lambda: _query_sql(
            binding.get("connection"),
            view,
            row_limit=DEFAULT_ROW_LIMIT if capped_limit is None else capped_limit,
            probe_extra=probe_extra,
        ),
    }
    runner = runners.get(source)
    if runner is None:
        _raise(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_binding", f"Unsupported binding source '{source}'.")
    return await runner()


@router.post("/query")
async def query_view(
    body: ViewQuery,
    request: Request,
    session: GraphSession = Depends(get_session),
    cube: CubeClient = Depends(get_cube_client),
) -> dict[str, Any]:
    binding = _attach_sql_connection(request, session, body.node_id, _node_binding(session, body.node_id))
    view = next((item for item in (binding or {}).get("views", []) if item["id"] == body.view_id), None)
    if view is None:
        _raise(status.HTTP_404_NOT_FOUND, "view_not_found", f"Node '{body.node_id}' has no data view '{body.view_id}'.")

    columns, rows, limit, _truncated = await run_view_query(binding or {}, view, cube)
    return {
        "node_id": body.node_id,
        "view": {"id": view["id"], "label": view["label"]},
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "limit": limit,
    }


async def _query_cube(
    cube: CubeClient,
    view: dict[str, Any],
    *,
    row_limit: Optional[int] = None,
    probe_extra: bool = False,
) -> tuple[list[dict[str, Any]], list[Any], int, bool]:
    query = bounded_query(view["query"])
    target_limit = query["limit"] if row_limit is None else min(query["limit"], row_limit)
    fetch_limit = min(target_limit + 1, MAX_ROW_LIMIT) if probe_extra else target_limit
    query["limit"] = fetch_limit
    try:
        result = await cube.load(query)
    except CubeError as error:
        _raise_cube(error)
    raw_rows = list(result.get("data") or [])
    truncated = len(raw_rows) > target_limit
    rows = raw_rows[:target_limit]
    return result_columns(query, result.get("annotation") or {}), rows, target_limit, truncated


def _sql_columns(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys: list[str] = []
    for row in rows:
        for key in row:
            if key not in keys:
                keys.append(str(key))
    return [{"key": key, "title": key, "type": "string"} for key in keys]


def _public_db_message(exc: Exception, password: str) -> str:
    message = str(exc) or exc.__class__.__name__
    if password:
        message = message.replace(password, "******")
    return message


def _query_sql_sync(
    connection: dict[str, Any],
    view: dict[str, Any],
    *,
    row_limit: int = DEFAULT_ROW_LIMIT,
    probe_extra: bool = False,
) -> tuple[list[dict[str, Any]], list[Any], int, bool]:
    from ...ingest.db_ingestor import DBIngestor
    from ...utils.exceptions import ProcessingError
    from ..source_ingest import SourceIngestError, sql_connection

    try:
        url = sql_connection(connection)
    except SourceIngestError as exc:
        _raise(exc.status_code, "sql_query_failed", exc.detail)
    limit = max(1, min(row_limit, MAX_ROW_LIMIT))
    fetch_limit = limit + 1 if probe_extra else limit
    ingestor = DBIngestor()
    query = str(view.get("query") or "").strip()
    try:
        raw_rows = ingestor.execute_query(url, query) if query else ingestor.export_table(url, view["table"], limit=fetch_limit).rows
    except (ProcessingError, SourceIngestError) as exc:
        _raise(502, "sql_query_failed", _public_db_message(exc, str(connection.get("password") or "")))
    raw_list = list(raw_rows)
    cap = limit if probe_extra else MAX_ROW_LIMIT
    truncated = len(raw_list) > cap
    rows = raw_list[:cap]
    return _sql_columns(rows), rows, limit, truncated


async def _query_sql(
    connection: Optional[dict[str, Any]],
    view: dict[str, Any],
    *,
    row_limit: int = DEFAULT_ROW_LIMIT,
    probe_extra: bool = False,
) -> tuple[list[dict[str, Any]], list[Any], int, bool]:
    if not connection:
        _raise(status.HTTP_422_UNPROCESSABLE_ENTITY, "sql_not_configured", "This node has no saved database connection.")
    return await asyncio.to_thread(_query_sql_sync, connection, view, row_limit=row_limit, probe_extra=probe_extra)
