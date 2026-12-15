import assert from "node:assert/strict";
import test from "node:test";

import { JSDOM } from "jsdom";
import React from "react";

(globalThis as typeof globalThis & { React: typeof React }).React = React;
const dom = new JSDOM("<!doctype html><html><body></body></html>", {
  url: "http://localhost",
});
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  HTMLElement: dom.window.HTMLElement,
  Node: dom.window.Node,
  localStorage: dom.window.localStorage,
});
Object.defineProperty(globalThis, "navigator", {
  configurable: true,
  value: dom.window.navigator,
});
window.matchMedia = () => ({
  matches: true,
  media: "(prefers-reduced-motion: reduce)",
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent() { return false; },
});

const { cleanup, fireEvent, render, waitFor } = await import("@testing-library/react");
const { setLocale } = await import("../src/i18n/index.ts");
const { DocumentsWorkspace } = await import("../src/workspaces/DocumentsWorkspace/DocumentsWorkspace.tsx");

setLocale("zh");

const libraryId = "a".repeat(32);
const calls: { method: string; url: string; body?: string }[] = [];

const libraries = {
  active_id: libraryId,
  libraries: [{
    id: libraryId,
    name: "合同库",
    graph_id: null,
    graph_name: "合同图谱",
    document_count: 2,
    active: true,
    description: "",
    created_at: "2026-11-20T08:00:00.000Z",
    updated_at: "2026-11-20T08:15:00.000Z",
  }],
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

test.afterEach(() => {
  cleanup();
  calls.length = 0;
  libraries.active_id = libraryId;
  libraries.libraries.splice(0, libraries.libraries.length, {
    id: libraryId,
    name: "合同库",
    graph_id: null,
    graph_name: "合同图谱",
    document_count: 2,
    active: true,
    description: "",
    created_at: "2026-11-20T08:00:00.000Z",
    updated_at: "2026-11-20T08:15:00.000Z",
  });
});

test("library cards expose edit, delete, and the modification time", async () => {
  window.confirm = () => true;
  const fetchMock = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ method, url, body });
    if (url.includes("/api/document-libraries/") && method === "PUT") {
      const payload = JSON.parse(body ?? "{}") as { name: string; description?: string };
      libraries.libraries[0].name = payload.name;
      libraries.libraries[0].description = payload.description ?? libraries.libraries[0].description;
      libraries.libraries[0].updated_at = "2026-11-20T09:00:00.000Z";
      return json({ ...libraries.libraries[0] });
    }
    if (url.includes("/api/document-libraries/") && method === "DELETE") {
      libraries.libraries.splice(0, libraries.libraries.length);
      return json({ status: "deleted", id: libraryId });
    }
    if (url.includes("/api/document-libraries")) return json(libraries);
    if (url.includes("/api/documents/build-options")) {
      return json({ methods: [{ id: "pattern", available: true }], default: "pattern" });
    }
    if (url.includes("/api/documents/build-status")) {
      return json({ active: false, document_id: null, steps: [] });
    }
    if (url.includes("/api/documents")) return json({ documents: [] });
    return json({ detail: "missing" }, 404);
  };
  window.fetch = fetchMock;
  globalThis.fetch = fetchMock;

  const view = render(<DocumentsWorkspace />);
  assert.ok(await view.findByText("合同库"));
  assert.ok(view.getByText(/修改于/));
  assert.ok(view.getByRole("button", { name: "编辑" }));
  assert.ok(view.getByRole("button", { name: "删除" }));

  fireEvent.click(view.getByRole("button", { name: "编辑" }));
  assert.ok(view.getByRole("dialog", { name: "重命名" }));
  const name = view.getByLabelText("名称") as HTMLInputElement;
  const description = view.getByLabelText("描述") as HTMLTextAreaElement;
  assert.equal(name.value, "合同库");
  fireEvent.change(name, { target: { value: "采购库" } });
  fireEvent.change(description, { target: { value: "采购合同和供应商" } });
  fireEvent.click(view.getByRole("button", { name: "保存" }));

  await waitFor(() => {
    assert.ok(calls.some((call) => call.method === "PUT" && call.body?.includes("采购库") && call.body?.includes("采购合同和供应商")));
  });
  assert.ok(await view.findByText("采购库"));
  assert.ok(view.getByText("采购合同和供应商"));
  assert.equal(view.queryByRole("dialog"), null);
  assert.equal(calls.some((call) => call.url.includes("/activate")), false);

  fireEvent.click(view.getByRole("button", { name: "删除" }));
  assert.ok(view.getByRole("dialog", { name: "删除集成库" }));
  assert.ok(view.getByText("确定删除集成库「采购库」吗？其中的文件会一并移除。"));
  fireEvent.click(view.getByRole("button", { name: "取消" }));
  await waitFor(() => {
    assert.equal(view.queryByRole("dialog"), null);
  });
  assert.equal(calls.some((call) => call.method === "DELETE"), false);

  fireEvent.click(view.getByRole("button", { name: "删除" }));
  fireEvent.click(view.getByRole("button", { name: "确认删除" }));
  await waitFor(() => {
    assert.ok(calls.some((call) => call.method === "DELETE" && call.url.includes(libraryId)));
  });
  await waitFor(() => {
    assert.equal(view.queryByText("采购库"), null);
  });
});

test("library page fetches other sources into the open library", async () => {
  const fetchMock = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ method, url, body });
    if (url.includes("/api/documents/source-kinds")) {
      return json({ kinds: [{ id: "web", missing: [] }, { id: "repo", missing: ["GitPython"] }] });
    }
    if (url.includes("/api/documents/ingest-source")) return json({ document: { id: "b".repeat(32) } });
    if (url.includes("/api/document-libraries")) return json(libraries);
    if (url.includes("/api/documents/build-options")) {
      return json({ methods: [{ id: "pattern", available: true }], default: "pattern" });
    }
    if (url.includes("/api/documents/build-status")) {
      return json({ active: false, document_id: null, steps: [] });
    }
    if (url.includes("/api/documents")) return json({ documents: [] });
    return json({ detail: "missing" }, 404);
  };
  window.fetch = fetchMock;
  globalThis.fetch = fetchMock;

  const view = render(<DocumentsWorkspace />);
  fireEvent.click(await view.findByText("合同库"));
  assert.ok(await view.findByText("其他来源"));
  await waitFor(() => {
    assert.match(view.getByRole("button", { name: "Git 仓库" }).getAttribute("title") ?? "", /GitPython/);
  });

  fireEvent.click(view.getByRole("button", { name: "网页" }));
  fireEvent.change(view.getByLabelText("URL"), { target: { value: "https://example.com" } });
  fireEvent.click(view.getByRole("button", { name: "拉取到集成库" }));

  await waitFor(() => {
    const call = calls.find((entry) => entry.method === "POST" && entry.url.includes("/api/documents/ingest-source"));
    assert.ok(call);
    const payload = JSON.parse(call.body ?? "{}") as { kind: string; library_id: string; params: Record<string, string> };
    assert.equal(payload.kind, "web");
    assert.equal(payload.library_id, libraryId);
    assert.equal(payload.params.url, "https://example.com");
    assert.equal(payload.params.mode, "url");
  });
});

test("sql source picks a database type and fills its default port", async () => {
  const fetchMock = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ method, url, body });
    if (url.includes("/api/documents/source-kinds")) return json({ kinds: [{ id: "sql", missing: [] }] });
    if (url.includes("/api/documents/ingest-source")) return json({ document: { id: "b".repeat(32) } });
    if (url.includes("/api/document-libraries")) return json(libraries);
    if (url.includes("/api/documents/build-options")) {
      return json({ methods: [{ id: "pattern", available: true }], default: "pattern" });
    }
    if (url.includes("/api/documents/build-status")) {
      return json({ active: false, document_id: null, steps: [] });
    }
    if (url.includes("/api/documents")) return json({ documents: [] });
    return json({ detail: "missing" }, 404);
  };
  window.fetch = fetchMock;
  globalThis.fetch = fetchMock;

  const view = render(<DocumentsWorkspace />);
  fireEvent.click(await view.findByText("合同库"));
  fireEvent.click(await view.findByRole("button", { name: "SQL 数据库" }));
  assert.equal((view.getByLabelText("数据库类型") as HTMLSelectElement).value, "postgresql");
  assert.equal((view.getByLabelText("端口") as HTMLInputElement).value, "5432");

  fireEvent.change(view.getByLabelText("数据库类型"), { target: { value: "mysql" } });
  assert.equal((view.getByLabelText("端口") as HTMLInputElement).value, "3306");
  fireEvent.change(view.getByLabelText("数据库类型"), { target: { value: "mssql" } });
  assert.equal((view.getByLabelText("端口") as HTMLInputElement).value, "1433");
  fireEvent.change(view.getByLabelText("数据库类型"), { target: { value: "oracle" } });
  assert.equal((view.getByLabelText("端口") as HTMLInputElement).value, "1521");

  fireEvent.change(view.getByLabelText("主机"), { target: { value: "db.internal" } });
  fireEvent.change(view.getByLabelText("用户名"), { target: { value: "reader" } });
  fireEvent.change(view.getByLabelText("密码"), { target: { value: "secret" } });
  fireEvent.change(view.getByLabelText("数据库名"), { target: { value: "plant" } });
  fireEvent.click(view.getByRole("button", { name: "拉取到集成库" }));

  await waitFor(() => {
    const call = calls.find((entry) => entry.method === "POST" && entry.url.includes("/api/documents/ingest-source"));
    assert.ok(call);
    const payload = JSON.parse(call.body ?? "{}") as { kind: string; params: Record<string, string> };
    assert.equal(payload.kind, "sql");
    assert.equal(payload.params.db_type, "oracle");
    assert.equal(payload.params.host, "db.internal");
    assert.equal(payload.params.port, "1521");
    assert.equal(payload.params.username, "reader");
    assert.equal(payload.params.password, "secret");
    assert.equal(payload.params.database, "plant");
  });
});

test("detail page menu edits and deletes the open library", async () => {
  window.confirm = () => true;
  const fetchMock = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ method, url, body });
    if (url.includes("/api/document-libraries/") && method === "PUT") {
      const payload = JSON.parse(body ?? "{}") as { name: string; description?: string };
      libraries.libraries[0].name = payload.name;
      libraries.libraries[0].description = payload.description ?? libraries.libraries[0].description;
      return json({ ...libraries.libraries[0] });
    }
    if (url.includes("/api/document-libraries/") && method === "DELETE") {
      libraries.libraries.splice(0, libraries.libraries.length);
      return json({ status: "deleted", id: libraryId });
    }
    if (url.includes("/api/document-libraries")) return json(libraries);
    if (url.includes("/api/documents/build-options")) {
      return json({ methods: [{ id: "pattern", available: true }], default: "pattern" });
    }
    if (url.includes("/api/documents/build-status")) {
      return json({ active: false, document_id: null, steps: [] });
    }
    if (url.includes("/api/documents")) return json({ documents: [] });
    return json({ detail: "missing" }, 404);
  };
  window.fetch = fetchMock;
  globalThis.fetch = fetchMock;

  const view = render(<DocumentsWorkspace />);
  fireEvent.click(await view.findByText("合同库"));
  assert.ok(await view.findByRole("button", { name: "返回集成库" }));
  assert.equal(view.queryByRole("menuitem", { name: "编辑" }), null);

  fireEvent.click(view.getByRole("button", { name: "集成库操作" }));
  fireEvent.click(view.getByRole("menuitem", { name: "编辑" }));
  assert.ok(view.getByRole("dialog", { name: "重命名" }));
  fireEvent.click(view.getByRole("button", { name: "关闭" }));
  await waitFor(() => {
    assert.equal(view.queryByRole("dialog"), null);
  });

  fireEvent.click(view.getByRole("button", { name: "集成库操作" }));
  fireEvent.click(view.getByRole("menuitem", { name: "删除" }));
  assert.ok(view.getByRole("dialog", { name: "删除集成库" }));
  fireEvent.click(view.getByRole("button", { name: "确认删除" }));
  await waitFor(() => {
    assert.ok(calls.some((call) => call.method === "DELETE" && call.url.includes(libraryId)));
  });
  await waitFor(() => {
    assert.equal(view.queryByRole("button", { name: "返回集成库" }), null);
  });
});

test("creating a library stays on the gallery for later and opens the library for right now", async () => {
  let createdCount = 0;
  const fetchMock = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ method, url, body });
    if (url.includes("/activate") && method === "POST") {
      const id = url.split("/api/document-libraries/")[1]?.split("/")[0] ?? "";
      libraries.active_id = id;
      const library = libraries.libraries.find((item) => item.id === id);
      return json(library ?? { detail: "missing" }, library ? 200 : 404);
    }
    if (url.includes("/api/document-libraries") && method === "POST") {
      createdCount += 1;
      const payload = JSON.parse(body ?? "{}") as { name: string };
      const created = {
        id: createdCount === 1 ? "b".repeat(32) : "c".repeat(32),
        name: payload.name,
        graph_id: null,
        graph_name: null,
        document_count: 0,
        active: true,
        description: "",
        created_at: "2026-11-21T08:00:00.000Z",
        updated_at: "2026-11-21T08:00:00.000Z",
      };
      libraries.libraries.push(created);
      libraries.active_id = created.id;
      return json(created);
    }
    if (url.includes("/api/document-libraries")) return json(libraries);
    if (url.includes("/api/documents/build-options")) {
      return json({ methods: [{ id: "pattern", available: true }], default: "pattern" });
    }
    if (url.includes("/api/documents/build-status")) {
      return json({ active: false, document_id: null, steps: [] });
    }
    if (url.includes("/api/documents")) return json({ documents: [] });
    return json({ detail: "missing" }, 404);
  };
  window.fetch = fetchMock;
  globalThis.fetch = fetchMock;

  const view = render(<DocumentsWorkspace />);
  fireEvent.click(await view.findByRole("button", { name: "创建新的集成库" }));
  assert.ok(view.getByRole("dialog", { name: "创建新的集成库" }));
  assert.ok(view.getByText("是否现在载入文件？"));
  const later = view.getByRole("button", { name: "稍后" }) as HTMLButtonElement;
  const now = view.getByRole("button", { name: "现在载入" }) as HTMLButtonElement;
  assert.equal(later.disabled, true);
  assert.equal(now.disabled, true);

  fireEvent.change(view.getByLabelText("名称"), { target: { value: "采购库" } });
  fireEvent.click(view.getByRole("button", { name: "稍后" }));
  await waitFor(() => {
    assert.ok(calls.some((call) => call.method === "POST" && call.body?.includes("采购库")));
  });
  await waitFor(() => {
    assert.equal(view.queryByRole("dialog"), null);
  });
  assert.ok(view.getByText("采购库"));
  assert.equal(view.queryByRole("button", { name: "返回集成库" }), null);

  fireEvent.click(view.getByRole("button", { name: "创建新的集成库" }));
  fireEvent.change(view.getByLabelText("名称"), { target: { value: "销售库" } });
  fireEvent.click(view.getByRole("button", { name: "现在载入" }));
  assert.ok(await view.findByRole("button", { name: "返回集成库" }));
  assert.ok(view.getByRole("heading", { name: "销售库" }));
});
