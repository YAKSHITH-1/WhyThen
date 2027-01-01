from fastapi.testclient import TestClient

from app.api.main import app
from app.observability import MetricsRegistry, metrics_registry


def test_metrics_registry_aggregates_and_exports_prometheus():
    reg = MetricsRegistry()
    reg.record_request("GET", "/api/health", 200, 10.0)
    reg.record_request("POST", "/api/ask", 500, 250.0)
    reg.record_retrieval(
        stages_ms={"embed_ms": 15.0, "cross_encoder_ms": 1200.0, "total_ms": 1250.0},
        returned_count=3,
        cross_encoder_used=True,
        cross_encoder_fallback=False,
    )
    reg.record_llm_call(
        provider="ollama",
        prompt_tokens=120,
        completion_tokens=40,
        total_ms=5000.0,
        eval_tok_per_sec=8.0,
        ttft_ms=1500.0,
        retries_used=1,
        error=None,
    )
    reg.record_structured_outcome(validated=True, used_fallback=False, repair_retries=1)
    reg.record_structured_outcome(validated=False, used_fallback=True, repair_retries=2)

    snap = reg.snapshot()
    assert snap["http"]["total_requests"] == 2
    assert snap["http"]["error_requests"] == 1
    assert snap["retrieval"]["total_searches"] == 1
    assert snap["retrieval"]["cross_encoder_used"] == 1
    assert snap["retrieval"]["stages_ms"]["embed_ms"]["p50"] == 15.0
    assert snap["llm"]["prompt_tokens_total"] == 120
    assert snap["llm"]["completion_tokens_total"] == 40
    assert snap["llm"]["transport_retries_total"] == 1
    assert snap["llm"]["eval_tok_per_sec"]["p50"] == 8.0
    assert snap["structured_output"]["schema_pass_rate"] == 0.5
    assert snap["structured_output"]["repair_retries_total"] == 3
    assert snap["structured_output"]["fallbacks_used"] == 1

    prom = reg.render_prometheus()
    assert "# TYPE whythen_http_requests_total counter" in prom
    assert "whythen_http_requests_total 2" in prom
    assert "whythen_structured_schema_pass_rate 0.5" in prom
    assert 'whythen_retrieval_stage_p50_ms{stage="cross_encoder_ms"} 1200.0' in prom


def test_observability_endpoints_and_request_id_header():
    metrics_registry.reset()
    client = TestClient(app)

    r_health = client.get("/api/health", headers={"X-Request-ID": "trace-abc-123"})
    assert r_health.status_code == 200
    assert r_health.headers.get("X-Request-ID") == "trace-abc-123"

    r_metrics = client.get("/api/metrics")
    assert r_metrics.status_code == 200
    data = r_metrics.json()
    assert "http" in data and "retrieval" in data and "llm" in data and "structured_output" in data
    assert data["http"]["total_requests"] >= 1
    assert "GET /api/health" in data["http"]["routes"]

    r_prom = client.get("/api/metrics/prometheus")
    assert r_prom.status_code == 200
    assert "text/plain" in r_prom.headers["content-type"]
    assert "whythen_http_requests_total" in r_prom.text
