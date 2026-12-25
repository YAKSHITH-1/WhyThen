<p align="center">
  <img src="frontend/src/assets/logo-mark.png" alt="WhyThen Logo" width="84" />
</p>

<h1 align="center">WhyThen</h1>

<p align="center">
  <strong>A local-first, time-aware personal memory and decision history assistant.</strong>
</p>

<p align="center">
  Hybrid RAG (Dense Vectors + SQLite FTS5 BM25 + Temporal Reranking) &middot; On-Device Privacy &middot; Verifiable Citations &middot; FastAPI + React
</p>

---

## Table of Contents

- [Overview](#overview)
- [Why WhyThen Differs from Standard RAG](#why-whythen-differs-from-standard-rag)
- [Key Features](#key-features)
- [Application Screens](#application-screens)
- [Architecture](#architecture)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Installation and Setup](#installation-and-setup)
- [Configuration](#configuration)
- [Running the Application](#running-the-application)
- [API Reference](#api-reference)
- [Sample Knowledge Base](#sample-knowledge-base)
- [Security and Privacy Model](#security-and-privacy-model)
- [Testing and Verification](#testing-and-verification)
- [Troubleshooting and Known Limitations](#troubleshooting-and-known-limitations)
- [Roadmap](#roadmap)
- [License](#license)

---

## Overview

WhyThen searches and reconstructs personal notes, meeting logs, and architecture decision records (ADRs) across time. Instead of treating documents as an undated flat text corpus, it recovers what was decided, when it happened, why it was chosen, and whether earlier decisions were later confirmed, revised, or superseded.

All storage, embeddings, full-text search, and default LLM inference run locally on your machine using SQLite, ChromaDB, Sentence Transformers (`all-MiniLM-L6-v2`), and Ollama (`llama3.2` by default). No external API key is required for local operation.

---

## Why WhyThen Differs from Standard RAG

| Capability | Standard Cloud RAG | WhyThen |
| :--- | :--- | :--- |
| Temporal awareness | Treats all chunks as contemporaneous | Extracts frontmatter and in-text event dates (`high`, `medium`, `low` confidence), supports date bounds, and applies temporal fit reranking |
| Retrieval strategy | Pure vector or basic keyword search | Dense cosine search (ChromaDB) + sparse BM25 lexical search (SQLite FTS5) + Reciprocal Rank Fusion (`k = 60`) + weighted temporal reranking |
| Decision lineage | Flat text summarization | Reconstructs chronological decision milestones with explicit relationship states (`initial_choice`, `confirms`, `revises`, `supersedes`, `unfinished_plan`, `proposal`) |
| Grounding and abstention | Frequently guesses when evidence is weak | Validates cited `[chunk_id]` references against retrieved sources, attaches coverage badges, and explicitly abstains when notes lack evidence |
| Sync reliability | Vector index can drift from source records | SQLite is authoritative with `vector_synced` tracking and automatic startup reconciliation against ChromaDB |
| Privacy boundary | Sends notes to third-party APIs | Runs locally by default with anonymized ChromaDB telemetry disabled and directory/upload sandboxing |

---

## Key Features

- **Incremental Ingestion Pipeline**: Scans local directories for `.md`, `.markdown`, `.txt`, and `.pdf` files and computes SHA-256 content hashes to skip unchanged files. Supports asynchronous folder scanning and multi-file browser uploads (`202 Accepted` with background job polling).
- **Bi-Temporal Metadata Extraction**: Parses document dates from YAML-style frontmatter (`date: YYYY-MM-DD`) and falls back to file modification timestamps. Extracts chunk-level event dates using keyword-prefixed patterns (`Date:`, `Decided on`, `As of`, `Meeting date`, `Log for`) and general date regexes.
- **Tri-Signal Hybrid Search**: Combines ChromaDB cosine similarity, SQLite FTS5 BM25 (`porter unicode61` tokenizer), Reciprocal Rank Fusion, and `TemporalReranker` (`0.50` semantic, `0.30` keyword, `0.20` temporal fit) with a relevance guard that prevents irrelevant chunks from ranking purely by date.
- **Citation-Grounded Q&A**: Validates bracketed `[chunk_id]` citations against retrieved chunks and surfaces three coverage states: `Supported by Notes` (`supported`), `Partially Supported` (`partial`), and `No Direct Evidence` (`no_evidence_found`).
- **Chronological Decision Timeline**: Orders topic-relevant chunks chronologically and classifies milestones via LLM JSON synthesis (with deterministic heuristic fallback when Ollama is unavailable or returns non-JSON output) without inferring relationships from order alone.
- **Self-Healing Startup Reconciliation**: On every server start, `ReconciliationService` backfills SQLite chunks with `vector_synced = 0` into ChromaDB and purges orphaned vectors that no longer exist in SQLite.
- **Fallback Modes**: Supports `ollama` (default), `openai` (optional OpenAI-compatible API), and `mock` (deterministic grounded extraction). When Ollama is unreachable, `/api/ask` falls back to grounded extraction with an explicit warning and `/api/decisions/timeline` falls back to heuristic classification.
- **Interactive Dark-Mode Workspace**: Single-page React 19 + TypeScript application featuring five production views, a slide-over citation drawer, confirmation modals, and an interactive HTML5 Canvas ASCII simulation (Jellyfish and Dragonfly modes) on the Ask WhyThen hero screen.

---

## Application Screens

### Dashboard

Displays live indexed document and vector chunk counts, active LLM and embedding models, local on-disk storage footprint, Ollama connectivity, a quick hybrid search bar, recent ingested documents, and navigation shortcuts.

![Dashboard](docs/screenshots/dashboard.png)

### Ask WhyThen

Centered grounded Q&A workspace with an interactive ASCII canvas (toggleable between Jellyfish and Dragonfly modes with speed and count tweaks), mode selector (`Standard`, `Timeline`, `Plans`), expandable date and project filters, exploration suggestions, and a citation drawer for inspecting exact source excerpts.

![Ask WhyThen](docs/screenshots/ask-whythen.png)

### Decision Timeline

Reconstructs the chronological progression of decisions for any topic (for example, `Database Choice`, `Frontend Framework`, `Retrieval Strategy`, or `Embedding Model`), classifying each milestone into `Initial Choice`, `Confirms`, `Revises`, `Supersedes`, `Unfinished Plan`, or `Proposal` with clickable source grounding chips.

![Decision Timeline](docs/screenshots/decision-timeline.png)

### Knowledge Sources

Manages local folder scans (relative or approved absolute paths) and browser-based multi-file uploads into `data/uploads`, tracks background ingestion job progress, lists indexed SQLite/ChromaDB documents with pagination, and supports cascading deletion across SQLite, ChromaDB, and managed uploads.

![Knowledge Sources](docs/screenshots/knowledge-sources.png)

### Settings and System Diagnostics

Configures the local Ollama host URL, LLM tag, embedding model (`all-MiniLM-L6-v2`, `BAAI/bge-small-en-v1.5`, `all-mpnet-base-v2`), Top-K retrieval limit, storage paths, timezone, chunking boundaries, relevance cutoff, and hybrid weights. Includes read-only health diagnostics and a confirmation-gated full re-index trigger.

![Settings and System Diagnostics](docs/screenshots/settings.png)

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Local Sources"]
        FS["Local Folder (.md, .txt, .pdf)"]
        UP["Browser Upload (data/uploads)"]
    end

    subgraph Ingest["Ingestion Pipeline"]
        SEC["Security Sandbox<br/>(validate_safe_directory / sanitize)"]
        SCAN["SHA-256 Scanner &amp; Diff"]
        PARSE["Parser + Heading Chunker<br/>+ Date Extraction"]
        EMB["Sentence Transformers<br/>(all-MiniLM-L6-v2)"]
    end

    subgraph Storage["Local Storage"]
        SQL["SQLite (WAL)<br/>documents, chunks, chunks_fts, ingestion_jobs"]
        VEC["ChromaDB (cosine HNSW)<br/>whythen_chunks"]
    end

    subgraph Retrieval["Search and Synthesis"]
        HYB["Dense + FTS5 BM25<br/>+ RRF (k=60) + TemporalReranker"]
        QA["AnswerGenerator<br/>(Citation check &amp; Abstention)"]
        TL["DecisionTimelineBuilder<br/>(JSON synthesis / Heuristic fallback)"]
        LLM["Ollama (llama3.2) / OpenAI / Mock"]
    end

    subgraph Client["Frontend (React 19 + Vite)"]
        UI["Dashboard | Ask WhyThen | Timeline | Sources | Settings"]
    end

    FS --> SEC --> SCAN --> PARSE
    UP --> SEC --> PARSE
    PARSE --> SQL
    PARSE --> EMB --> VEC
    SQL -. "Startup Reconciliation" .-> VEC
    UI --> HYB
    SQL --> HYB
    VEC --> HYB
    HYB --> QA --> LLM
    HYB --> TL --> LLM
    QA --> UI
    TL --> UI
```

### SQLite Schema

Defined in `app/storage/database.py` (with `foreign_keys = ON`, `journal_mode = WAL`, and `busy_timeout = 5000`):

- `documents`: Source path, filename, SHA-256 `content_hash`, file type, title, `document_date`, timestamps, and status (`indexed`, `modified`, `removed`, `failed`).
- `chunks`: Chunk text, heading, optional PDF page number, extracted `event_date`, `date_confidence` (`high`, `medium`, `low`), source path, and `vector_synced` flag.
- `chunks_fts`: FTS5 virtual table (`tokenize = 'porter unicode61'`) kept synchronized automatically via `INSERT`, `UPDATE`, and `DELETE` triggers on `chunks`.
- `ingestion_jobs`: Tracks background folder and upload jobs (`pending`, `running`, `completed`, `failed`), progress counts, and error summaries.

### Reranking Formula

In `app/retrieval/reranker.py`, sparse BM25 scores are min-max normalized to `[0, 1]` and combined with dense cosine similarity and temporal fit:

```text
base_relevance = 0.65 * semantic_score + 0.35 * normalized_bm25
final_score    = 0.50 * semantic_score + 0.30 * normalized_bm25 + 0.20 * temporal_fit
```

Chunks with `base_relevance < 0.20` (and `semantic_score < 0.25` and `normalized_bm25 < 0.10`) are filtered out so date matches alone cannot surface irrelevant notes.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| Backend API | Python 3.11+ (3.12 recommended), FastAPI, Uvicorn, Pydantic v2, pydantic-settings, httpx, python-multipart |
| Storage and Search | SQLite (WAL mode + FTS5 BM25), ChromaDB (persistent local HNSW cosine collection) |
| AI and Parsing | Sentence Transformers (`all-MiniLM-L6-v2` default), Ollama (`llama3.2` default), optional OpenAI-compatible endpoint, PyMuPDF (`pymupdf`), python-dateutil, Markdown |
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS v4, React Router v7, Axios, Lucide React, clsx, tailwind-merge |
| Legacy Prototype | Streamlit (`ui/streamlit_app.py`) |
| Tooling and Testing | uv, pytest, pytest-asyncio, oxlint |

---

## Project Structure

```text
WhyThen/
|-- app/
|   |-- api/
|   |   |-- main.py                 # FastAPI app, lifespan init/reconcile, CORS, /api router, SPA fallback
|   |   |-- routes_dashboard.py     # GET /api/dashboard/summary
|   |   |-- routes_decisions.py     # GET /api/decisions/timeline
|   |   |-- routes_ingest.py        # Folder scan, upload, jobs, documents list & delete
|   |   |-- routes_search.py        # POST /api/search, POST /api/ask
|   |   `-- routes_settings.py      # GET/POST /api/settings, POST /api/settings/reindex
|   |-- decisions/
|   |   `-- timeline.py             # LLM JSON timeline synthesis + heuristic relation classifier
|   |-- generation/
|   |   |-- answerer.py             # Context assembly, citation validation, coverage classification
|   |   |-- llm.py                  # Ollama, OpenAI, and deterministic mock fallback client
|   |   `-- prompts.py              # QA and decision synthesis system prompts
|   |-- ingestion/
|   |   |-- chunker.py              # Heading-aware section splitter and overlapping word-window chunker
|   |   |-- metadata.py             # Frontmatter and in-text event date extraction
|   |   |-- normalize.py            # Text normalization and title extraction
|   |   |-- parsers.py              # Markdown, TXT, and PDF (PyMuPDF) parsers
|   |   `-- scanner.py              # SHA-256 incremental directory scanner
|   |-- retrieval/
|   |   |-- embeddings.py           # Lazy SentenceTransformer loader and encoder
|   |   |-- fusion.py               # Reciprocal Rank Fusion (k=60)
|   |   |-- reranker.py             # TemporalReranker with relevance guard
|   |   `-- vector_store.py         # Persistent ChromaDB wrapper (telemetry disabled)
|   |-- schemas/                    # Pydantic models for chunk, dashboard, decision, document, query
|   |-- services/                   # Orchestration (ingest, search, decision, settings, reconciliation)
|   |-- storage/
|   |   |-- database.py             # SQLite schema, FTS5 triggers, safe column migrations
|   |   `-- repositories.py         # Document, Chunk (including FTS5 BM25), and Job repositories
|   |-- config.py                   # WHYTHEN_* environment settings
|   `-- security.py                 # Path sandboxing, extension allowlist, filename sanitization, size cap
|-- docs/
|   |-- screenshots/                # Application screenshots embedded in this README
|   |-- WhyThen_Project_Brief.md
|   `-- WhyThen_Technical_Architecture.md
|-- frontend/
|   |-- src/
|   |   |-- assets/                 # Logo mark and static assets
|   |   |-- components/
|   |   |   |-- common/             # AsciiCanvas, CitationCard, CitationDrawer, ConfirmModal, badges
|   |   |   `-- layout/             # Layout, Sidebar, Header
|   |   |-- lib/utils.ts            # Formatters and Axios error helpers
|   |   |-- services/               # Typed Axios API clients
|   |   |-- types/                  # TypeScript API contracts
|   |   |-- views/                  # Dashboard, AskWhyThen, DecisionTimeline, KnowledgeSources, Settings
|   |   |-- App.tsx                 # Route definitions
|   |   `-- index.css               # Dark theme tokens and button classes
|   |-- package.json
|   `-- vite.config.ts              # /api and /health proxy to http://127.0.0.1:8000
|-- sample_notes/                   # 8 sample ADRs and sprint notes for immediate testing
|-- tests/                          # Unit, integration, regression, smoke, and live Ollama tests
|-- ui/streamlit_app.py             # Legacy Streamlit MVP interface
|-- .env.example                    # Environment configuration template
|-- package.json                    # Root convenience scripts (Windows paths for backend/pytest)
`-- pyproject.toml                  # Python dependencies and Hatchling build configuration
```

---

## Prerequisites

- **Python**: 3.11 or newer (3.12 recommended). [`uv`](https://docs.astral.sh/uv/) is recommended for fast virtual environment and dependency management.
- **Node.js**: 18 or newer (for building and serving the React frontend).
- **Ollama** (optional, recommended for full local LLM synthesis): Install from [ollama.com](https://ollama.com/) and pull the default model:

  ```bash
  ollama pull llama3.2
  ```

---

## Installation and Setup

### 1. Clone the Repository

```bash
git clone <your-repository-url>
cd WhyThen
```

### 2. Backend Setup

Windows (PowerShell):

```powershell
uv venv --python 3.12 .venv
.\.venv\Scripts\Activate.ps1
uv pip install -e .[dev]
```

macOS / Linux:

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e ".[dev]"
```

### 3. Frontend Setup

```bash
cd frontend
npm install
cd ..
```

### 4. Environment File (Optional)

Copy `.env.example` to `.env` if you want to override defaults:

Windows (PowerShell):

```powershell
Copy-Item .env.example .env
```

macOS / Linux:

```bash
cp .env.example .env
```

---

## Configuration

Backend settings are loaded from environment variables (or `.env`) with the `WHYTHEN_` prefix via `app/config.py`:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `WHYTHEN_DATA_DIR` | `data` | Root directory for local runtime storage |
| `WHYTHEN_SQLITE_PATH` | `data/sqlite/whythen.db` | Path to the SQLite database file |
| `WHYTHEN_CHROMA_DIR` | `data/chroma` | Directory for ChromaDB persistent storage |
| `WHYTHEN_EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Sentence Transformers model name |
| `WHYTHEN_LLM_PROVIDER` | `ollama` | LLM backend: `ollama`, `openai`, or `mock` |
| `WHYTHEN_LLM_MODEL` | `llama3.2` | Model tag for Ollama or model name for OpenAI-compatible API |
| `WHYTHEN_OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama server base URL |
| `WHYTHEN_OPENAI_API_KEY` | *(empty)* | API key (only used when `WHYTHEN_LLM_PROVIDER=openai`) |
| `WHYTHEN_OPENAI_BASE_URL` | *(empty)* | Optional custom OpenAI-compatible endpoint (defaults to `https://api.openai.com/v1`) |

Additional runtime preferences saved from the Settings screen are persisted to `data/settings.json` (git-ignored): `ollama_base_url`, `llm_model`, `embedding_model`, `knowledge_base_dir`, `upload_dir`, `top_k`, `timezone`, `chunk_size`, `chunk_overlap`, `semantic_weight`, `keyword_weight`, `temporal_weight`, and `relevance_threshold`.

Note: On startup, `app/config.py` reads `.env` defaults; changing settings through `/api/settings` updates `data/settings.json` and the in-memory `settings` object for the running process.

---

## Running the Application

### Option A: Development Mode (Recommended for Local Development)

Open three terminals from the project root:

1. **Start Ollama** (optional, required for local LLM synthesis):

   ```bash
   ollama serve
   ```

2. **Start the FastAPI backend** (port `8000`):

   Windows (PowerShell):

   ```powershell
   .\.venv\Scripts\uvicorn app.api.main:app --reload --port 8000
   ```

   macOS / Linux:

   ```bash
   .venv/bin/uvicorn app.api.main:app --reload --port 8000
   ```

3. **Start the Vite frontend** (port `5173`, proxies `/api` and `/health` to `http://127.0.0.1:8000`):

   ```bash
   cd frontend
   npm run dev
   ```

Open `http://localhost:5173` in your browser. Interactive OpenAPI documentation is available at `http://localhost:8000/docs`.

### Option B: Single-Server Production Mode

Build the frontend once; FastAPI automatically serves `frontend/dist` and handles client-side SPA fallback routing:

```bash
cd frontend
npm run build
cd ..
```

Then start Uvicorn (without `--reload`):

```powershell
.\.venv\Scripts\uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`.

### Convenience Scripts (`package.json`)

On Windows PowerShell, the root `package.json` defines:

```powershell
npm run backend:dev     # Runs Uvicorn with --reload on port 8000
npm run frontend:dev    # Runs Vite dev server on port 5173
npm run frontend:build  # Type-checks and builds frontend/dist
npm run test:backend    # Runs pytest -v
npm run test:frontend   # Builds frontend/dist
```

### Legacy Streamlit Prototype

An earlier in-process prototype UI remains available at `ui/streamlit_app.py`:

```powershell
.\.venv\Scripts\streamlit run ui/streamlit_app.py
```

---

## API Reference

All application routes are mounted under `/api` (with `/health` also exposed at the root for health probes).

| Method | Endpoint | Purpose | Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Root health check (SQLite and Ollama status) | `200` |
| `GET` | `/api/health` | API-prefixed health check | `200` |
| `GET` | `/api/dashboard/summary` | Document count, chunk count, active models, disk usage, recent docs, Ollama status | `200` |
| `POST` | `/api/ingest/folder` | Queue asynchronous folder scan and indexing (`{"folder_path": "sample_notes"}`) | `202`, `400` |
| `POST` | `/api/ingest/upload` | Upload one or more files (`multipart/form-data`, field `files`) and queue indexing | `202`, `400` |
| `GET` | `/api/ingest/jobs/{job_id}` | Poll background ingestion job status and progress | `200`, `404` |
| `GET` | `/api/ingest/documents` | Paginated list of indexed documents (`limit` 1-500, `offset` >= 0) | `200` |
| `DELETE` | `/api/ingest/documents/{doc_id}` | Delete a document from SQLite, ChromaDB, and managed `data/uploads` if applicable | `200`, `404` |
| `POST` | `/api/search` | Hybrid search returning ranked `SourceCitation` items | `200`, `500` |
| `POST` | `/api/ask` | Grounded Q&A returning `answer`, `coverage`, `sources`, `timeline`, `limitations` | `200`, `500` |
| `GET` | `/api/decisions/timeline` | Reconstruct chronological timeline (`topic`, optional `date_from`, `date_to`) | `200`, `500` |
| `GET` | `/api/settings` | Read current settings (`data/settings.json` or defaults) | `200` |
| `POST` | `/api/settings` | Validate and persist settings; indicates whether re-indexing is required | `200`, `400` |
| `POST` | `/api/settings/reindex` | Reset ChromaDB collection and re-index all registered documents on disk | `200`, `500` |

### Quick API Examples (PowerShell)

```powershell
# Health check
Invoke-RestMethod http://127.0.0.1:8000/api/health

# Index the included sample notes
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/ingest/folder `
  -ContentType "application/json" `
  -Body '{"folder_path":"sample_notes"}'

# Hybrid search with optional date bounds
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/search `
  -ContentType "application/json" `
  -Body '{"text":"ChromaDB vs FAISS","date_from":"2026-01-01","date_to":"2026-12-31","limit":5}'

# Decision timeline
Invoke-RestMethod "http://127.0.0.1:8000/api/decisions/timeline?topic=Database%20Choice"
```

### Quick API Examples (curl)

```bash
curl http://127.0.0.1:8000/api/health

curl -X POST http://127.0.0.1:8000/api/ingest/folder \
  -H "Content-Type: application/json" \
  -d '{"folder_path":"sample_notes"}'

curl -X POST http://127.0.0.1:8000/api/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"Why did we choose SQLite and ChromaDB?"}'
```

---

## Sample Knowledge Base

Eight sample architecture notes are included in `sample_notes/` so you can test search, grounding, abstention, and decision timelines immediately:

- `2026-01-15_database_architecture.md` — Initial SQLite + ChromaDB decision
- `2026-02-10_ui_prototyping_streamlit.md` — Early Streamlit prototyping notes
- `2026-02-28_local_privacy_auth.md` — Offline air-gapped design decision
- `2026-03-20_hybrid_search_bm25.md` — Revision adding FTS5 BM25 alongside dense vectors
- `2026-04-15_database_benchmarks_revision.md` — Confirmation of ChromaDB for MVP
- `2026-07-25_temporal_reranking.md` — Superseding static ranking with temporal reranking
- `2026-09-04_frontend_react_migration.md` — Migration from Streamlit to React + TypeScript
- `2026-10-30_sprint_review_unfinished_plans.md` — Completed deliverables and post-MVP roadmap

Scan `sample_notes` from the **Knowledge Sources** screen (or via `POST /api/ingest/folder`) to populate the database and vector index.

---

## Security and Privacy Model

- **Local-First Defaults**: Uses local SQLite, persistent ChromaDB with `anonymized_telemetry=False`, local Sentence Transformers embeddings, and localhost Ollama. No cloud calls occur unless `WHYTHEN_LLM_PROVIDER` is explicitly switched to `openai`.
- **Restricted CORS**: `app/api/main.py` allows only `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, and `http://127.0.0.1:3000`.
- **Directory Sandboxing**: `validate_safe_directory` in `app/security.py` resolves symlinks, rejects empty or non-existent paths, prohibits filesystem roots (such as `/` or `C:\`), and blocks sensitive/system folders (`.ssh`, `.aws`, `.gnupg`, `.git`, `Windows`, `System32`, `Program Files`, `etc`, `var`, `proc`, `sys`, `bin`, `sbin`).
- **Upload Hardening**: `sanitize_upload_filename` strips path traversal prefixes, restricts extensions to `.md`, `.markdown`, `.txt`, and `.pdf`, sanitizes filename characters, truncates overly long stems, and prepends a unique 8-character hex prefix. `validate_file_size` enforces a 25 MB maximum per uploaded file.
- **No Duplicate Upload Indexing**: The folder scanner skips `data/uploads` internally so managed uploads are not double-indexed when scanning parent directories.
- **Repository Hygiene**: `.env`, `data/`, `*.db`, and `*.sqlite` are excluded from version control in `.gitignore`.

---

## Testing and Verification

Run the automated backend tests, frontend checks, or live smoke test:

```powershell
# Backend unit, integration, and regression tests (excludes requiring manual inspection)
.\.venv\Scripts\pytest -v

# Individual targeted suites
.\.venv\Scripts\pytest tests/test_storage.py tests/test_ingestion.py tests/test_retrieval_and_qa.py tests/test_timeline_classification.py tests/test_regression_blockers.py -v

# Live Ollama Q&A test (requires Ollama running with the configured model)
.\.venv\Scripts\pytest tests/test_live_ollama_qa.py -v -s

# End-to-end API and SPA smoke test (requires backend running on http://127.0.0.1:8000)
.\.venv\Scripts\python tests/smoke_verify.py

# Frontend type-check, production build, and lint
cd frontend
npm run build
npm run lint
```

Note: `tests/test_regression_blockers.py` uses `FastAPI TestClient` against the live local SQLite/ChromaDB configuration and creates a sample uploaded file (`test_upload_note.md`) while testing `POST /api/ingest/upload`. Remove test artifacts from the Knowledge Sources view if you run it against a personal database.

---

## Troubleshooting and Known Limitations

- **Ollama shows `Unreachable`**: Ensure Ollama is running (`ollama serve`) and the model tag configured in Settings is pulled (`ollama pull llama3.2`). Check `GET /api/health` to verify both `database` and `ollama` status fields.
- **Slow LLM responses on CPU**: Local CPU inference with `llama3.2` can take over 60 seconds per request. `frontend/src/services/api.ts` configures a 180-second Axios timeout, and `app/generation/llm.py` uses a 180-second `httpx` timeout for Ollama. Note that the timeout error string in `frontend/src/lib/utils.ts` currently displays "after 60 seconds" even though Axios waits 180 seconds.
- **Frontend cannot reach backend in dev mode**: Confirm FastAPI is listening on `http://127.0.0.1:8000` (which `frontend/vite.config.ts` proxies `/api` and `/health` to).
- **Changing embedding model or chunk boundaries**: After changing `embedding_model`, `chunk_size`, or `chunk_overlap` in Settings, click **Trigger Full Re-index** (or call `POST /api/settings/reindex`) so ChromaDB vectors match the new model dimensions and chunk boundaries.
- **PDF uploads in the browser UI**: The backend parser (`app/ingestion/parsers.py`) and security allowlist (`app/security.py`) support `.md`, `.markdown`, `.txt`, and `.pdf` (via PyMuPDF). The browser file picker in `KnowledgeSourcesView.tsx` currently filters to `.md` and `.txt`, so ingest `.pdf` notes via local folder scanning or `POST /api/ingest/upload`.
- **Current behavior of runtime knobs**:
  - `chunk_size` and `chunk_overlap` are labeled in characters in the Settings UI, while `app/ingestion/chunker.py` passes them as word-window targets (`target_words` and `overlap_words`).
  - `SearchService.ask` currently runs standard hybrid retrieval with `limit=5` regardless of the UI `answer_mode` tab (`standard`, `decision_history`, `unfinished_plans`). Full dedicated timeline reconstruction is served by `GET /api/decisions/timeline`.
  - Per-request weights (`semantic_weight`, `keyword_weight`, `temporal_weight`) saved in `data/settings.json` are persisted for configuration; `TemporalReranker` currently uses default weights `0.50 / 0.30 / 0.20` unless instantiated with overrides.

---

## Roadmap

Planned post-MVP enhancements documented in `sample_notes/2026-10-30_sprint_review_unfinished_plans.md`:

- **Server-Sent Events (SSE) Streaming**: Real-time token streaming for LLM answers instead of waiting for synchronous `POST /api/ask` responses.
- **Enhanced PDF Table Parsing**: OCR and table boundary detection layered onto PyMuPDF for financial and tabular notes.
- **Decision Export**: Export reconstructed decision timelines to formatted Markdown or PDF reports.
- **Voice Dictation**: Offline desktop audio capture for rapid note ingestion.

---

## License

No `LICENSE` file is currently included in this repository. Add a `LICENSE` file (for example, MIT or Apache-2.0) before distributing or publishing publicly if you want to specify reuse terms.
