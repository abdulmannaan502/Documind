"""Local cross-encoder reranker via sentence-transformers.

Model: BAAI/bge-reranker-base
--------------------------------
Verified compatible with this project's existing sentence-transformers/
torch stack (same library already used for embeddings in Phase 3) before
being adopted — no new ML framework needed. Loaded through
sentence_transformers.CrossEncoder, the class built specifically for
(query, candidate) pair scoring (as opposed to SentenceTransformer, the
bi-encoder class used for embeddings).

Measured on this project's dev machine (CPU, base-sized model — see the
Phase 5 report for full numbers): ~1.1GB on disk, ~6-7s warm load (model
already cached), ~180ms to score a 16-candidate batch. A CPU-base-sized
model was chosen deliberately over a larger reranker for exactly this
reason — it stays practical without a GPU.

Score semantics
----------------
CrossEncoder.predict() applies this model's configured activation
(Sigmoid — confirmed via model.activation_fn) by default, producing
scores bounded in [0, 1]. That is *not* the same as a calibrated
probability of relevance — it's the model's own trained output range,
and is used as-is (rerank_score) without any further normalization by
this codebase. Do not treat rerank_score as P(relevant).
"""
import logging
from dataclasses import replace

from app.reranking.exceptions import RerankerModelLoadError
from app.retrieval.result import RetrievalResult

logger = logging.getLogger(__name__)


class CrossEncoderReranker:
    def __init__(self, model_name: str, *, device: str = "cpu", batch_size: int = 16) -> None:
        self._model_name = model_name
        self._device = device
        self._batch_size = batch_size

        try:
            # Imported here, not at module scope, so nothing that merely
            # imports this module (e.g. test collection) pulls in torch.
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(model_name, device=device)
        except Exception as exc:
            # No silent fallback to RRF and no silent model substitution —
            # a misconfigured RERANKER_MODEL must be an obvious, immediate
            # failure, exactly like EmbeddingModelLoadError in Phase 3.
            raise RerankerModelLoadError(
                f"Failed to load reranker model {model_name!r} on device {device!r}: {exc}"
            ) from exc

        logger.info("Loaded reranker model %s (device=%s, batch_size=%d)", model_name, device, batch_size)

    @property
    def model_name(self) -> str:
        return self._model_name

    def rerank(self, query: str, candidates: list[RetrievalResult]) -> list[RetrievalResult]:
        if not candidates:
            return []

        import torch  # lazy: keep torch out of anything that merely imports this module

        pairs = [(query, candidate.text) for candidate in candidates]
        with torch.no_grad():
            scores = self._model.predict(pairs, batch_size=self._batch_size, show_progress_bar=False)

        rescored = [
            replace(candidate, score=float(score), rerank_score=float(score), retrieval_method="hybrid_reranked")
            for candidate, score in zip(candidates, scores)
        ]
        # Deterministic ordering: rerank score descending, chunk_id tiebreak.
        rescored.sort(key=lambda r: (-r.score, r.chunk_id))
        return rescored
