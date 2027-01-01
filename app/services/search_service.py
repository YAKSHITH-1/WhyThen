import logging
import time
from typing import List, Dict, Optional
from app.config import settings
from app.observability import log_event, metrics_registry
from app.schemas.chunk import SourceCitation, ChunkRecord
from app.schemas.query import SearchQuery, AskRequest, AskResponse
from app.storage.repositories import ChunkRepository
from app.retrieval.vector_store import vector_store
from app.retrieval.embeddings import embed_query
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.cross_encoder import score_pairs
from app.retrieval.reranker import TemporalReranker
from app.generation.answerer import answer_generator

logger = logging.getLogger(__name__)


class SearchService:
    def __init__(self):
        self.chunk_repo = ChunkRepository()
        self.reranker = TemporalReranker(cross_encoder_weight=settings.RERANKER_WEIGHT)

    def search(self, query: SearchQuery) -> List[SourceCitation]:
        t_total0 = time.perf_counter()
        candidate_pool = (
            max(query.limit * 2, settings.RERANKER_TOP_K)
            if settings.RERANKER_ENABLED
            else query.limit * 2
        )

        # 1. Dense retrieval
        t0 = time.perf_counter()
        query_emb = embed_query(query.text)
        embed_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        dense_results = vector_store.search(
            query_embedding=query_emb,
            limit=candidate_pool,
        )
        dense_ms = (time.perf_counter() - t0) * 1000.0
        dense_scores_map = dict(dense_results)

        # 2. Sparse lexical retrieval (SQLite FTS5 BM25)
        t0 = time.perf_counter()
        sparse_chunks = self.chunk_repo.search_fts(
            query=query.text,
            limit=candidate_pool,
            date_from=query.date_from,
            date_to=query.date_to,
        )
        fts_ms = (time.perf_counter() - t0) * 1000.0
        sparse_results = [(c.id, score) for c, score in sparse_chunks]
        sparse_scores_map = dict(sparse_results)

        # 3. Reciprocal Rank Fusion (RRF)
        t0 = time.perf_counter()
        fused_candidates = reciprocal_rank_fusion(dense_results, sparse_results)
        candidate_ids = [cid for cid, _ in fused_candidates[:candidate_pool]]
        rrf_ms = (time.perf_counter() - t0) * 1000.0

        # 4. Fetch full chunk objects & apply hard temporal filter if explicit date bounds requested
        t0 = time.perf_counter()
        chunks_map: Dict[str, ChunkRecord] = {}
        for cid in candidate_ids:
            chunk = self.chunk_repo.get_by_id(cid)
            if chunk:
                # Filter out chunks whose event date violates explicit date bounds
                if query.date_from and chunk.event_date and chunk.event_date < query.date_from:
                    continue
                if query.date_to and chunk.event_date and chunk.event_date > query.date_to:
                    continue
                chunks_map[cid] = chunk
        fetch_ms = (time.perf_counter() - t0) * 1000.0

        # 5. Cross-encoder pair scoring (gracefully skipped if disabled or unavailable)
        cross_encoder_scores: Optional[Dict[str, float]] = None
        ce_used = False
        ce_fallback = False
        ce_ms = 0.0
        if settings.RERANKER_ENABLED and chunks_map:
            chunk_items = list(chunks_map.items())
            t0 = time.perf_counter()
            ce_raw = score_pairs(query.text, [chunk.text for _, chunk in chunk_items])
            ce_ms = (time.perf_counter() - t0) * 1000.0
            if ce_raw is not None and len(ce_raw) == len(chunk_items):
                cross_encoder_scores = {
                    cid: score for (cid, _), score in zip(chunk_items, ce_raw)
                }
                ce_used = True
            else:
                ce_fallback = True

        # 6. Temporal + cross-encoder reranking
        t0 = time.perf_counter()
        ranked_citations = self.reranker.rerank(
            chunks=chunks_map,
            dense_scores=dense_scores_map,
            sparse_scores=sparse_scores_map,
            date_from=query.date_from,
            date_to=query.date_to,
            limit=query.limit,
            cross_encoder_scores=cross_encoder_scores,
            cross_encoder_weight=settings.RERANKER_WEIGHT,
        )
        rerank_ms = (time.perf_counter() - t0) * 1000.0
        total_ms = (time.perf_counter() - t_total0) * 1000.0

        stages_ms = {
            "embed_ms": round(embed_ms, 2),
            "dense_ms": round(dense_ms, 2),
            "fts_ms": round(fts_ms, 2),
            "rrf_ms": round(rrf_ms, 2),
            "fetch_ms": round(fetch_ms, 2),
            "cross_encoder_ms": round(ce_ms, 2),
            "rerank_ms": round(rerank_ms, 2),
            "total_ms": round(total_ms, 2),
        }
        metrics_registry.record_retrieval(
            stages_ms=stages_ms,
            returned_count=len(ranked_citations),
            cross_encoder_used=ce_used,
            cross_encoder_fallback=ce_fallback,
        )
        log_event(
            logger,
            "hybrid_search",
            candidates=len(chunks_map),
            returned=len(ranked_citations),
            cross_encoder_used=ce_used,
            cross_encoder_fallback=ce_fallback,
            **stages_ms,
        )

        return ranked_citations

    def ask(self, request: AskRequest) -> AskResponse:
        search_query = SearchQuery(
            text=request.question,
            date_from=request.date_from,
            date_to=request.date_to,
            project=request.project,
            limit=5,
        )
        citations = self.search(search_query)
        return answer_generator.generate_answer(request.question, citations)


search_service = SearchService()

