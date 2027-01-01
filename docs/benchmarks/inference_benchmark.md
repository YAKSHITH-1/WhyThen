# WhyThen Inference & Retrieval Benchmark

- **Timestamp (UTC)**: `2027-01-01T17:47:40.909651+00:00`
- **OS**: `Windows 11 (AMD64)` | **Python**: `3.13.14`
- **CPU**: `AMD64 Family 25 Model 80 Stepping 0, AuthenticAMD` (12 logical cores)
- **LLM Model**: `llama3.2` (3.2B, Q4_K_M)
- **Ollama Version**: `0.40.16`
- **Embedding Model**: `all-MiniLM-L6-v2`
- **Cross-Encoder**: `cross-encoder/ms-marco-MiniLM-L-6-v2` (enabled: `True`, top-K: `20`)

## Retrieval Pipeline Stage Breakdown (Warm Runs)

Cold first run (including model load): `6564.67 ms` (embed `2000.21 ms`, cross-encoder `4363.23 ms`). Warm samples: `9`.

| Stage | Min (ms) | Mean (ms) | P50 (ms) | P95 (ms) | Max (ms) | Stdev (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `embed_ms` | 13.97 | 17.41 | 17.5 | 21.35 | 21.96 | 2.73 |
| `dense_ms` | 3.82 | 5.16 | 5.22 | 6.16 | 6.19 | 0.81 |
| `fts_ms` | 3.75 | 4.5 | 4.39 | 5.76 | 5.78 | 0.78 |
| `rrf_ms` | 0.02 | 0.04 | 0.03 | 0.05 | 0.05 | 0.01 |
| `fetch_ms` | 58.66 | 70.46 | 68.04 | 87.91 | 88.11 | 10.47 |
| `cross_encoder_ms` | 891.57 | 1232.83 | 1290.39 | 1504.05 | 1541.45 | 236.21 |
| `rerank_ms` | 0.06 | 0.09 | 0.09 | 0.14 | 0.16 | 0.03 |
| `total_ms` | 979.94 | 1330.52 | 1370.73 | 1623.55 | 1662.14 | 244.53 |

## Local LLM Inference Benchmark (Streaming)

Options: `{"temperature": 0.0, "seed": 42, "num_predict": 128}`

Cold run (`short_qa`): total `18919.61 ms`, model load `8193.41 ms`, TTFT `11653.52 ms`, gen `7.98 tok/s`.

| Workload | Prompt Tok | Gen Tok | TTFT P50 / P95 (ms) | Total P50 / P95 (ms) | Prompt Eval (tok/s mean) | Gen (tok/s P50 / mean) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `short_qa` | 49 | 85 | 2635.64 / 2776.11 | 10393.67 / 11007.34 | 225.69 | 8.44 / 8.3 |
| `rag_qa_5_chunks` | 801 | 128 | 2710.22 / 12799.83 | 17817.81 / 26696.78 | 1983.68 | 7.41 / 7.54 |
| `timeline_json` | 717 | 128 | 2647.84 / 10849.86 | 17326.18 / 24622.57 | 1988.61 | 7.69 / 7.71 |
