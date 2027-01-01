import logging
import math
from typing import List, Optional
from app.config import settings

logger = logging.getLogger(__name__)

_model_instance = None
_loaded_model_name: Optional[str] = None
_failed_model_name: Optional[str] = None


def _sigmoid(score: float) -> float:
    """Numerically stable sigmoid mapping raw cross-encoder logits to [0, 1]."""
    clamped = max(-50.0, min(50.0, float(score)))
    return 1.0 / (1.0 + math.exp(-clamped))


def reset_cross_encoder_cache() -> None:
    """Clear cached model state (useful for tests or after config changes)."""
    global _model_instance, _loaded_model_name, _failed_model_name
    _model_instance = None
    _loaded_model_name = None
    _failed_model_name = None


def get_cross_encoder(model_name: Optional[str] = None):
    """Lazily load and cache the SentenceTransformers CrossEncoder model."""
    global _model_instance, _loaded_model_name, _failed_model_name
    target_model = model_name or settings.RERANKER_MODEL

    if _model_instance is not None and _loaded_model_name == target_model:
        return _model_instance

    if _failed_model_name == target_model:
        return None

    try:
        from sentence_transformers import CrossEncoder

        logger.info("Loading cross-encoder reranker model: %s", target_model)
        _model_instance = CrossEncoder(target_model)
        _loaded_model_name = target_model
        _failed_model_name = None
        return _model_instance
    except Exception as exc:
        logger.warning(
            "Cross-encoder model '%s' could not be loaded (%s). "
            "Falling back to bi-encoder + BM25 + temporal reranking.",
            target_model,
            exc,
        )
        _model_instance = None
        _loaded_model_name = None
        _failed_model_name = target_model
        return None


def _normalize_prediction(raw_score: float, model) -> float:
    """Normalize a cross-encoder score into [0, 1] without double-applying sigmoid."""
    score = float(raw_score)
    act_obj = getattr(model, "activation_fn", None)
    act_name = type(act_obj).__name__.lower() if act_obj is not None else ""
    if not act_name:
        act_name = getattr(act_obj, "__name__", "").lower()

    if "sigmoid" in act_name:
        return max(0.0, min(1.0, score))
    return _sigmoid(score)


def score_pairs(
    query: str,
    texts: List[str],
    model_name: Optional[str] = None,
) -> Optional[List[float]]:
    """
    Score (query, document_text) pairs with a local cross-encoder.
    Returns normalized scores in [0, 1], or None if disabled/unavailable.
    """
    if not settings.RERANKER_ENABLED or not texts or not query.strip():
        return None

    model = get_cross_encoder(model_name=model_name)
    if model is None:
        return None

    pairs = [(query, text) for text in texts]
    try:
        raw_scores = model.predict(pairs, show_progress_bar=False)
        return [_normalize_prediction(s, model) for s in raw_scores]
    except Exception as exc:
        logger.warning(
            "Cross-encoder prediction failed (%s). "
            "Falling back to bi-encoder + BM25 + temporal reranking.",
            exc,
        )
        return None
