from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.config import settings
from app.retrieval import cross_encoder
from app.retrieval.reranker import TemporalReranker
from app.schemas.chunk import ChunkRecord
from app.schemas.query import SearchQuery
from app.services.search_service import SearchService


def _make_chunk(chunk_id: str, text: str, event_date: str = "2026-03-15") -> ChunkRecord:
    return ChunkRecord(
        id=chunk_id,
        document_id="doc_1",
        chunk_index=0,
        text=text,
        heading="Decision",
        event_date=event_date,
        date_confidence="high",
        source_path="sample_notes/test.md",
        title="Test Note",
    )


def test_sigmoid_bounds_and_overflow_safety():
    assert cross_encoder._sigmoid(0.0) == 0.5
    assert 0.0 <= cross_encoder._sigmoid(-1000.0) < 1e-6
    assert 1.0 - 1e-6 < cross_encoder._sigmoid(1000.0) <= 1.0


def test_normalize_prediction_avoids_double_sigmoid():
    raw_model = SimpleNamespace(activation_fn=SimpleNamespace())
    sigmoid_model = SimpleNamespace(activation_fn=type("Sigmoid", (), {})())

    assert cross_encoder._normalize_prediction(0.0, raw_model) == 0.5
    assert cross_encoder._normalize_prediction(4.0, raw_model) > 0.98
    assert cross_encoder._normalize_prediction(0.82, sigmoid_model) == 0.82
    assert cross_encoder._normalize_prediction(1.5, sigmoid_model) == 1.0


def test_cross_encoder_reorders_hybrid_candidates():
    reranker = TemporalReranker(
        semantic_weight=0.50,
        keyword_weight=0.30,
        temporal_weight=0.20,
        cross_encoder_weight=0.60,
    )
    chunks = {
        "c_biencoder_top": _make_chunk("c_biencoder_top", "Mentions SQLite tangentially."),
        "c_exact_answer": _make_chunk("c_exact_answer", "Explains why SQLite beat Postgres."),
    }
    dense_scores = {"c_biencoder_top": 0.80, "c_exact_answer": 0.55}
    sparse_scores = {"c_biencoder_top": 5.0, "c_exact_answer": 2.0}

    without_ce = reranker.rerank(chunks, dense_scores, sparse_scores, limit=2)
    assert without_ce[0].chunk_id == "c_biencoder_top"

    with_ce = reranker.rerank(
        chunks,
        dense_scores,
        sparse_scores,
        limit=2,
        cross_encoder_scores={"c_biencoder_top": 0.08, "c_exact_answer": 0.96},
    )
    assert with_ce[0].chunk_id == "c_exact_answer"
    assert with_ce[0].score > with_ce[1].score


def test_cross_encoder_filters_noise_and_rescues_strong_match():
    reranker = TemporalReranker()
    chunks = {
        "c_noise": _make_chunk("c_noise", "Unrelated note about baking."),
        "c_rescue": _make_chunk("c_rescue", "Subtle architectural rationale answering the query."),
    }
    dense_scores = {"c_noise": 0.18, "c_rescue": 0.21}
    sparse_scores = {"c_noise": 0.0, "c_rescue": 0.0}

    ranked = reranker.rerank(
        chunks,
        dense_scores,
        sparse_scores,
        limit=5,
        cross_encoder_scores={"c_noise": 0.01, "c_rescue": 0.88},
    )
    assert [c.chunk_id for c in ranked] == ["c_rescue"]


def test_cross_encoder_respects_temporal_filter():
    reranker = TemporalReranker()
    chunks = {
        "c_old": _make_chunk("c_old", "Old decision.", event_date="2025-01-10"),
        "c_in_range": _make_chunk("c_in_range", "Current decision.", event_date="2026-03-10"),
    }
    ranked = reranker.rerank(
        chunks,
        {"c_old": 0.9, "c_in_range": 0.7},
        {"c_old": 4.0, "c_in_range": 2.0},
        date_from="2026-01-01",
        date_to="2026-12-31",
        cross_encoder_scores={"c_old": 0.99, "c_in_range": 0.90},
    )
    assert [c.chunk_id for c in ranked] == ["c_in_range"]


def test_score_pairs_graceful_fallback_when_disabled_or_unavailable(monkeypatch):
    cross_encoder.reset_cross_encoder_cache()

    monkeypatch.setattr(settings, "RERANKER_ENABLED", False)
    assert cross_encoder.score_pairs("query", ["doc"]) is None

    monkeypatch.setattr(settings, "RERANKER_ENABLED", True)
    with patch("sentence_transformers.CrossEncoder", side_effect=RuntimeError("offline")):
        assert cross_encoder.score_pairs("query", ["doc"], model_name="missing/model") is None

    cross_encoder.reset_cross_encoder_cache()


def test_search_service_invokes_cross_encoder_and_falls_back(monkeypatch):
    svc = SearchService()
    c1 = _make_chunk("c1", "First chunk.")
    c2 = _make_chunk("c2", "Second chunk.")

    monkeypatch.setattr(settings, "RERANKER_ENABLED", True)
    monkeypatch.setattr(settings, "RERANKER_TOP_K", 10)

    mock_repo = MagicMock()
    mock_repo.search_fts.return_value = [(c1, 5.0), (c2, 1.0)]
    mock_repo.get_by_id.side_effect = lambda cid: {"c1": c1, "c2": c2}.get(cid)
    svc.chunk_repo = mock_repo

    with (
        patch("app.services.search_service.embed_query", return_value=[0.1, 0.2]),
        patch("app.services.search_service.vector_store.search", return_value=[("c1", 0.85), ("c2", 0.55)]),
        patch("app.services.search_service.score_pairs", return_value=[0.05, 0.98]) as mock_score,
    ):
        results = svc.search(SearchQuery(text="find second chunk", limit=2))
        mock_score.assert_called_once()
        assert results[0].chunk_id == "c2"

    # Graceful fallback when score_pairs returns None
    with (
        patch("app.services.search_service.embed_query", return_value=[0.1, 0.2]),
        patch("app.services.search_service.vector_store.search", return_value=[("c1", 0.85), ("c2", 0.55)]),
        patch("app.services.search_service.score_pairs", return_value=None),
    ):
        fallback_results = svc.search(SearchQuery(text="find first chunk", limit=2))
        assert fallback_results[0].chunk_id == "c1"
