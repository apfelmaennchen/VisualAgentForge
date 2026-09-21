```markdown
# Visual Agent Forge (VAF)

> **Local-First, Ollama-Powered AI Agent Orchestration Framework**

Visual Agent Forge is a high-performance, local orchestration framework for AI agents, multi-turn workflows, and Retrieval-Augmented Generation (RAG) systems. It combines the **ReAct (Reason & Act) pattern** with local LLM inference via Ollama, an extensible tool integration ecosystem, structured outputs, and a hybrid user interface architecture (Streamlit UI & FastAPI backend).

---

## 🌟 Key Features

* **100% Local-First & Offline-Capable**: Engineered for local models (e.g., Gemma 4, Qwen 3.5/3.6, Llama 3) via Ollama with zero reliance on external cloud APIs.
* **Advanced ReAct & Telemetry**: Transparent reasoning process (`<think>` tag parsing), two-phase streaming (ReAct reasoning + formatting), and real-time hardware/token performance metrics.
* **Rich Built-in Tool Library**:
  * **Knowledge & RAG**: Markdown parsing, hybrid search (SQLite-Vec), chunking, and context retrieval.
  * **Web & Data**: Trafilatura scraping, DuckDuckGo web search, OpenStreetMap routing & geocoding, LinkedIn X-Ray, generic API requester.
  * **Files & Processing**: PDF analysis (MarkItDown/PyPDF), tabular data evaluation (Pandas/OpenPyXL/ODF), file downloads.
  * **System & Productivity**: IMAP email management, mathematical evaluation, long-term memory storage, and dynamic skill loaders.
* **Multi-Project & Multi-Agent Architecture**: Manage isolated projects, custom agents, multi-step tasks, flows, and independent vector stores.
* **REST API & Streaming UI**: FastAPI backend with event broadcasting for real-time updates paired with a modern Streamlit frontend featuring an integrated Ollama process monitor.

---

## 🏗️ Architecture & Project Structure

Visual Agent Forge enforces a strict separation between core engine logic, API endpoints, tool execution, and frontend UI:

```text
visual_agent_forge/
├── src/visual_agent_forge/
│   ├── backend/
│   │   ├── api/v1/endpoints/   # FastAPI endpoints (Agents, Jobs, Knowledge, Sessions, etc.)
│   │   ├── core/               # Database layer, Markdown chunker, Memory, Loaders
│   │   ├── forge/
│   │   │   ├── ollama_agent/   # ReAct orchestrator, stream sequencer, telemetry
│   │   │   └── tools/          # Tool executor & native tool library
│   │   ├── models/             # SQLAlchemy ORM models
│   │   ├── schemas/            # Pydantic validation schemas
│   │   └── services/           # Service layer (Knowledge ingestor, Job runner, Flow executor)
│   ├── frontend/               # Streamlit dashboard, Chat UI, telemetry visualization
│   ├── launcher.py             # Dual-server launcher (Uvicorn + Streamlit)
│   └── templates/              # YAML/Markdown templates for agents, tasks & flows
├── pyproject.toml              # Package and dependency configuration (uv)
└── uv.lock
```

---

## 🚀 Quickstart

### Prerequisites

* **Python**: `>= 3.12`
* **Package Manager**: [uv](https://github.com/astral-sh/uv) (recommended)
* **LLM Inference**: Running instance of [Ollama](https://ollama.com/)

### 1. Installation

Clone the repository and install dependencies using `uv`:

```bash
git clone https://github.com/your-username/visual-agent-forge.git
cd visual-agent-forge
uv sync
```

### 2. Environment Configuration

Create a `.env` file in the root directory or configure environment variables:

```env
OLLAMA_HOST=http://localhost:11434
DEFAULT_MODEL=qwen3.5:35b
EMBEDDINGS_MODEL=nomic-embed-text
```

### 3. Launch the Application

Use the central launcher script to simultaneously start the FastAPI backend and Streamlit UI:

```bash
uv run visual-agent-forge
```

* **Streamlit UI**: `http://localhost:8501`
* **FastAPI Docs**: `http://localhost:8000/docs`

---

## 🛠️ Tool Ecosystem

Visual Agent Forge comes equipped with a comprehensive set of built-in tools. Agents dynamically select and invoke tools based on natural language prompts:

| Category | Available Tools | Description |
| :--- | :--- | :--- |
| **Knowledge / RAG** | `knowledge_search`, `knowledge_fetch_chunk` | Queries the local SQLite-Vec database and retrieves document chunks. |
| **Web Search & Scraping** | `websearch`, `scrape_website`, `linkedin_search` | Conducts web searches via DuckDuckGo and extracts content using Trafilatura. |
| **Geo & Navigation** | `geocode_search`, `route_planner` | OpenStreetMap integration for location lookups and route planning. |
| **Documents & Data** | `analyze_tabular_file`, `analyze_pdf_file` | Parses and analyzes XLSX, CSV, ODS, and PDF documents. |
| **Productivity** | `imap_read_emails`, `memory_store_fact`, `calculator` | Email automation, persistent session memory storage, and exact calculations. |

---

## 💡 Declarative Agent Configuration

Agents and tasks are defined declaratively using simple Markdown files with standard YAML frontmatter.

Example Agent Template (`src/visual_agent_forge/templates/dev_templates/agents`):

```yaml
---
name: Web Researcher
model: qwen3.6:35b
description: Specialized agent for thorough web research and structured synthesis.
tools:
  - websearch
  - scrape_website
  - calculator
max_tool_turns: 6
options:
  temperature: 0.2
---

You are a precise research agent. Use the web search tools to compile factual, well-structured research reports.
```

---

## 💻 Developer Tools

Includes utility tools like `src/visual_agent_forge/templates/dev_templates/scripts` to aggregate the codebase into single prompt contexts for LLM code reviews:

```bash
python scripts/py2prompt.py . --output codebase_summary.txt
```

---

## 📄 License

Distributed under the MIT License. See `LICENSE.txt` for more information.
```