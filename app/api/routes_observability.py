from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from app.observability import metrics_registry

router = APIRouter(prefix="/metrics", tags=["Observability"])


@router.get("")
def get_metrics():
    """Return in-memory operational, retrieval, LLM, and schema-determinism telemetry."""
    return metrics_registry.snapshot()


@router.get("/prometheus", response_class=PlainTextResponse)
def get_metrics_prometheus():
    """Expose telemetry in Prometheus text exposition format (0.0.4)."""
    return PlainTextResponse(
        content=metrics_registry.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
