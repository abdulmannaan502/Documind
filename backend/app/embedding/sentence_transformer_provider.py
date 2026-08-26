"""Local Hugging Face / Sentence-Transformers embedding provider.

Loads the model eagerly in __init__ so a bad EMBEDDING_MODEL fails loudly
and immediately (via EmbeddingModelLoadError) rather than surfacing as a
confusing error the first time someone tries to embed something.
"""
import logging

from app.embedding.exceptions import EmbeddingModelLoadError

logger = logging.getLogger(__name__)


class SentenceTransformerEmbeddingProvider:
    def __init__(
        self,
        model_name: str,
        *,
        device: str = "cpu",
        normalize: bool = True,
        batch_size: int = 32,
    ) -> None:
        self._model_name = model_name
        self._device = device
        self._normalize = normalize
        self._batch_size = batch_size

        try:
            # Imported here, not at module scope, so nothing that merely
            # imports this module (e.g. test collection) pulls in torch.
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(model_name, device=device)
        except Exception as exc:
            # No silent fallback to a different model — a misconfigured
            # EMBEDDING_MODEL must be an obvious, immediate failure.
            raise EmbeddingModelLoadError(
                f"Failed to load embedding model {model_name!r} on device {device!r}: {exc}"
            ) from exc

        self._dimension = self._model.get_embedding_dimension()
        logger.info(
            "Loaded embedding model %s (dim=%d, device=%s, normalize=%s)",
            model_name,
            self._dimension,
            device,
            normalize,
        )

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed_text(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        embeddings = self._model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=self._normalize,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return embeddings.tolist()
