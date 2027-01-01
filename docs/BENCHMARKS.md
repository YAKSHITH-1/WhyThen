# WhyThen Inference and Retrieval Benchmark Report

This report records reproducible, measured performance for WhyThen's hybrid retrieval pipeline (including the neural cross-encoder re-ranker) and local Ollama LLM inference.

Raw machine-readable output is stored alongside this report in [inference_benchmark.json](benchmarks/inference_benchmark.json) and the auto-generated summary table [inference_benchmark.md](benchmarks/inference_benchmark.md).

---

## Test Environment

| Property | Value |
| :--- | :--- |
| Timestamp (UTC) | `2027-01-01T17:47:40.909651+00:00` |
| Operating System | Windows 11 (`AMD64`) |
| CPU | AMD Ryzen 5 5600H (6 cores / 12 logical threads) |
| Python | `3.13.14` |
| Ollama Version | `0.40.16` |
| LLM Model | `llama3.2` (`3.2B`, `Q4_K_M` quantization) |
| LLM Options | `temperature: 0.0`, `seed: 42`, `num_predict: 128`, `stream: true` |
| Embedding Model | `all-MiniLM-L6-v2` (bi-encoder, 384-dim) |
| Cross-Encoder Model | `cross-encoder/ms-marco-MiniLM-L-6-v2` (`RERANKER_TOP_K = 20`) |
| Vector Store | ChromaDB persistent local HNSW (cosine) |
| Lexical Store | SQLite WAL + FTS5 BM25 (`porter unicode61`) |

---

## 1. Visual Pipeline Overview

![WhyThen 6-Stage Hybrid RAG Pipeline](benchmarks/figures/hybrid_reranking_pipeline.png)

---

## 2. Retrieval Pipeline Benchmark

Measured across 3 representative queries (`Why did we migrate away from Streamlit to React?`, `Why did we choose SQLite and ChromaDB instead of PostgreSQL?`, and `What unfinished plans are scheduled for post-MVP?`) with 1 cold run followed by 3 warm iterations per query (9 warm samples total).

![Retrieval Pipeline Stage Breakdown](benchmarks/figures/retrieval_latency_breakdown.png)

### Cold vs. Warm Results

- **Cold first run (includes lazy model loading)**: `6,564.67 ms`
  - `embed_ms` (bi-encoder load + encode): `2,000.21 ms`
  - `cross_encoder_ms` (cross-encoder load + 20-pair score): `4,363.23 ms`
- **Warm runs (9 samples, models resident in memory)**:

| Stage | Min (ms) | Mean (ms) | P50 (ms) | P95 (ms) | Max (ms) | Stdev (ms) | Share of Stage Sum |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `cross_encoder_ms` (20 pairs, CPU) | 891.57 | 1,232.83 | 1,290.39 | 1,504.05 | 1,541.45 | 236.21 | 93.1% |
| `fetch_ms` (SQLite chunk hydration) | 58.66 | 70.46 | 68.04 | 87.91 | 88.11 | 10.47 | 4.9% |
| `embed_ms` (`all-MiniLM-L6-v2`) | 13.97 | 17.41 | 17.50 | 21.35 | 21.96 | 2.73 | 1.3% |
| `dense_ms` (ChromaDB HNSW) | 3.82 | 5.16 | 5.22 | 6.16 | 6.19 | 0.81 | 0.4% |
| `fts_ms` (SQLite FTS5 BM25) | 3.75 | 4.50 | 4.39 | 5.76 | 5.78 | 0.78 | 0.3% |
| `rerank_ms` (`TemporalReranker`) | 0.06 | 0.09 | 0.09 | 0.14 | 0.16 | 0.03 | <0.1% |
| `rrf_ms` (Reciprocal Rank Fusion) | 0.02 | 0.04 | 0.03 | 0.05 | 0.05 | 0.01 | <0.1% |
| **`total_ms`** | **979.94** | **1,330.52** | **1,370.73** | **1,623.55** | **1,662.14** | **244.53** | — |

Note: The sum of individual P50 medians (`~1,385.7 ms`) differs slightly from the P50 of total latencies (`1,370.7 ms`), which is expected mathematically. Without the cross-encoder enabled, warm retrieval takes roughly `~95 ms`.

### Cross-Encoder Relevance Spot Check

Verified live against the indexed notes using `cross-encoder/ms-marco-MiniLM-L-6-v2` (`activation_fn: Identity()`):

- Raw logit contrast: relevant pair `9.4658` (`0.9999` after sigmoid) vs. unrelated pair `-11.4812` (`0.0000` after sigmoid).
- `"Why did we migrate away from Streamlit to React?"`: ranked the Sept 4 migration ADR `#1` (`0.5959`) ahead of Feb 10 Streamlit limitations (`0.3772`) and initial choice (`0.2558`).
- `"What unfinished plans are scheduled for post-MVP?"`: ranked `Unfinished Plans & Pending Decisions` `#1` (`0.7231`) clearly above `#2` (`0.2107`).
- `"What is the secret recipe for chocolate cake?"`: returned `0` results (filtered by the relevance guard).

---

## 3. Local LLM Inference Benchmark

Measured via Ollama's streaming `/api/generate` endpoint (`stream: true`), capturing model load time, Time to First Token (TTFT), prompt evaluation speed, and steady-state token generation throughput across three workloads:

- **`short_qa`** (49 prompt tokens, 85 generated tokens): 2-sentence conceptual question.
- **`rag_qa_5_chunks`** (801 prompt tokens, 128 generated tokens): Full grounded RAG prompt assembled from top-5 retrieved note chunks.
- **`timeline_json`** (717 prompt tokens, 128 generated tokens): Chronological decision synthesis prompt requesting structured JSON output.

![Local LLM Inference Latency and Throughput](benchmarks/figures/llm_latency_and_throughput.png)

### Cold Run (`short_qa`)

| Metric | Value |
| :--- | ---: |
| Prompt tokens | 49 |
| Completion tokens | 78 |
| Model load (`load_ms`) | 8,193.41 ms |
| Prompt eval (`prompt_eval_ms`) | 892.82 ms (54.88 tok/s) |
| Time to First Token (`ttft_ms`) | 11,653.52 ms |
| Total latency (`total_ms`) | 18,919.61 ms |
| Generation throughput | 7.98 tok/s |

### Warm Summary Across All 3 Runs per Workload

| Workload | Prompt Tok | Gen Tok | TTFT P50 / P95 (ms) | Total P50 / P95 (ms) | Prompt Eval Mean (tok/s) | Gen Tok/s (P50 / Mean) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `short_qa` | 49 | 85 | 2,635.64 / 2,776.11 | 10,393.67 / 11,007.34 | 225.69 | 8.44 / 8.30 |
| `rag_qa_5_chunks` | 801 | 128 | 2,710.22 / 12,799.83 | 17,817.81 / 26,696.78 | 1,983.68* | 7.41 / 7.54 |
| `timeline_json` | 717 | 128 | 2,647.84 / 10,849.86 | 17,326.18 / 24,622.57 | 1,988.61* | 7.69 / 7.71 |

\*Inflated by Ollama KV-cache prefix reuse on repeated runs 2 and 3. See the exact per-run separation below.

### Honest KV-Cache Breakdown (Uncached vs. Cached)

Because each workload sent an identical prompt 3 times consecutively, Ollama reused the KV cache for runs 2 and 3. Separating Run 1 (uncached prefill) from Runs 2–3 (KV-cache hit) gives the true picture:

| Workload | Run Type | `prompt_eval_ms` | Prompt Eval (tok/s) | TTFT (ms) | Total (ms) | Gen (tok/s) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| `rag_qa_5_chunks` | Run 1 (uncached) | 11,422.82 | 70.12 | 13,920.90 | 27,683.33 | 7.93 |
| `rag_qa_5_chunks` | Run 2 (KV hit) | 248.86 | 3,218.64 | 2,640.78 | 17,817.81 | 7.29 |
| `rag_qa_5_chunks` | Run 3 (KV hit) | 300.87 | 2,662.27 | 2,710.22 | 17,615.13 | 7.41 |
| `timeline_json` | Run 1 (uncached) | 9,219.61 | 77.77 | 11,761.20 | 25,433.28 | 7.94 |
| `timeline_json` | Run 2 (KV hit) | 249.07 | 2,878.73 | 2,647.84 | 16,909.55 | 7.69 |
| `timeline_json` | Run 3 (KV hit) | 238.26 | 3,009.34 | 2,630.44 | 17,326.18 | 7.50 |

When citing throughput for fresh, unseen queries on this hardware, report:
- **Uncached prompt ingestion**: `~70–78 tok/s`
- **Steady-state CPU generation**: `~7.4–8.4 tok/s`
- **End-to-end RAG QA (801 prompt tok + 128 gen tok, warm model, uncached)**: `~27.7 s` (`~1.37 s` retrieval + `~27.7 s` generation)

---

## 4. Key Bottlenecks and Optimization Opportunities

1. **CPU Token Generation (`~7.5 tok/s`)**: Generation accounts for over 90% of end-to-end Q&A latency. Adding Server-Sent Events (SSE) streaming to `POST /api/ask` will not shorten total decode time, but it cuts perceived wait time dramatically by displaying tokens as they arrive instead of blocking until completion.
2. **Cross-Encoder CPU Cost (`1,290.4 ms`, 93.1% of retrieval)**: Reducing `WHYTHEN_RERANKER_TOP_K` from `20` to `10` (or exporting an ONNX/INT8 quantized cross-encoder) can cut warm retrieval latency substantially with minimal quality impact on small personal note collections.
3. **SQLite N+1 Chunk Hydration (`68.0 ms`, 4.9% of retrieval)**: `SearchService.search()` currently fetches fused candidates one-by-one via `chunk_repo.get_by_id(cid)` inside a loop. Replacing that with a single batched `SELECT * FROM chunks WHERE id IN (...)` query should reduce `fetch_ms` to low single-digit milliseconds.
4. **Prompt Size Control**: Uncached prefill runs at `~70–78 tok/s` on CPU, so every 100 extra prompt tokens adds `~1.3–1.4 s` to TTFT. Tighter chunk excerpts directly improve time to first token.

---

## 5. How to Reproduce

Make sure Ollama is running (`ollama serve`) with your desired model pulled, then run:

```powershell
# Full retrieval + streaming LLM benchmark
uv run python scripts/benchmark_inference.py --model llama3.2 --warm-runs 3 --retrieval-runs 3 --max-tokens 128

# Retrieval-only benchmark (no Ollama required)
uv run python scripts/benchmark_inference.py --skip-llm --retrieval-runs 5

# Custom output directory or smaller model
uv run python scripts/benchmark_inference.py --model llama3.2 --out-dir docs/benchmarks
```

Output files written by the script:
- `docs/benchmarks/inference_benchmark.json` (full per-run telemetry and summary stats)
- `docs/benchmarks/inference_benchmark.md` (concise Markdown summary tables)

## 6. Telemetry Unit Tests

Deterministic unit tests for `LLMUsageMetrics`, streaming TTFT parsing, division-by-zero handling, backward compatibility, and percentile calculations live in [test_llm_telemetry.py](../tests/test_llm_telemetry.py):

```powershell
uv run pytest tests/test_llm_telemetry.py tests/test_cross_encoder_reranker.py -v
```
