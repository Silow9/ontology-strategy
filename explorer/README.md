# Ontology strategy

Ontology strategy continues [Semantica](https://github.com/semantica-agi/semantica) under the MIT License. Documents and connected sources build the graph. A natural-language question becomes facts and rules, forward chaining runs them, and the loaded ontology, current graph facts, and live data on nodes constrain the verdict. The decision you pick continues the same session. Graph browsing, provenance, and ontology editing sit inside that loop. English and Chinese share the shell. Built on React 19 + Sigma.js.

---

## Start

### Quick Start

Docker must be on PATH. On Windows, from the repository, run:

```bat
scripts\compose-up.exe
```

On macOS or Linux:

```sh
scripts/compose-up.sh
```

Both run `docker compose up -d --build` from the repository root, then remove the previous Explorer image. Open http://127.0.0.1:8000. The Windows window waits for Enter. Pass `--no-pause` to skip that wait. Extra arguments are forwarded to `docker compose up`.

Cube is optional and not bundled. To bind nodes to Cube views, enter an existing Cube URL in the **Cube (optional)** card on the Models page. The token can be left empty. `SEMANTICA_CUBE_URL` and `SEMANTICA_CUBE_TOKEN` can supply the same values. On a machine that does not already have the local Python dependency image, set `REUSE_DEPS_IMAGE` to a Python 3.13 slim image for that first build.

### Direct start

From the repository root, with Python 3.11–3.13:

```sh
pip install -e ".[explorer]"
cd explorer && npm ci && npm run build && cd ..
```

On Windows (PowerShell):

```powershell
$env:SEMANTICA_ALLOW_ANONYMOUS = "true"
python -m uvicorn semantica.explorer.app:app --host 127.0.0.1 --port 8000
```

On macOS or Linux:

```sh
SEMANTICA_ALLOW_ANONYMOUS=true python -m uvicorn semantica.explorer.app:app --host 127.0.0.1 --port 8000
```

The build writes the page to `semantica/static`. The server is http://127.0.0.1:8000. Graphs and document libraries are stored under `~/.semantica/explorer/`. An external Cube can be connected on the Models page with its URL and token, or through `SEMANTICA_CUBE_URL` and `SEMANTICA_CUBE_TOKEN`.

---

## Workspaces

The left rail matches the running app. Timeline scrubbing lives inside the graph canvas, not as its own workspace.

| Workspace | What you can do |
| --- | --- |
| **Home** | Landing view with live node and edge counts, plus shortcuts into the graph and the reasoning playground |
| **Full graph** | Sigma.js canvas with ForceAtlas2 layout, ego view, path highlighting, node data, and a temporal scrubber. Switch to AgentMemory documents when a memory store is attached, or browse the SKOS vocabulary |
| **Reasoning** | Natural-language playground: the model drafts facts and rules, then forward chaining runs them. Optional graph facts, linked node data, and the loaded ontology can constrain the run. Multi-turn decision options and saved history stay in the browser. A SPARQL editor queries the same graph |
| **Decisions** | Inspect decision chains, causal context, and precedent matches |
| **Data** | Ingest documents (text, Markdown, HTML, CSV, JSON, DOCX, XLSX, text-layer PDF) and build a graph with LLM, ML, or pattern extraction. Also import and export, diff and merge, resolve duplicate entities, and read the mutation registry |
| **Manage** | W3C PROV-O lineage, KG overview (stats, communities, centrality), and an ontology summary |
| **Ontology Hub** | Registry, visual editor, versions, cross-ontology alignments, health checks, and SHACL. Jump from an entity back to its graph node |
| **Models** | Save and probe OpenAI-compatible LLM, embedding, and rerank endpoints, including context length and thinking mode |

---

## Project structure

```text
explorer/
├── src/
│   ├── App.tsx                        # Root layout, tab routing, workspace wiring
│   ├── index.css                      # Global resets, fonts, keyframe animations
│   ├── store/
│   │   ├── graphStore.ts              # In-memory graph state
│   │   └── registryStore.ts           # Pub/sub audit registry
│   └── workspaces/
│       ├── GraphWorkspace/            # Sigma.js canvas, inspector, timeline, node data
│       ├── MemoryWorkspace.tsx        # AgentMemory browser and editor
│       ├── VocabularyWorkspace/       # SKOS vocabulary browser
│       ├── ReasoningWorkspace.tsx     # Natural-language forward-chaining playground
│       ├── SparqlWorkspace/           # In-browser SPARQL query editor
│       ├── DecisionWorkspace/         # Decision chains and precedent review
│       ├── DocumentsWorkspace/        # Document ingest and graph build
│       ├── ImportExportWorkspace/     # Import CSV/JSON, export graph
│       ├── DiffMergeWorkspace/        # Graph diff and merge view
│       ├── EnrichWorkspace/           # Entity resolution + registry tabs
│       ├── LineageWorkspace/          # W3C PROV-O lineage diagram
│       ├── ManageWorkspace/           # KG Overview + Ontology Summary
│       ├── OntologyWorkspace/         # Registry, editor, versions, alignments, health, SHACL
│       └── ModelSettingsWorkspace/    # OpenAI-compatible LLM, embedding, and rerank endpoints
├── index.html
├── vite.config.ts                     # Dev proxy → 127.0.0.1:8000, build → ../semantica/static
└── package.json
```

---

## Troubleshooting

If the window or shell says docker was not found, install Docker and make sure `docker` is on PATH, then run `scripts\compose-up.exe` or `scripts/compose-up.sh` again. If Cube views report that Cube is unreachable, check the address in the Models page's Cube card; from inside Docker, a Cube on the host is `http://host.docker.internal:4000`. The interface is http://127.0.0.1:8000 after the containers are up.

If the direct server starts but the browser has no page, run `npm run build` in `explorer/` so `semantica/static` exists, then start uvicorn again. If API calls return 503, set `SEMANTICA_ALLOW_ANONYMOUS=true` for this local process, or set `SEMANTICA_API_KEY` and send it with requests.

---

## Tech stack

- **React 19** + TypeScript (strict mode)
- **Vite 6** with `babel-plugin-react-compiler`
- **Sigma.js 3** + **Graphology** — graph rendering and in-memory graph model
- **ForceAtlas2** — physics-based layout
- **@tanstack/react-query** — async data fetching for ontology and vocab tabs
- **vis-timeline** — temporal event visualization
- **@xyflow/react** — lineage diagram rendering
- **Monaco Editor** — in-browser SPARQL / SHACL editor
- **lucide-react** — icon set

---

## Contributing

Issues and pull requests for Ontology strategy go to [Silow9/ontology-strategy](https://github.com/Silow9/ontology-strategy). Semantica itself is at [semantica-agi/semantica](https://github.com/semantica-agi/semantica). [CONTRIBUTING.md](../CONTRIBUTING.md) is the upstream coding guide.
