<div align="center">

# Ontology strategy

从文档库到决策，一条链路走完。

Ontology strategy把文档建成知识图谱，用日常语言提问。问题会被整理成事实和规则，并在三重约束下求解：已加载的本体、当前图谱，以及节点上的实时数据。你采纳的决策会留在会话中，下一轮推理从这里接着往下走。图谱、推理、本体、血缘和模型配置都在同一个界面里，支持中英文切换。

**集成库 · 图谱 · 推理 · 本体 · 决策 · 血缘**

**中文 · [English](README.md)**

[![GitHub Stars](https://img.shields.io/github/stars/Silow9/ontology-strategy?style=flat-square&color=FFD700&logo=github&logoColor=white&label=Stars)](https://github.com/Silow9/ontology-strategy) [![GitHub Forks](https://img.shields.io/github/forks/Silow9/ontology-strategy?style=flat-square&color=6E40C9&logo=github&logoColor=white&label=Forks)](https://github.com/Silow9/ontology-strategy/network/members) [![Contributors](https://img.shields.io/github/contributors/Silow9/ontology-strategy?style=flat-square&color=2EA043&logo=github&logoColor=white)](https://github.com/Silow9/ontology-strategy/graphs/contributors) [![Python 3.11+](https://img.shields.io/badge/python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square)](https://opensource.org/licenses/MIT)

</div>

> 本项目基于 [Semantica](https://github.com/semantica-agi/semantica)（MIT 许可）继续开发，保留原版权声明和贡献者记录，Python 包名仍为 `semantica`。底层架构与模块说明沿用上游，见英文 [README](README.md#architecture)。

**[使用流程](#使用流程)** &nbsp;·&nbsp; **[主要改进](#主要改进)** &nbsp;·&nbsp; **[工作区](#工作区)** &nbsp;·&nbsp; **[快速开始](#快速开始)** &nbsp;·&nbsp; **[参与贡献](#参与贡献)**

---

## 使用流程

| 步骤 | 说明 |
| --- | --- |
| **1.&nbsp;建库** | 上传文档或接入数据源，归入集成库 |
| **2.&nbsp;建图** | 用 LLM、机器学习或模式匹配抽取实体和关系，生成知识图谱 |
| **3.&nbsp;提问** | 用自然语言描述问题，系统整理出事实和 IF/THEN 规则 |
| **4.&nbsp;推理** | 前向链推理，结论受本体、图谱事实和节点实时数据约束 |
| **5.&nbsp;决策** | 从给出的选项中采纳一项，它作为新事实进入会话，下一轮在此基础上继续 |

---

## 主要改进

相对上游 Semantica，本项目的改动集中在以下几方面：

| 方面 | 改进内容 |
| --- | --- |
| **推理闭环** | 从“查看图谱”变为“围绕问题推理”。每轮推理给出结论、依据和可选的下一步决策，采纳的决策会写回会话，多轮推理前后衔接 |
| **前端界面** | 各项功能整合到同一界面。首页以星图展示各工作区；推理过程按事实、规则、推断、结论逐步呈现；图谱画布上可直接切换已保存的图谱、查看节点数据 |
| **集成库** | 文档按库管理，每个库有名称和说明。支持 txt、Markdown、HTML、CSV、JSON、DOCX、XLSX 和含文本层的 PDF，在服务内直接解析；网页、RSS、API、SQL、邮件、Git 仓库、MCP 和 Parquet 也能直接导入 |
| **节点数据** | 节点可通过 `data_binding` 绑定 SQL 数据库，支持 PostgreSQL、MySQL、MariaDB、SQL Server 和 Oracle；连接外部 Cube 后，也可以绑定 Cube 视图。查询结果作为实时数据参与推理 |
| **中英双语** | 界面文案统一由中英文对照表管理，默认跟随浏览器语言，也会记住上次的选择 |
| **模型接入** | 可分别配置 OpenAI 兼容的 LLM、Embedding 和 Rerank 接口，包括地址、模型名、密钥和上下文长度。LLM 支持开启、关闭或同时保留思考模式。建图和推理都使用这里的配置 |

---

## 工作区

| 工作区 | 功能 |
| --- | --- |
| **首页** | 节点和边的实时统计，以及图谱、推理的快捷入口 |
| **全量图谱** | 基于 Sigma.js 的图谱画布，支持 ForceAtlas2 布局、邻域视图、路径高亮、节点数据和时间轴。另可浏览 SKOS 词表；接入记忆库后可查看 AgentMemory |
| **推理** | 自然语言推理和 SPARQL 查询，作用于同一张图谱。推理记录保存在浏览器中 |
| **决策** | 决策链、因果关系和相似先例 |
| **数据** | 文档导入与建图、数据导入导出、图谱对比合并、实体消歧和变更记录 |
| **治理** | W3C PROV-O 血缘、图谱概览和本体摘要 |
| **本体中心** | 本体注册、可视化编辑、版本管理、对齐、健康检查和 SHACL 校验，可从实体跳回对应的图谱节点 |
| **模型** | 配置 OpenAI 兼容的 LLM、Embedding 和 Rerank 接口 |

---

## 快速开始

启动后访问 http://127.0.0.1:8000。

### 方式一：Docker（推荐）

需要已安装 Docker，且 `docker` 命令可用。在仓库根目录执行：

```bat
:: Windows
scripts\compose-up.exe
```

```sh
# macOS / Linux
scripts/compose-up.sh
```

脚本会执行 `docker compose up -d --build`，并清理旧的 Explorer 镜像。Windows 下窗口会等待回车后关闭，加 `--no-pause` 可跳过；其余参数会原样传给 `docker compose up`。

脚本会启动 Explorer 和 FalkorDB，不需要额外配置。

如果本机还没有构建过 Python 依赖镜像，首次构建前需把 `REUSE_DEPS_IMAGE` 设为 Python 3.13 slim 镜像，具体写法见 `docker-compose.yml` 中的注释。

### 方式二：直接启动

需要 Python 3.11–3.13 和 Node.js。在仓库根目录先安装依赖并构建前端：

```sh
pip install -e ".[explorer]"
cd explorer && npm ci && npm run build && cd ..
```

然后启动服务：

```powershell
# Windows PowerShell
$env:SEMANTICA_ALLOW_ANONYMOUS = "true"
python -m uvicorn semantica.explorer.app:app --host 127.0.0.1 --port 8000
```

```sh
# macOS / Linux
SEMANTICA_ALLOW_ANONYMOUS=true python -m uvicorn semantica.explorer.app:app --host 127.0.0.1 --port 8000
```

说明：

- 前端构建产物输出到 `semantica/static`，由上面的服务一并提供。
- `SEMANTICA_ALLOW_ANONYMOUS=true` 表示免鉴权访问，仅限本机使用；不设置时接口会返回 503。
- 图谱和集成库数据保存在 `~/.semantica/explorer/`。

### 可选：连接外部 Cube

Explorer 内置 Cube 客户端，但不附带 Cube 服务。节点要绑定 Cube 视图时，在“模型”页的 **Cube（可选）** 卡片中填写已有 Cube 的地址，点“测试连接”确认后保存即可。Token 可以留空；填写后会原样放进 `Authorization`。Explorer 跑在 Docker 里、Cube 跑在本机时，地址写 `http://host.docker.internal:4000`。

也可以用环境变量 `SEMANTICA_CUBE_URL` 和 `SEMANTICA_CUBE_TOKEN` 提供默认值，页面上保存的配置优先。不连接 Cube 时，SQL 数据绑定和其他功能都照常可用。仓库里的 `cube/` 目录是一份示例 Cube 模型，可供自建 Cube 时参考。

### 数据存放位置

| 启动方式 | 图谱 | 集成库 |
| --- | --- | --- |
| Docker | 卷 `explorer_data` 中的 `/app/data/graphs/` | 卷 `explorer_data` 中的 `/app/data/documents/` |
| 直接启动 | `~/.semantica/explorer/graphs/` | `~/.semantica/explorer/documents/` |

设置环境变量 `SEMANTICA_DATA_DIR` 可以修改数据根目录。

---

## 更多文档

- 界面与前端结构：[explorer/README.md](explorer/README.md)
- 上游架构、模块、示例、命令行和集成：英文 [README](README.md#architecture)

---

## 参与贡献

欢迎在 [本仓库](https://github.com/Silow9/ontology-strategy) 提交 issue 和 pull request（请不要提交到上游）。

1. Fork 仓库并新建分支
2. 安装开发依赖：`pip install -e . --group dev`（pip 25.1+）或 `uv sync`
3. 为改动补充测试：`pytest tests/`
4. 提交 pull request

编码规范参考上游的 [CONTRIBUTING.md](CONTRIBUTING.md)。

### 引用

如使用了来自 Semantica 的代码，请引用原项目：

```bibtex
@software{semantica2026,
  title  = {Semantica: Graph-Native Infrastructure for Context and Accountable AI Systems},
  author = {Mohammad Kaif},
  year   = {2026},
  url    = {https://github.com/semantica-agi/semantica}
}
```

---

<div align="center">

MIT License · 基于 [Semantica](https://github.com/semantica-agi/semantica) · Ontology strategy

如果这个项目对你有帮助，欢迎 [⭐ Star](https://github.com/Silow9/ontology-strategy)

</div>
