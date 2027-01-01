<p align="center">
  <img src="frontend/src/assets/logo-mark.png" alt="WhyThen Logo" width="84" />
</p>

<h1 align="center">WhyThen</h1>

<p align="center">
  <strong>A local-first, time-aware personal memory and decision history assistant.</strong>
</p>

<p align="center">
  Hybrid RAG (Dense Vectors + SQLite FTS5 BM25 + Cross-Encoder + Temporal Reranking) &middot; On-Device Privacy &middot; Verifiable Citations &middot; FastAPI + React
</p>

---

## Table of Contents

- [Overview](#overview)
- [How WhyThen Works in 4 Simple Steps](#how-whythen-works-in-4-simple-steps)
- [Why WhyThen Differs from Standard RAG](#why-whythen-differs-from-standard-rag)
- [Key Features](#key-features)
- [Application Screens](#application-screens)
- [Architecture and Diagrams](#architecture-and-diagrams)
- [Determinism, Schemas, and Retries](#determinism-schemas-and-retries)
- [Monitoring and Observability](#monitoring-and-observability)
- [Performance and Benchmarks](#performance-and-benchmarks)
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

WhyThen searches and reconstructs personal notes, meeting logs, and architecture decision records (ADRs) across time. Instead of treating documents as an undated soup of text, it recovers what was decided, when it happened, why it was chosen, and whether earlier decisions were later confirmed, revised, or superseded.

All storage, embeddings, full-text search, cross-encoder re-ranking, and default LLM inference run locally on your machine using SQLite, ChromaDB, Sentence Transformers (`all-MiniLM-L6-v2` and `cross-encoder/ms-marco-MiniLM-L-6-v2`), and Ollama (`llama3.2` by default). No external API key is required for local operation.

---

## How WhyThen Works in 4 Simple Steps

1. **Ingest**: Point WhyThen to a local notes folder or upload files. It hashes each file with SHA-256 (skipping unchanged files), splits notes by Markdown heading, extracts dates, and saves text in SQLite + FTS5 alongside vector embeddings in ChromaDB.
2. **Retrieve and Re-rank**: When you ask a question, WhyThen searches both meaning (ChromaDB vectors) and exact keywords (SQLite FTS5 BM25), merges them with Reciprocal Rank Fusion, filters by date bounds if provided, and jointly scores the top 20 candidates with a local neural cross-encoder blended with temporal fit.
3. **Ground and Answer**: The top-5 verified chunks are passed to your local LLM (`llama3.2` via Ollama). WhyThen checks which `[chunk_id]` citations appear in the answer, attaches a coverage badge, and explicitly abstains if your notes lack evidence.
4. **Trace Decisions Over Time**: In the Decision Timeline view, chronologically ordered chunks are classified into `initial_choice`, `confirms`, `revises`, `supersedes`, `unfinished_plan`, or `proposal` — without guessing relationships from date order alone.

![WhyThen 6-Stage Hybrid RAG Pipeline](docs/benchmarks/figures/hybrid_reranking_pipeline.png)

---

## Why WhyThen Differs from Standard RAG

| Capability | Standard Cloud RAG | WhyThen |
| :--- | :--- | :--- |
| Temporal awareness | Treats all chunks as contemporaneous | Extracts frontmatter and in-text event dates (`high`, `medium`, `low` confidence), supports hard date bounds, and blends temporal fit |
| Retrieval and ranking | Single vector or keyword lookup | Dense cosine search (ChromaDB) + sparse BM25 (SQLite FTS5) + RRF (`k = 60`) + neural cross-encoder (`ms-marco-MiniLM-L-6-v2`) + `TemporalReranker` |
| Decision lineage | Flat summarization | Reconstructs chronological milestones with explicit relationship states (`initial_choice`, `confirms`, `revises`, `supersedes`, `unfinished_plan`, `proposal`) |
| Grounding and abstention | Guesses when context is missing | Validates `[chunk_id]` citations against retrieved sources, attaches coverage badges, and drops irrelevant noise before generation |
| Sync reliability | Vector index can drift from DB | SQLite is authoritative with `vector_synced` tracking and automatic startup reconciliation against ChromaDB |
| Performance visibility | Opaque latency | Built-in `LLMUsageMetrics`, `GET /api/metrics`, Prometheus export, structured JSON logs with `X-Request-ID`, and benchmark suite |
| Determinism & retries | Unvalidated `json.loads()` on stochastic output | `temperature=0.0` + `seed=42`, JSON-schema constrained decoding, strict Pydantic validation, transport backoff, and repair retries |
| Privacy boundary | Sends notes to cloud APIs | Runs locally by default with anonymized ChromaDB telemetry disabled and filesystem/upload sandboxing |

---

## Key Features

- **Incremental Ingestion Pipeline**: Scans local folders for `.md`, `.markdown`, `.txt`, and `.pdf` files using SHA-256 content hashes to skip unchanged files. Supports asynchronous folder scanning and browser multi-file uploads (`202 Accepted` with background job polling).
- **Bi-Temporal Metadata Extraction**: Reads `date: YYYY-MM-DD` from YAML-style frontmatter (falling back to file modification time) and extracts chunk-level event dates using keyword-prefixed patterns (`Date:`, `Decided on`, `As of`, `Meeting date`, `Log for`) and general date regexes.
- **Hybrid Search + Neural Cross-Encoder**: Combines ChromaDB cosine similarity, SQLite FTS5 BM25 (`porter unicode61` tokenizer), Reciprocal Rank Fusion (`k = 60`), and `cross-encoder/ms-marco-MiniLM-L-6-v2` (with automatic `activation_fn` detection to avoid double-sigmoiding and graceful offline fallback).
- **Temporal Reranker with Noise Guard and Rescue**: Blends cross-encoder probability, hybrid score, and temporal fit (`0.48 CE + 0.32 Hybrid + 0.20 Date` by default). Filters unrelated noise while rescuing strongly relevant cross-encoder matches whose bi-encoder score was marginal.
- **Citation-Grounded Q&A**: Validates bracketed `[chunk_id]` citations against retrieved chunks and surfaces three coverage badges: `Supported by Notes` (`supported`), `Partially Supported` (`partial`), and `No Direct Evidence` (`no_evidence_found`).
- **Chronological Decision Timeline**: Orders topic-relevant chunks chronologically and synthesizes milestones using schema-constrained JSON decoding (`LLMDecisionTimelineOutput`, `extra="forbid"`, `YYYY-MM-DD` validation, `DecisionRelation` enum) with bounded validation-feedback retries before falling back deterministically to structural/semantic heuristics.
- **Self-Healing Startup Reconciliation**: On startup, `ReconciliationService` backfills SQLite chunks marked `vector_synced = 0` into ChromaDB and purges orphaned vectors removed from SQLite.
- **Monitoring, Observability, and Benchmarking**: Correlates every request with `X-Request-ID`, emits structured JSON logs, tracks rolling latency/token/retry/schema-pass-rate telemetry in `MetricsRegistry`, exposes `GET /api/metrics` and `GET /api/metrics/prometheus`, and includes `scripts/benchmark_inference.py`.
- **Interactive Dark-Mode Workspace**: Single-page React 19 + TypeScript UI featuring five views, a slide-over citation drawer, confirmation modals, and an interactive HTML5 Canvas ASCII simulation (Jellyfish and Dragonfly modes) on the Ask WhyThen screen.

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

## Architecture and Diagrams

### 1. System Architecture Overview

```mermaid
flowchart LR
    subgraph Sources["Local Sources"]
        FS["Local Folder<br/>(.md, .txt, .pdf)"]
        UP["Browser Upload<br/>(data/uploads)"]
    end

    subgraph Ingest["Ingestion Pipeline"]
        SEC["Security Sandbox<br/>(path check + sanitize)"]
        SCAN["SHA-256 Diff Scanner"]
        PARSE["Parser + Heading Chunker<br/>+ Date Extraction"]
        EMB["Bi-Encoder<br/>(all-MiniLM-L6-v2)"]
    end

    subgraph Storage["Authoritative Local Storage"]
        SQL["SQLite (WAL)<br/>documents, chunks, chunks_fts, ingestion_jobs"]
        VEC["ChromaDB (cosine HNSW)<br/>whythen_chunks"]
    end

    subgraph Retrieval["Retrieval, Reranking &amp; Synthesis"]
        HYB["Dense + FTS5 BM25<br/>+ RRF (k=60)"]
        CE["Cross-Encoder<br/>(ms-marco-MiniLM-L-6-v2)"]
        RR["TemporalReranker<br/>+ Relevance Guard"]
        QA["AnswerGenerator<br/>(Citations + Abstention)"]
        TL["DecisionTimelineBuilder<br/>(Schema + Repair / Fallback)"]
        LLM["Ollama (llama3.2)<br/>format=schema, temp=0, seed=42"]
        OBS["Observability<br/>(JSON logs, /api/metrics, Prometheus)"]
    end

    subgraph Client["React 19 + Vite UI"]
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
    HYB --> CE --> RR
    RR --> QA --> LLM
    SQL --> TL --> LLM
    VEC --> TL
    HYB -. "stage timings" .-> OBS
    LLM -. "tokens, retries, schema rate" .-> OBS
    QA --> UI
    TL --> UI
```

### 2. End-to-End Query Flow

```mermaid
sequenceDiagram
    actor User
    participant UI as React UI
    participant API as FastAPI (/api/ask)
    participant DB as ChromaDB + SQLite FTS5
    participant CE as Cross-Encoder
    participant RR as TemporalReranker
    participant LLM as Ollama (llama3.2)

    User->>UI: Ask question (+ optional date range)
    UI->>API: POST /api/ask
    API->>DB: Dense cosine search + BM25 search (pool = 20)
    DB-->>API: Ranked candidate chunk IDs
    API->>API: Merge via RRF (k = 60) and apply date bounds
    API->>CE: Score (query, chunk) pairs
    CE-->>API: Normalized probabilities [0, 1] (or None if offline)
    API->>RR: Blend CE + Hybrid + Temporal fit, drop noise
    RR-->>API: Top-5 grounded SourceCitations
    API->>LLM: Context excerpts + strict citation prompt
    LLM-->>API: Draft answer + token/latency telemetry
    API->>API: Verify [chunk_id] citations & assign coverage badge
    API-->>UI: AskResponse (answer, coverage, sources)
    UI-->>User: Render answer with clickable Citation Drawer
```

### 3. Decision Relationship Classification

WhyThen inspects explicit section headings and semantic cues rather than assuming a later note always revises an earlier one:

```mermaid
flowchart TD
    CHUNK["Chronological Note Chunk<br/>(heading + text + event_date)"] --> HCHECK{"Explicit cue in heading<br/>or decision statement?"}
    HCHECK -- "Initial Choice / first pick" --> INIT["initial_choice<br/>Baseline decision"]
    HCHECK -- "Confirms / retains" --> CONF["confirms<br/>Re-evaluates and keeps prior choice"]
    HCHECK -- "Revises / extends" --> REV["revises<br/>Modifies or refines an existing choice"]
    HCHECK -- "Supersedes / replaces" --> SUP["supersedes<br/>Overrules or replaces an earlier choice"]
    HCHECK -- "Unfinished / roadmap / pending" --> UNF["unfinished_plan<br/>Deferred post-MVP work"]
    HCHECK -- "Candidate / alternative" --> PROP["proposal<br/>Evaluated option not yet chosen"]
```

### 4. Scoring Formula

In `app/retrieval/reranker.py`, sparse BM25 scores are min-max normalized to `[0, 1]`, and `cross-encoder/ms-marco-MiniLM-L-6-v2` raw logits are mapped to `[0, 1]` via clamped sigmoid:

```text
base_relevance = 0.65 * semantic_score + 0.35 * normalized_bm25
hybrid_base    = (0.50 * semantic_score + 0.30 * normalized_bm25) / 0.80

# With cross-encoder enabled (default cross_encoder_weight = 0.60, temporal_weight = 0.20):
content_score  = 0.60 * ce_score + 0.40 * hybrid_base
final_score    = 0.80 * content_score + 0.20 * temporal_fit
               = 0.48 * ce_score + 0.32 * hybrid_base + 0.20 * temporal_fit

# Automatic offline/disabled fallback (when cross_encoder_scores is None):
final_score    = 0.50 * semantic_score + 0.30 * normalized_bm25 + 0.20 * temporal_fit
```

Relevance guard rules:
- When cross-encoder scores are available: drops chunks with `ce_score < 0.05` and `base_relevance < 0.20`; drops chunks below the bi-encoder/BM25 floor unless rescued by a strong cross-encoder match (`ce_score >= 0.35`).
- In fallback mode: drops chunks where `base_relevance < 0.20` and `semantic_score < 0.25` and `normalized_bm25 < 0.10`.

### 5. SQLite Schema

Defined in `app/storage/database.py` (`foreign_keys = ON`, `journal_mode = WAL`, `busy_timeout = 5000`):

- `documents`: Source path, filename, SHA-256 `content_hash`, file type, title, `document_date`, timestamps, and status (`indexed`, `modified`, `removed`, `failed`).
- `chunks`: Chunk text, heading, optional PDF page number, extracted `event_date`, `date_confidence` (`high`, `medium`, `low`), source path, and `vector_synced` flag.
- `chunks_fts`: FTS5 virtual table (`tokenize = 'porter unicode61'`) kept synchronized automatically via `INSERT`, `UPDATE`, and `DELETE` triggers on `chunks`.
- `ingestion_jobs`: Tracks background folder and upload jobs (`pending`, `running`, `completed`, `failed`), progress counts, and error summaries.

---

## Determinism, Schemas, and Retries

WhyThen constrains structured LLM output at three layers instead of trusting free-form text:

1. **Decoding-layer determinism**: Both Ollama and OpenAI requests default to `temperature: 0.0` and `seed: 42`. Structured calls attach the Pydantic JSON Schema (`format: schema` on Ollama; strict `response_format: {"type": "json_schema", ...}` on OpenAI).
2. **Strict schema validation**: `LLMDecisionTimelineOutput` and `LLMDecisionMilestone` (`app/schemas/decision.py`) enforce `extra="forbid"`, non-empty required strings, the 6-state `DecisionRelation` `Literal` enum, and `YYYY-MM-DD` validation on `event_date`.
3. **Two-tier retry & safe fallback**: Transient HTTP/timeout errors (`429`, `500`, `502`, `503`, `504`, timeouts) use exponential backoff (`WHYTHEN_LLM_MAX_RETRIES`), while unreachable local daemons (`ConnectError`) fail fast. Malformed JSON or Pydantic `ValidationError` triggers bounded validation-feedback repair retries (`WHYTHEN_LLM_SCHEMA_RETRIES`) before falling back explicitly to `_heuristic_fallback()`.

```mermaid
flowchart TD
    REQ["generate_structured(prompt, LLMDecisionTimelineOutput)"] --> CALL["LLM Call<br/>temp=0.0, seed=42, format=schema"]
    CALL --> NET{"Transient HTTP<br/>429/5xx or timeout?"}
    NET -- "Yes (retries left)" --> BO["Exponential backoff<br/>retry transport"] --> CALL
    NET -- "ConnectError / exhausted" --> FB["Explicit heuristic fallback<br/>(record used_fallback=true)"]
    NET -- "Response received" --> PARSE["Extract JSON +<br/>model_validate(strict schema)"]
    PARSE -- "Valid" --> OK["Return typed Pydantic object<br/>(record schema_validated=true)"]
    PARSE -- "JSONDecodeError /<br/>ValidationError" --> CHK{"Repair retries<br/>remaining?"}
    CHK -- "Yes" --> FIX["Append exact error + schema<br/>to repair prompt"] --> CALL
    CHK -- "No" --> FB
```

**Verified live check (`llama3.2`, 2 passes)**: Both passes validated on **attempt 1** (`schema_pass_rate: 1.0`, `0` repair retries, `0` fallbacks) and produced identical relation classifications (`initial_choice`, `confirms`). Because local CPU models can still exhibit minor phrasing variance even at `temperature=0.0` and `seed=42`, strict schema validation ensures structural and enum determinism regardless of wording drift.

---

## Monitoring and Observability

Observability runs entirely in-process via `app/observability.py` with zero external telemetry servers required:

- **Request Correlation**: FastAPI middleware generates or echoes `X-Request-ID` on every response and stores it in a `ContextVar` attached to every structured JSON log line (`http_request`, `hybrid_search`, `llm_generate`, `structured_generation_validated`, `structured_generation_retry`, `timeline_heuristic_fallback`).
- **Rolling Metrics Registry (`MetricsRegistry`)**: Thread-safe `deque(maxlen=500)` windows track:
  - **HTTP**: request counts, 4xx/5xx error counts, status-code breakdown, and `p50` / `p95` / `mean` / `max` latency per route.
  - **Retrieval**: total searches, cross-encoder usage vs. fallback count, zero-hit count, and per-stage latency percentiles (`embed_ms`, `dense_ms`, `fts_ms`, `rrf_ms`, `fetch_ms`, `cross_encoder_ms`, `rerank_ms`, `total_ms`).
  - **LLM & Structured Output**: calls by provider, errors, cumulative prompt/completion tokens, TTFT, `eval_tok_per_sec`, transport retries, `schema_pass_rate`, `repair_retries_total`, and `fallbacks_used`.
- **Endpoints**:
  - `GET /api/metrics` — full JSON snapshot.
  - `GET /api/metrics/prometheus` — Prometheus text exposition format (`0.0.4`, `whythen_*` metrics) ready to scrape directly.

---

## Performance and Benchmarks

Measured locally on **AMD Ryzen 5 5600H (12 logical threads, CPU)** with `llama3.2` (`3.2B`, `Q4_K_M`, Ollama `0.40.16`), `all-MiniLM-L6-v2`, and `cross-encoder/ms-marco-MiniLM-L-6-v2`.

See the full standalone report, per-run KV-cache analysis, raw JSON data, and optimization takeaways in **[docs/BENCHMARKS.md](docs/BENCHMARKS.md)**.

| Metric | Measured Value | Notes |
| :--- | ---: | :--- |
| Warm retrieval total (P50 / P95) | `1,370.7 ms / 1,623.5 ms` | 20 fused candidates, cross-encoder enabled |
| Retrieval without cross-encoder | `~95.3 ms` | Sum of non-reranker P50 stages |
| Cross-encoder stage (P50) | `1,290.4 ms` | 93.1% of warm retrieval stage sum on CPU |
| LLM cold load (`short_qa`) | `18.9 s` (`8.2 s` load) | First call loads `llama3.2` into RAM |
| LLM prompt eval (uncached, CPU) | `~70–78 tok/s` | Run 1 on 717–801 prompt tokens |
| LLM generation (steady-state CPU) | `~7.4–8.4 tok/s` | `num_predict=128`, `temperature=0.0` |
| End-to-end RAG QA (uncached, warm model) | `27.7 s` | 801 prompt tok + 128 gen tok (TTFT `13.9 s`) |

![Retrieval Pipeline Stage Breakdown](docs/benchmarks/figures/retrieval_latency_breakdown.png)

![Local LLM Inference Latency and Throughput](docs/benchmarks/figures/llm_latency_and_throughput.png)

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| Backend API | Python 3.11+ (3.12 recommended), FastAPI, Uvicorn, Pydantic v2, pydantic-settings, httpx, python-multipart |
| Storage and Search | SQLite (WAL mode + FTS5 BM25), ChromaDB (persistent local HNSW cosine collection) |
| AI and Parsing | Sentence Transformers (`all-MiniLM-L6-v2` bi-encoder + `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker), Ollama (`llama3.2` default), optional OpenAI-compatible API, PyMuPDF (`pymupdf`), python-dateutil, Markdown |
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS v4, React Router v7, Axios, Lucide React, clsx, tailwind-merge |
| Legacy Prototype | Streamlit (`ui/streamlit_app.py`) |
| Tooling and Testing | uv, pytest, pytest-asyncio, oxlint |

---

## Project Structure

```text
WhyThen/
|-- app/
|   |-- api/
|   |   |-- main.py                 # FastAPI app, lifespan init/reconcile, X-Request-ID middleware, CORS, SPA fallback
|   |   |-- routes_dashboard.py     # GET /api/dashboard/summary
|   |   |-- routes_decisions.py     # GET /api/decisions/timeline
|   |   |-- routes_ingest.py        # Folder scan, upload, jobs, documents list & delete
|   |   |-- routes_observability.py # GET /api/metrics, GET /api/metrics/prometheus
|   |   |-- routes_search.py        # POST /api/search, POST /api/ask
|   |   `-- routes_settings.py      # GET/POST /api/settings, POST /api/settings/reindex
|   |-- decisions/
|   |   `-- timeline.py             # Schema-validated LLM synthesis + logged heuristic fallback
|   |-- generation/
|   |   |-- answerer.py             # Context assembly, citation validation, coverage classification
|   |   |-- llm.py                  # Ollama/OpenAI/Mock client, schema decoding, backoff + repair retries, metrics
|   |   `-- prompts.py              # QA and decision synthesis system prompts
|   |-- ingestion/
|   |   |-- chunker.py              # Heading-aware section splitter and overlapping word-window chunker
|   |   |-- metadata.py             # Frontmatter and in-text event date extraction
|   |   |-- normalize.py            # Text normalization and title extraction
|   |   |-- parsers.py              # Markdown, TXT, and PDF (PyMuPDF) parsers
|   |   `-- scanner.py              # SHA-256 incremental directory scanner
|   |-- retrieval/
|   |   |-- cross_encoder.py        # Lazy SentenceTransformers CrossEncoder + offline fallback
|   |   |-- embeddings.py           # Lazy SentenceTransformer bi-encoder loader
|   |   |-- fusion.py               # Reciprocal Rank Fusion (k=60)
|   |   |-- reranker.py             # TemporalReranker (CE + Hybrid + Date fit + noise guard)
|   |   `-- vector_store.py         # Persistent ChromaDB wrapper (telemetry disabled)
|   |-- schemas/                    # Pydantic models for chunk, dashboard, decision, document, query
|   |-- services/                   # Orchestration (ingest, search, decision, settings, reconciliation)
|   |-- storage/
|   |   |-- database.py             # SQLite schema, FTS5 triggers, safe column migrations
|   |   `-- repositories.py         # Document, Chunk (including FTS5 BM25), and Job repositories
|   |-- config.py                   # WHYTHEN_* environment settings
|   |-- observability.py            # ContextVar request ID, JSON logging, MetricsRegistry, Prometheus export
|   `-- security.py                 # Path sandboxing, extension allowlist, filename sanitization, size cap
|-- docs/
|   |-- BENCHMARKS.md               # Standalone benchmark report with figures and analysis
|   |-- benchmarks/
|   |   |-- figures/                # Pipeline diagram and latency/throughput PNG charts
|   |   |-- inference_benchmark.json
|   |   `-- inference_benchmark.md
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
|-- scripts/
|   `-- benchmark_inference.py      # Reproducible retrieval + streaming LLM benchmark CLI
|-- tests/                          # Unit, integration, regression, telemetry, and live Ollama tests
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
| `WHYTHEN_EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Sentence Transformers bi-encoder model name |
| `WHYTHEN_RERANKER_ENABLED` | `true` | Enable or disable neural cross-encoder re-ranking |
| `WHYTHEN_RERANKER_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Local Sentence Transformers CrossEncoder model |
| `WHYTHEN_RERANKER_TOP_K` | `20` | Maximum fused candidates scored by the cross-encoder |
| `WHYTHEN_RERANKER_WEIGHT` | `0.60` | Blend weight for cross-encoder score inside content relevance |
| `WHYTHEN_LLM_PROVIDER` | `ollama` | LLM backend: `ollama`, `openai`, or `mock` |
| `WHYTHEN_LLM_MODEL` | `llama3.2` | Model tag for Ollama or model name for OpenAI-compatible API |
| `WHYTHEN_OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama server base URL |
| `WHYTHEN_OPENAI_API_KEY` | *(empty)* | API key (only used when `WHYTHEN_LLM_PROVIDER=openai`) |
| `WHYTHEN_OPENAI_BASE_URL` | *(empty)* | Optional custom OpenAI-compatible endpoint (defaults to `https://api.openai.com/v1`) |
| `WHYTHEN_LLM_TEMPERATURE` | `0.0` | Sampling temperature for Ollama and OpenAI requests |
| `WHYTHEN_LLM_SEED` | `42` | Random seed passed for reproducible generation |
| `WHYTHEN_LLM_MAX_RETRIES` | `2` | Max transport retries on transient HTTP (`429`/`5xx`) or timeout errors |
| `WHYTHEN_LLM_SCHEMA_RETRIES` | `2` | Max validation-feedback JSON repair retries for structured output |
| `WHYTHEN_LLM_RETRY_BACKOFF_SECONDS` | `0.5` | Base exponential backoff delay between transient transport retries |

Additional runtime preferences saved from the Settings screen are persisted to `data/settings.json` (git-ignored): `ollama_base_url`, `llm_model`, `embedding_model`, `knowledge_base_dir`, `upload_dir`, `top_k`, `timezone`, `chunk_size`, `chunk_overlap`, `semantic_weight`, `keyword_weight`, `temporal_weight`, and `relevance_threshold`.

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
| `POST` | `/api/search` | Hybrid + cross-encoder search returning ranked `SourceCitation` items | `200`, `500` |
| `POST` | `/api/ask` | Grounded Q&A returning `answer`, `coverage`, `sources`, `timeline`, `limitations` | `200`, `500` |
| `GET` | `/api/decisions/timeline` | Reconstruct chronological timeline (`topic`, optional `date_from`, `date_to`) | `200`, `500` |
| `GET` | `/api/settings` | Read current settings (`data/settings.json` or defaults) | `200` |
| `POST` | `/api/settings` | Validate and persist settings; indicates whether re-indexing is required | `200`, `400` |
| `POST` | `/api/settings/reindex` | Reset ChromaDB collection and re-index all registered documents on disk | `200`, `500` |
| `GET` | `/api/metrics` | In-memory JSON observability snapshot (HTTP, retrieval, LLM, structured output) | `200` |
| `GET` | `/api/metrics/prometheus` | Prometheus text exposition format (`0.0.4`, `whythen_*` metrics) | `200` |

### Quick API Examples (PowerShell)

```powershell
# Health check
Invoke-RestMethod http://127.0.0.1:8000/api/health

# Index the included sample notes
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/ingest/folder `
  -ContentType "application/json" `
  -Body '{"folder_path":"sample_notes"}'

# Hybrid + cross-encoder search with optional date bounds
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

- **Local-First Defaults**: Uses local SQLite, persistent ChromaDB with `anonymized_telemetry=False`, local Sentence Transformers bi-encoder/cross-encoder models, and localhost Ollama. No cloud calls occur unless `WHYTHEN_LLM_PROVIDER` is explicitly switched to `openai`.
- **Restricted CORS**: `app/api/main.py` allows only `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, and `http://127.0.0.1:3000`.
- **Directory Sandboxing**: `validate_safe_directory` in `app/security.py` resolves symlinks, rejects empty or non-existent paths, prohibits filesystem roots (such as `/` or `C:\`), and blocks sensitive/system folders (`.ssh`, `.aws`, `.gnupg`, `.git`, `Windows`, `System32`, `Program Files`, `etc`, `var`, `proc`, `sys`, `bin`, `sbin`).
- **Upload Hardening**: `sanitize_upload_filename` strips path traversal prefixes, restricts extensions to `.md`, `.markdown`, `.txt`, and `.pdf`, sanitizes filename characters, truncates overly long stems, and prepends a unique 8-character hex prefix. `validate_file_size` enforces a 25 MB maximum per uploaded file.
- **No Duplicate Upload Indexing**: The folder scanner skips `data/uploads` internally so managed uploads are not double-indexed when scanning parent directories.
- **Repository Hygiene**: `.env`, `data/`, `*.db`, and `*.sqlite` are excluded from version control in `.gitignore`.

---

## Testing and Verification

Run automated backend tests, benchmarks, frontend builds, or live smoke verification:

```powershell
# Fast unit tests (schemas, retries, observability, telemetry, cross-encoder; no Ollama needed)
uv run pytest tests/test_structured_retries.py tests/test_observability.py tests/test_cross_encoder_reranker.py tests/test_llm_telemetry.py -v

# Core storage, ingestion, timeline, and end-to-end retrieval/QA suite
uv run pytest tests/test_storage.py tests/test_ingestion.py tests/test_timeline_classification.py tests/test_retrieval_and_qa.py -v

# Reproducible retrieval + streaming LLM benchmark (writes docs/benchmarks/*)
uv run python scripts/benchmark_inference.py --model llama3.2 --warm-runs 3 --retrieval-runs 3 --max-tokens 128

# Live Ollama Q&A test (requires Ollama running with the configured model)
uv run pytest tests/test_live_ollama_qa.py -v -s

# End-to-end API and SPA smoke test (requires backend running on http://127.0.0.1:8000)
uv run python tests/smoke_verify.py

# Frontend type-check, production build, and lint
cd frontend
npm run build
npm run lint
```

Note: `tests/test_regression_blockers.py` uses `FastAPI TestClient` against the live local SQLite/ChromaDB configuration and creates a sample uploaded file (`test_upload_note.md`) while testing `POST /api/ingest/upload`. Remove test artifacts from the Knowledge Sources view if you run it against a personal database.

---

## Troubleshooting and Known Limitations

- **Ollama shows `Unreachable`**: Ensure Ollama is running (`ollama serve`) and the model tag configured in Settings is pulled (`ollama pull llama3.2`). Check `GET /api/health` to verify both `database` and `ollama` status fields.
- **First-run cross-encoder download**: On first search, `cross-encoder/ms-marco-MiniLM-L-6-v2` downloads into the local HuggingFace cache. If offline without a cached copy, WhyThen logs a warning once and automatically falls back to bi-encoder + BM25 + temporal ranking. Set `WHYTHEN_RERANKER_ENABLED=false` to bypass cross-encoder latency (~1.3s P50 on CPU).
- **Slow LLM responses on CPU**: Local CPU inference with `llama3.2` generates at `~7.4–8.4 tok/s`, so 128 tokens takes ~17–28 seconds. `frontend/src/services/api.ts` configures a 180-second Axios timeout and `app/generation/llm.py` defaults to a 180-second timeout for Ollama. Note that `frontend/src/lib/utils.ts` still prints "after 60 seconds" in its timeout message string.
- **Frontend cannot reach backend in dev mode**: Confirm FastAPI is listening on `http://127.0.0.1:8000` (which `frontend/vite.config.ts` proxies `/api` and `/health` to).
- **Changing embedding model or chunk boundaries**: After changing `embedding_model`, `chunk_size`, or `chunk_overlap` in Settings, click **Trigger Full Re-index** (or call `POST /api/settings/reindex`) so ChromaDB vectors match the new model dimensions and chunk boundaries.
- **PDF uploads in the browser UI**: The backend parser (`app/ingestion/parsers.py`) and security allowlist (`app/security.py`) support `.md`, `.markdown`, `.txt`, and `.pdf` (via PyMuPDF). The browser file picker in `KnowledgeSourcesView.tsx` currently filters to `.md` and `.txt`, so ingest `.pdf` notes via local folder scanning or `POST /api/ingest/upload`.
- **Current behavior of runtime knobs and structured output**:
  - `chunk_size` and `chunk_overlap` are labeled in characters in the Settings UI, while `app/ingestion/chunker.py` passes them as word-window targets (`target_words` and `overlap_words`).
  - `SearchService.search()` currently hydrates chunks one-by-one (`get_by_id` loop) and uses `TemporalReranker`'s default weights (`0.50 / 0.30 / 0.20` + `0.60` cross-encoder weight) rather than reading per-request/Settings weight overrides.
  - `SearchService.ask()` runs standard hybrid retrieval with `limit=5` regardless of the UI `answer_mode` tab (`standard`, `decision_history`, `unfinished_plans`). Full dedicated timeline reconstruction is served by `GET /api/decisions/timeline`.
  - Even with `temperature=0.0`, `seed=42`, and `format=schema`, local `llama3.2` on CPU can show minor phrasing variance across identical calls and may emit `event_date: null` unless backfilled from cited chunk metadata.
  - Metrics in `app/observability.py` are held in memory (reset on process restart); scrape `/api/metrics/prometheus` for persistent historical dashboards.

---

## Roadmap

Planned enhancements based on `sample_notes/2026-10-30_sprint_review_unfinished_plans.md` and benchmark findings:

- **Server-Sent Events (SSE) Streaming**: Stream LLM tokens to `/api/ask` in real time to cut perceived latency dramatically on CPU.
- **Timeline `event_date` Backfill**: Populate `null` milestone dates returned by the LLM from their cited chunk's extracted `event_date`.
- **Batched Chunk Hydration & Reranker Tuning**: Replace per-ID SQLite fetches with a batched `WHERE id IN (...)` query and lower/quantize `cross_encoder` overhead on CPU.
- **Enhanced PDF Table Parsing**: OCR and table boundary detection layered onto PyMuPDF for financial and tabular notes.
- **Decision Export**: Export reconstructed decision timelines to formatted Markdown or PDF reports.
- **Voice Dictation**: Offline desktop audio capture for rapid note ingestion.

---

## License

No `LICENSE` file is currently included in this repository. Add a `LICENSE` file (for example, MIT or Apache-2.0) before distributing or publishing publicly if you want to specify reuse terms.
