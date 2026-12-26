"""Local BGE-small document and query embeddings."""

import math
import re
from collections.abc import Sequence
from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from transformers import PreTrainedTokenizerBase


class BGEEmbeddingError(RuntimeError):
    """A model failure reported without source text or underlying error details."""


class BGEEmbeddingGateway:
    """Sentence Transformers CPU adapter with explicit revision and input limits.

    Importing this module loads no model. Construction loads the specified model
    revision and may download uncached artifacts. There are no retries or model
    fallbacks. Callers must supply a verified immutable Hugging Face commit SHA.
    """

    model = "BAAI/bge-small-en-v1.5"
    dimensions = 384
    max_tokens = 512
    query_instruction = "Represent this sentence for searching relevant passages: "

    def __init__(self, *, revision: str) -> None:
        if not isinstance(revision, str) or re.fullmatch(r"[0-9a-fA-F]{40}", revision) is None:
            raise ValueError("BGE requires an explicit 40-character model commit SHA")
        self.revision = revision
        try:
            sentence_transformers = import_module("sentence_transformers")
        except ImportError:
            raise BGEEmbeddingError(
                "Install the project's sentence-transformers dependency for BGE embeddings"
            ) from None
        try:
            self._model: Any = sentence_transformers.SentenceTransformer(
                self.model, revision=revision, device="cpu", trust_remote_code=False
            )
            dimension = self._model.get_embedding_dimension()
            sequence_length = self._model.max_seq_length
        except Exception:
            raise BGEEmbeddingError("The pinned BGE model could not be loaded") from None
        if dimension != self.dimensions or sequence_length != self.max_tokens:
            raise BGEEmbeddingError("The loaded BGE model has incompatible dimensions or limits")
        self.tokenizer: PreTrainedTokenizerBase = self._model.tokenizer

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed already-prefixed passages without adding a query instruction."""
        if isinstance(texts, str):
            raise ValueError("Documents must be a sequence of texts, not a single string")
        return self._embed(list(texts))

    def embed_query(self, text: str) -> list[float]:
        """Embed a query with its retrieval instruction included exactly once."""
        self._validate_text(text)
        prepared = (
            text if text.startswith(self.query_instruction) else self.query_instruction + text
        )
        return self._embed([prepared])[0]

    @staticmethod
    def _validate_text(text: str) -> None:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Embedding inputs must not be empty or whitespace-only")

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        # Validate the complete batch before generating any embeddings.
        for text in texts:
            self._validate_text(text)
            try:
                encoded = self._model.tokenizer(text, add_special_tokens=True, truncation=False)
                token_count = len(encoded["input_ids"])
            except Exception:
                raise BGEEmbeddingError("BGE input tokenization failed") from None
            if token_count > self.max_tokens:
                raise ValueError(
                    "BGE input exceeds 512 tokens including prefixes and special tokens"
                )
        try:
            # An explicit empty prompt prevents a saved default prompt from being
            # added after token validation or duplicating our query instruction.
            output = self._model.encode(
                texts,
                prompt="",
                device="cpu",
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
            vectors = output.tolist()
        except Exception:
            raise BGEEmbeddingError("BGE embedding inference failed") from None
        return self._validate_vectors(vectors, expected_count=len(texts))

    def _validate_vectors(self, vectors: object, *, expected_count: int) -> list[list[float]]:
        if not isinstance(vectors, list) or len(vectors) != expected_count:
            raise BGEEmbeddingError("BGE returned an unexpected embedding count")
        validated = []
        for vector in vectors:
            if not isinstance(vector, list) or len(vector) != self.dimensions:
                raise BGEEmbeddingError("BGE returned an unexpected vector dimension")
            try:
                if any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    for value in vector
                ):
                    raise ValueError
                result = [float(value) for value in vector]
                norm = math.sqrt(sum(value * value for value in result))
                if not math.isclose(norm, 1.0, rel_tol=1e-4, abs_tol=1e-4):
                    raise ValueError
            except (ValueError, OverflowError):
                raise BGEEmbeddingError(
                    "BGE returned invalid or unnormalized vector values"
                ) from None
            validated.append(result)
        return validated
