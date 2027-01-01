from collections import defaultdict, deque
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import math
import threading
import time
from typing import Any, Deque, Dict, List, Optional

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_WINDOW_SIZE = 500


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 2)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(s[int(k)], 2)
    return round(s[f] * (c - k) + s[c] * (k - f), 2)


def _stats(buf: Deque[float]) -> Dict[str, float]:
    vals = list(buf)
    if not vals:
        return {"count": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0}
    return {
        "count": len(vals),
        "mean": round(sum(vals) / len(vals), 2),
        "p50": _percentile(vals, 50),
        "p95": _percentile(vals, 95),
        "max": round(max(vals), 2),
    }


def log_event(logger: logging.Logger, event: str, level: int = logging.INFO, **fields: Any) -> None:
    """Emit a structured JSON log line enriched with request correlation ID."""
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": logging.getLevelName(level),
        "event": event,
        "request_id": request_id_var.get(),
        **fields,
    }
    logger.log(level, json.dumps(record, default=str))


class MetricsRegistry:
    """Thread-safe in-memory telemetry registry with JSON snapshot and Prometheus export."""

    def __init__(self, window_size: int = _WINDOW_SIZE):
        self._lock = threading.Lock()
        self._window_size = window_size
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._started_at = time.time()
            self._requests_total: int = 0
            self._requests_errors: int = 0
            self._requests_by_route: Dict[str, Dict[str, Any]] = {}

            self._retrieval_total: int = 0
            self._retrieval_ce_used: int = 0
            self._retrieval_ce_fallbacks: int = 0
            self._retrieval_zero_hits: int = 0
            self._retrieval_stages: Dict[str, Deque[float]] = defaultdict(
                lambda: deque(maxlen=self._window_size)
            )

            self._llm_calls_total: int = 0
            self._llm_calls_errors: int = 0
            self._llm_prompt_tokens: int = 0
            self._llm_completion_tokens: int = 0
            self._llm_transport_retries: int = 0
            self._llm_latencies: Deque[float] = deque(maxlen=self._window_size)
            self._llm_ttft: Deque[float] = deque(maxlen=self._window_size)
            self._llm_tok_per_sec: Deque[float] = deque(maxlen=self._window_size)
            self._llm_by_provider: Dict[str, int] = defaultdict(int)

            self._structured_total: int = 0
            self._structured_passed: int = 0
            self._structured_fallbacks: int = 0
            self._structured_repair_retries: int = 0

    def record_request(self, method: str, route: str, status_code: int, latency_ms: float) -> None:
        key = f"{method} {route}"
        with self._lock:
            self._requests_total += 1
            if status_code >= 400:
                self._requests_errors += 1
            entry = self._requests_by_route.get(key)
            if entry is None:
                entry = {
                    "count": 0,
                    "errors": 0,
                    "status_counts": defaultdict(int),
                    "latencies": deque(maxlen=self._window_size),
                }
                self._requests_by_route[key] = entry
            entry["count"] += 1
            if status_code >= 400:
                entry["errors"] += 1
            entry["status_counts"][str(status_code)] += 1
            entry["latencies"].append(latency_ms)

    def record_retrieval(
        self,
        stages_ms: Dict[str, float],
        returned_count: int,
        cross_encoder_used: bool,
        cross_encoder_fallback: bool,
    ) -> None:
        with self._lock:
            self._retrieval_total += 1
            if cross_encoder_used:
                self._retrieval_ce_used += 1
            if cross_encoder_fallback:
                self._retrieval_ce_fallbacks += 1
            if returned_count == 0:
                self._retrieval_zero_hits += 1
            for stage, val in stages_ms.items():
                self._retrieval_stages[stage].append(val)

    def record_llm_call(
        self,
        provider: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_ms: float,
        eval_tok_per_sec: float = 0.0,
        ttft_ms: Optional[float] = None,
        retries_used: int = 0,
        error: Optional[str] = None,
    ) -> None:
        with self._lock:
            self._llm_calls_total += 1
            self._llm_by_provider[provider] += 1
            self._llm_prompt_tokens += max(0, prompt_tokens)
            self._llm_completion_tokens += max(0, completion_tokens)
            self._llm_transport_retries += max(0, retries_used)
            self._llm_latencies.append(total_ms)
            if ttft_ms is not None:
                self._llm_ttft.append(ttft_ms)
            if eval_tok_per_sec > 0:
                self._llm_tok_per_sec.append(eval_tok_per_sec)
            if error:
                self._llm_calls_errors += 1

    def record_structured_outcome(
        self,
        validated: bool,
        used_fallback: bool,
        repair_retries: int,
    ) -> None:
        with self._lock:
            self._structured_total += 1
            if validated:
                self._structured_passed += 1
            if used_fallback:
                self._structured_fallbacks += 1
            self._structured_repair_retries += max(0, repair_retries)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            uptime = round(time.time() - self._started_at, 2)
            routes = {
                route: {
                    "count": data["count"],
                    "errors": data["errors"],
                    "status_counts": dict(data["status_counts"]),
                    "latency_ms": _stats(data["latencies"]),
                }
                for route, data in self._requests_by_route.items()
            }
            stages = {stage: _stats(buf) for stage, buf in self._retrieval_stages.items()}
            pass_rate = (
                round(self._structured_passed / self._structured_total, 4)
                if self._structured_total > 0
                else 1.0
            )
            return {
                "uptime_seconds": uptime,
                "http": {
                    "total_requests": self._requests_total,
                    "error_requests": self._requests_errors,
                    "routes": routes,
                },
                "retrieval": {
                    "total_searches": self._retrieval_total,
                    "cross_encoder_used": self._retrieval_ce_used,
                    "cross_encoder_fallbacks": self._retrieval_ce_fallbacks,
                    "zero_hit_searches": self._retrieval_zero_hits,
                    "stages_ms": stages,
                },
                "llm": {
                    "total_calls": self._llm_calls_total,
                    "error_calls": self._llm_calls_errors,
                    "by_provider": dict(self._llm_by_provider),
                    "prompt_tokens_total": self._llm_prompt_tokens,
                    "completion_tokens_total": self._llm_completion_tokens,
                    "transport_retries_total": self._llm_transport_retries,
                    "latency_ms": _stats(self._llm_latencies),
                    "ttft_ms": _stats(self._llm_ttft),
                    "eval_tok_per_sec": _stats(self._llm_tok_per_sec),
                },
                "structured_output": {
                    "total_attempts_groups": self._structured_total,
                    "schema_validated": self._structured_passed,
                    "schema_pass_rate": pass_rate,
                    "fallbacks_used": self._structured_fallbacks,
                    "repair_retries_total": self._structured_repair_retries,
                },
            }

    def render_prometheus(self) -> str:
        snap = self.snapshot()
        http = snap["http"]
        ret = snap["retrieval"]
        llm = snap["llm"]
        so = snap["structured_output"]
        lines = [
            "# HELP whythen_uptime_seconds Process uptime in seconds.",
            "# TYPE whythen_uptime_seconds gauge",
            f"whythen_uptime_seconds {snap['uptime_seconds']}",
            "# HELP whythen_http_requests_total Total HTTP requests handled.",
            "# TYPE whythen_http_requests_total counter",
            f"whythen_http_requests_total {http['total_requests']}",
            "# HELP whythen_http_errors_total Total HTTP 4xx/5xx responses.",
            "# TYPE whythen_http_errors_total counter",
            f"whythen_http_errors_total {http['error_requests']}",
            "# HELP whythen_retrieval_searches_total Total hybrid searches executed.",
            "# TYPE whythen_retrieval_searches_total counter",
            f"whythen_retrieval_searches_total {ret['total_searches']}",
            "# HELP whythen_retrieval_cross_encoder_fallbacks_total Cross-encoder fallback events.",
            "# TYPE whythen_retrieval_cross_encoder_fallbacks_total counter",
            f"whythen_retrieval_cross_encoder_fallbacks_total {ret['cross_encoder_fallbacks']}",
            "# HELP whythen_llm_calls_total Total LLM calls.",
            "# TYPE whythen_llm_calls_total counter",
            f"whythen_llm_calls_total {llm['total_calls']}",
            "# HELP whythen_llm_errors_total Total LLM calls that returned an error.",
            "# TYPE whythen_llm_errors_total counter",
            f"whythen_llm_errors_total {llm['error_calls']}",
            "# HELP whythen_llm_prompt_tokens_total Cumulative prompt tokens processed.",
            "# TYPE whythen_llm_prompt_tokens_total counter",
            f"whythen_llm_prompt_tokens_total {llm['prompt_tokens_total']}",
            "# HELP whythen_llm_completion_tokens_total Cumulative completion tokens generated.",
            "# TYPE whythen_llm_completion_tokens_total counter",
            f"whythen_llm_completion_tokens_total {llm['completion_tokens_total']}",
            "# HELP whythen_llm_transport_retries_total Total transient HTTP/timeout retries.",
            "# TYPE whythen_llm_transport_retries_total counter",
            f"whythen_llm_transport_retries_total {llm['transport_retries_total']}",
            "# HELP whythen_llm_eval_tok_per_sec_p50 Median LLM generation throughput.",
            "# TYPE whythen_llm_eval_tok_per_sec_p50 gauge",
            f"whythen_llm_eval_tok_per_sec_p50 {llm['eval_tok_per_sec']['p50']}",
            "# HELP whythen_structured_schema_pass_rate Fraction of structured calls passing strict Pydantic validation.",
            "# TYPE whythen_structured_schema_pass_rate gauge",
            f"whythen_structured_schema_pass_rate {so['schema_pass_rate']}",
            "# HELP whythen_structured_repair_retries_total Total JSON validation-feedback repair retries.",
            "# TYPE whythen_structured_repair_retries_total counter",
            f"whythen_structured_repair_retries_total {so['repair_retries_total']}",
            "# HELP whythen_structured_fallbacks_total Total structured synthesis fallbacks.",
            "# TYPE whythen_structured_fallbacks_total counter",
            f"whythen_structured_fallbacks_total {so['fallbacks_used']}",
        ]
        for stage, st in ret["stages_ms"].items():
            safe = stage.replace("-", "_")
            lines.append(f'whythen_retrieval_stage_p50_ms{{stage="{safe}"}} {st["p50"]}')
            lines.append(f'whythen_retrieval_stage_p95_ms{{stage="{safe}"}} {st["p95"]}')
        return "\n".join(lines) + "\n"


metrics_registry = MetricsRegistry()
