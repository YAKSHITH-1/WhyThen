"""
Reproducible inference and retrieval benchmark for WhyThen.

Measures:
  1. Retrieval pipeline stage latency (embed, dense ChromaDB, FTS5 BM25, RRF,
     SQLite hydration, cross-encoder reranking, TemporalReranker).
  2. Local Ollama LLM inference throughput & latency using streaming:
     cold load time, TTFT (time to first token), prompt-eval tok/s,
     generation tok/s, total latency (min / mean / p50 / p95 / max / stdev).

Usage:
  uv run python scripts/benchmark_inference.py
  uv run python scripts/benchmark_inference.py --model llama3.2 --warm-runs 3 --max-tokens 128
  uv run python scripts/benchmark_inference.py --skip-llm
"""

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
import time
from typing import Any, Dict, List, Optional

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import settings
from app.generation.llm import LLMClient
from app.generation.prompts import (
    DECISION_SYNTHESIS_SYSTEM_PROMPT,
    QA_SYSTEM_PROMPT,
    QA_USER_TEMPLATE,
)
from app.retrieval.cross_encoder import score_pairs
from app.retrieval.embeddings import embed_query
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.reranker import TemporalReranker
from app.retrieval.vector_store import vector_store
from app.schemas.chunk import ChunkRecord
from app.storage.repositories import ChunkRepository

BENCHMARK_QUERIES = [
    "Why did we migrate away from Streamlit to React?",
    "Why did we choose SQLite and ChromaDB instead of PostgreSQL?",
    "What unfinished plans are scheduled for post-MVP?",
]


def percentile(values: List[float], p: float) -> float:
    """Linear-interpolated percentile for p in [0, 100]."""
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def compute_stats(values: List[float]) -> Dict[str, float]:
    if not values:
        return {"min": 0.0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0, "stdev": 0.0}
    return {
        "min": round(min(values), 2),
        "mean": round(statistics.mean(values), 2),
        "p50": round(percentile(values, 50), 2),
        "p95": round(percentile(values, 95), 2),
        "max": round(max(values), 2),
        "stdev": round(statistics.stdev(values), 2) if len(values) > 1 else 0.0,
    }


def collect_environment_info(model: str, ollama_url: str) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": platform.python_version(),
        "cpu": platform.processor(),
        "logical_cores": os.cpu_count(),
        "embedding_model": settings.EMBEDDING_MODEL,
        "reranker_enabled": settings.RERANKER_ENABLED,
        "reranker_model": settings.RERANKER_MODEL,
        "reranker_top_k": settings.RERANKER_TOP_K,
        "llm_model": model,
        "ollama_base_url": ollama_url,
    }
    try:
        with httpx.Client(timeout=5.0) as client:
            ver = client.get(f"{ollama_url.rstrip('/')}/api/version")
            if ver.status_code == 200:
                info["ollama_version"] = ver.json().get("version")
            show = client.post(f"{ollama_url.rstrip('/')}/api/show", json={"name": model})
            if show.status_code == 200:
                details = show.json().get("details") or {}
                info["model_details"] = {
                    "family": details.get("family"),
                    "parameter_size": details.get("parameter_size"),
                    "quantization_level": details.get("quantization_level"),
                }
    except Exception:
        pass
    return info


def run_single_retrieval_timed(
    query: str,
    chunk_repo: ChunkRepository,
    reranker: TemporalReranker,
    limit: int = 5,
) -> Dict[str, Any]:
    pool = max(limit * 2, settings.RERANKER_TOP_K) if settings.RERANKER_ENABLED else limit * 2
    t_total0 = time.perf_counter()

    t0 = time.perf_counter()
    query_emb = embed_query(query)
    embed_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    dense_results = vector_store.search(query_embedding=query_emb, limit=pool)
    dense_ms = (time.perf_counter() - t0) * 1000.0
    dense_scores = dict(dense_results)

    t0 = time.perf_counter()
    sparse_chunks = chunk_repo.search_fts(query=query, limit=pool)
    fts_ms = (time.perf_counter() - t0) * 1000.0
    sparse_results = [(c.id, score) for c, score in sparse_chunks]
    sparse_scores = dict(sparse_results)

    t0 = time.perf_counter()
    fused = reciprocal_rank_fusion(dense_results, sparse_results)
    candidate_ids = [cid for cid, _ in fused[:pool]]
    rrf_ms = (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    chunks_map: Dict[str, ChunkRecord] = {}
    for cid in candidate_ids:
        chunk = chunk_repo.get_by_id(cid)
        if chunk:
            chunks_map[cid] = chunk
    fetch_ms = (time.perf_counter() - t0) * 1000.0

    ce_ms = 0.0
    ce_scores: Optional[Dict[str, float]] = None
    if settings.RERANKER_ENABLED and chunks_map:
        items = list(chunks_map.items())
        t0 = time.perf_counter()
        raw_ce = score_pairs(query, [c.text for _, c in items])
        ce_ms = (time.perf_counter() - t0) * 1000.0
        if raw_ce is not None and len(raw_ce) == len(items):
            ce_scores = {cid: s for (cid, _), s in zip(items, raw_ce)}

    t0 = time.perf_counter()
    citations = reranker.rerank(
        chunks=chunks_map,
        dense_scores=dense_scores,
        sparse_scores=sparse_scores,
        limit=limit,
        cross_encoder_scores=ce_scores,
        cross_encoder_weight=settings.RERANKER_WEIGHT,
    )
    rerank_ms = (time.perf_counter() - t0) * 1000.0

    total_ms = (time.perf_counter() - t_total0) * 1000.0
    return {
        "query": query,
        "candidates": len(chunks_map),
        "returned": len(citations),
        "embed_ms": round(embed_ms, 2),
        "dense_ms": round(dense_ms, 2),
        "fts_ms": round(fts_ms, 2),
        "rrf_ms": round(rrf_ms, 2),
        "fetch_ms": round(fetch_ms, 2),
        "cross_encoder_ms": round(ce_ms, 2),
        "rerank_ms": round(rerank_ms, 2),
        "total_ms": round(total_ms, 2),
        "citations": citations,
    }


def benchmark_retrieval(runs_per_query: int) -> Dict[str, Any]:
    chunk_repo = ChunkRepository()
    reranker = TemporalReranker(cross_encoder_weight=settings.RERANKER_WEIGHT)

    # Cold run (loads bi-encoder and cross-encoder weights)
    cold = run_single_retrieval_timed(BENCHMARK_QUERIES[0], chunk_repo, reranker)
    cold_no_cite = {k: v for k, v in cold.items() if k != "citations"}

    warm_runs: List[Dict[str, Any]] = []
    rag_citations = cold["citations"]
    for _ in range(runs_per_query):
        for q in BENCHMARK_QUERIES:
            r = run_single_retrieval_timed(q, chunk_repo, reranker)
            warm_runs.append({k: v for k, v in r.items() if k != "citations"})

    stages = [
        "embed_ms",
        "dense_ms",
        "fts_ms",
        "rrf_ms",
        "fetch_ms",
        "cross_encoder_ms",
        "rerank_ms",
        "total_ms",
    ]
    stage_stats = {s: compute_stats([r[s] for r in warm_runs]) for s in stages}
    return {
        "cold_run": cold_no_cite,
        "warm_run_count": len(warm_runs),
        "stages": stage_stats,
        "sample_rag_citations": rag_citations,
    }


def build_llm_workloads(sample_citations: List[Any]) -> List[Dict[str, str]]:
    context_lines = []
    for s in sample_citations[:5]:
        date_info = f" (Date: {s.event_date})" if s.event_date else ""
        heading_info = f" | Section: {s.heading}" if s.heading else ""
        context_lines.append(
            f"[Excerpt {s.chunk_id} | File: {s.source_path}{date_info}{heading_info}]\n{s.excerpt}\n"
        )
    context_block = "\n".join(context_lines) or (
        "[Excerpt sample_c0 | Date: 2026-09-04]\n"
        "We migrated from Streamlit to React + TypeScript + Vite for better UX and API separation."
    )

    timeline_context = (
        "--- Chunk ID: jan_c0 | Date: 2026-01-15 [Initial Choice: Local SQLite + ChromaDB] ---\n"
        "We decided to choose embedded SQLite and ChromaDB instead of PostgreSQL for local-first simplicity.\n\n"
        "--- Chunk ID: apr_c0 | Date: 2026-04-15 [Confirms: ChromaDB for MVP] ---\n"
        "We decided to confirm ChromaDB for MVP while noting LanceDB as a future Phase 2 candidate.\n\n"
        "--- Chunk ID: jul_c0 | Date: 2026-07-25 [Supersedes: Static Similarity Reranking] ---\n"
        "We decided to supersede pure similarity ranking with time-aware reranking."
    )

    return [
        {
            "name": "short_qa",
            "system": "You are a concise technical assistant. Answer in 2 sentences.",
            "user": "Explain hybrid search combining BM25 and dense vectors.",
        },
        {
            "name": "rag_qa_5_chunks",
            "system": QA_SYSTEM_PROMPT,
            "user": QA_USER_TEMPLATE.format(
                context_block=context_block,
                question="Why did we migrate away from Streamlit to React?",
            ),
        },
        {
            "name": "timeline_json",
            "system": DECISION_SYNTHESIS_SYSTEM_PROMPT,
            "user": (
                "Topic: Database Choice\n\n"
                f"Chronological Notes:\n{timeline_context}\n\n"
                "Extract the decision timeline in the requested JSON format."
            ),
        },
    ]


def benchmark_llm(
    model: str,
    ollama_url: str,
    warm_runs: int,
    max_tokens: int,
    sample_citations: List[Any],
    timeout: float = 240.0,
) -> Dict[str, Any]:
    client = LLMClient()
    client.provider = "ollama"
    client.model = model
    client.ollama_url = ollama_url
    options = {"temperature": 0.0, "seed": 42, "num_predict": max_tokens}

    workloads = build_llm_workloads(sample_citations)

    # 1 cold run using short_qa (captures model load_duration)
    _, cold_metrics = client.generate_with_metrics(
        workloads[0]["system"],
        workloads[0]["user"],
        stream=True,
        options=options,
        timeout=timeout,
    )
    if cold_metrics.error:
        return {"error": cold_metrics.error, "cold_run": cold_metrics.to_dict(), "workloads": {}}

    results: Dict[str, Any] = {}
    for w in workloads:
        runs: List[Dict[str, Any]] = []
        for i in range(warm_runs):
            print(f"  [LLM] {w['name']} run {i + 1}/{warm_runs} ...", flush=True)
            _, m = client.generate_with_metrics(
                w["system"],
                w["user"],
                stream=True,
                options=options,
                timeout=timeout,
            )
            runs.append(m.to_dict())
            if m.error:
                break

        ok_runs = [r for r in runs if not r.get("error")]
        ttft_vals = [r["ttft_ms"] for r in ok_runs if r.get("ttft_ms") is not None]
        results[w["name"]] = {
            "runs": runs,
            "summary": {
                "prompt_tokens_mean": round(statistics.mean(r["prompt_tokens"] for r in ok_runs), 1) if ok_runs else 0.0,
                "completion_tokens_mean": round(statistics.mean(r["completion_tokens"] for r in ok_runs), 1) if ok_runs else 0.0,
                "ttft_ms": compute_stats(ttft_vals),
                "total_ms": compute_stats([r["total_ms"] for r in ok_runs]),
                "prompt_eval_tok_per_sec": compute_stats([r["prompt_eval_tok_per_sec"] for r in ok_runs]),
                "eval_tok_per_sec": compute_stats([r["eval_tok_per_sec"] for r in ok_runs]),
            },
        }

    return {
        "options": options,
        "cold_run": cold_metrics.to_dict(),
        "workloads": results,
    }


def render_markdown(report: Dict[str, Any]) -> str:
    env = report["environment"]
    lines = [
        "# WhyThen Inference & Retrieval Benchmark",
        "",
        f"- **Timestamp (UTC)**: `{env['timestamp_utc']}`",
        f"- **OS**: `{env['os']}` | **Python**: `{env['python']}`",
        f"- **CPU**: `{env.get('cpu')}` ({env.get('logical_cores')} logical cores)",
        f"- **LLM Model**: `{env['llm_model']}`"
        + (
            f" ({env['model_details'].get('parameter_size')}, {env['model_details'].get('quantization_level')})"
            if env.get("model_details")
            else ""
        ),
        f"- **Ollama Version**: `{env.get('ollama_version', 'n/a')}`",
        f"- **Embedding Model**: `{env['embedding_model']}`",
        f"- **Cross-Encoder**: `{env['reranker_model']}` (enabled: `{env['reranker_enabled']}`, top-K: `{env['reranker_top_k']}`)",
        "",
    ]

    ret = report.get("retrieval")
    if ret:
        lines += [
            "## Retrieval Pipeline Stage Breakdown (Warm Runs)",
            "",
            f"Cold first run (including model load): `{ret['cold_run']['total_ms']} ms` "
            f"(embed `{ret['cold_run']['embed_ms']} ms`, cross-encoder `{ret['cold_run']['cross_encoder_ms']} ms`). "
            f"Warm samples: `{ret['warm_run_count']}`.",
            "",
            "| Stage | Min (ms) | Mean (ms) | P50 (ms) | P95 (ms) | Max (ms) | Stdev (ms) |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for stage, st in ret["stages"].items():
            lines.append(
                f"| `{stage}` | {st['min']} | {st['mean']} | {st['p50']} | {st['p95']} | {st['max']} | {st['stdev']} |"
            )
        lines.append("")

    llm = report.get("llm")
    if llm:
        lines += ["## Local LLM Inference Benchmark (Streaming)", ""]
        if llm.get("error"):
            lines.append(f"Benchmark skipped/failed: `{llm['error']}`")
        else:
            cold = llm["cold_run"]
            lines += [
                f"Options: `{json.dumps(llm['options'])}`",
                "",
                f"Cold run (`short_qa`): total `{cold['total_ms']} ms`, model load `{cold['load_ms']} ms`, "
                f"TTFT `{cold['ttft_ms']} ms`, gen `{cold['eval_tok_per_sec']} tok/s`.",
                "",
                "| Workload | Prompt Tok | Gen Tok | TTFT P50 / P95 (ms) | Total P50 / P95 (ms) | Prompt Eval (tok/s mean) | Gen (tok/s P50 / mean) |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
            for name, data in llm["workloads"].items():
                s = data["summary"]
                lines.append(
                    f"| `{name}` | {s['prompt_tokens_mean']} | {s['completion_tokens_mean']} | "
                    f"{s['ttft_ms']['p50']} / {s['ttft_ms']['p95']} | "
                    f"{s['total_ms']['p50']} / {s['total_ms']['p95']} | "
                    f"{s['prompt_eval_tok_per_sec']['mean']} | "
                    f"{s['eval_tok_per_sec']['p50']} / {s['eval_tok_per_sec']['mean']} |"
                )
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark WhyThen retrieval and Ollama LLM inference.")
    parser.add_argument("--model", default=settings.LLM_MODEL)
    parser.add_argument("--ollama-url", default=settings.OLLAMA_BASE_URL)
    parser.add_argument("--warm-runs", type=int, default=3)
    parser.add_argument("--retrieval-runs", type=int, default=3)
    parser.add_argument("--max-tokens", type=int, default=128)
    parser.add_argument("--timeout", type=float, default=240.0)
    parser.add_argument("--skip-llm", action="store_true")
    parser.add_argument("--skip-retrieval", action="store_true")
    parser.add_argument("--out-dir", default="docs/benchmarks")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    report: Dict[str, Any] = {
        "environment": collect_environment_info(args.model, args.ollama_url),
    }

    sample_citations: List[Any] = []
    if not args.skip_retrieval:
        print("Running retrieval pipeline benchmark...", flush=True)
        ret = benchmark_retrieval(args.retrieval_runs)
        sample_citations = ret.pop("sample_rag_citations", [])
        report["retrieval"] = ret

    if not args.skip_llm:
        print(f"Running Ollama LLM benchmark ({args.model}, warm_runs={args.warm_runs}, max_tokens={args.max_tokens})...", flush=True)
        report["llm"] = benchmark_llm(
            model=args.model,
            ollama_url=args.ollama_url,
            warm_runs=args.warm_runs,
            max_tokens=args.max_tokens,
            sample_citations=sample_citations,
            timeout=args.timeout,
        )

    json_path = out_dir / "inference_benchmark.json"
    md_path = out_dir / "inference_benchmark.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_content = render_markdown(report)
    md_path.write_text(md_content, encoding="utf-8")

    print("\n" + md_content)
    print(f"\nSaved: {json_path}\nSaved: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
