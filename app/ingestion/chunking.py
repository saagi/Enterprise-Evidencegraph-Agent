"""Source-aware chunking of canonical Jira/GitHub artifacts and evidence."""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from transformers import PreTrainedTokenizerBase

from app.domain.models import CanonicalArtifact, Evidence, Source


@dataclass(frozen=True, slots=True)
class Chunk:
    """A passage and its embedding input, with source-relative character offsets."""

    artifact_id: str
    evidence_id: str | None
    source_path: str
    section_name: str
    start_offset: int
    end_offset: int
    text: str
    embedding_input: str
    token_count: int


class ArtifactChunker:
    """Produce bounded embedding inputs while preserving source boundaries.

    Supply the tokenizer from the same pinned model revision used for embeddings.
    This class performs no downloads, embedding inference, or persistence.
    """

    def __init__(
        self,
        tokenizer: PreTrainedTokenizerBase,
        *,
        max_tokens: int = 512,
        overlap_tokens: int = 64,
    ) -> None:
        if not tokenizer.is_fast:
            raise ValueError("Chunking requires a tokenizer with character offsets")
        if not 1 <= max_tokens <= 512:
            raise ValueError("max_tokens must be between 1 and 512")
        if not 0 <= overlap_tokens < max_tokens:
            raise ValueError("overlap_tokens must be nonnegative and below max_tokens")
        self._tokenizer = tokenizer
        self._max_tokens = max_tokens
        self._overlap_tokens = overlap_tokens

    def chunk(
        self,
        artifact: CanonicalArtifact,
        evidence: Sequence[Evidence] = (),
    ) -> list[Chunk]:
        """Chunk an artifact and explicitly owned evidence without changing text."""
        if artifact.source not in (Source.JIRA, Source.GITHUB):
            raise ValueError("Chunking supports Jira and GitHub only")

        chunks = []
        for value, name, path, evidence_id in self._sections(artifact, evidence):
            if value is None:
                continue
            if not isinstance(value, str):
                raise ValueError("Section content must be plain text")
            if not value.strip():
                continue

            prefix = (
                f"Source: {artifact.source.value}\n"
                f"Title: {artifact.title or ''}\n"
                f"Section: {name}\n\n"
            )
            for start, end in self._split(value, prefix):
                passage = value[start:end]
                embedding_input = prefix + passage
                chunks.append(Chunk(
                    artifact_id=artifact.id,
                    evidence_id=evidence_id,
                    source_path=path,
                    section_name=name,
                    start_offset=start,
                    end_offset=end,
                    text=passage,
                    embedding_input=embedding_input,
                    token_count=self._count(embedding_input),
                ))
        return chunks

    def _sections(
        self,
        artifact: CanonicalArtifact,
        evidence: Sequence[Evidence],
    ) -> Iterator[tuple[object, str, str, str | None]]:
        if artifact.source == Source.JIRA:
            yield (
                artifact.content.get("description"),
                "Description",
                "/content/description",
                None,
            )
            comments = artifact.content.get("comments", [])
            if not isinstance(comments, list):
                raise ValueError("Jira comments must be a list")
            for index, comment in enumerate(comments):
                if not isinstance(comment, dict):
                    raise ValueError("Each Jira comment must be an object")
                yield (
                    comment.get("body"),
                    "Comment",
                    f"/content/comments/{index}/body",
                    None,
                )
        else:
            yield artifact.content.get("body"), "Body", "/content/body", None

        for item in evidence:
            if item.source != artifact.source:
                raise ValueError("Evidence source must match its owning artifact")
            if item.location is None or item.location.artifact_id != artifact.id:
                raise ValueError("Evidence must explicitly identify its owning artifact")
            yield item.content, item.evidence_type.value, "/content", item.id

    def _count(self, text: str) -> int:
        encoded = self._tokenizer(
            text, add_special_tokens=True, truncation=False
        )
        return len(encoded["input_ids"])

    def _offsets(self, text: str) -> list[tuple[int, int]]:
        encoded = self._tokenizer(
            text,
            add_special_tokens=False,
            truncation=False,
            return_offsets_mapping=True,
        )
        return [(int(start), int(end)) for start, end in encoded["offset_mapping"]]

    def _split(self, text: str, prefix: str) -> Iterator[tuple[int, int]]:
        start = 0
        previous_end = 0
        budget = self._max_tokens - self._count(prefix)

        while start < len(text):
            if self._count(prefix + text[start:]) <= self._max_tokens:
                yield start, len(text)
                return
            if budget < 1:
                raise ValueError("Context prefix leaves no room for passage text")

            offsets = self._offsets(text[start:])
            if not offsets:
                raise ValueError("Unable to split oversized passage")
            limit = start + offsets[min(budget, len(offsets)) - 1][1]
            end = limit

            # Prefer paragraph boundaries, then sentence boundaries. Requiring
            # new content prevents overlap from repeatedly emitting the same span.
            for pattern in (r"\n[ \t]*\n", r"[.!?]\s+"):
                boundaries = [
                    start + match.end()
                    for match in re.finditer(pattern, text[start:limit])
                    if start + match.end() > previous_end
                ]
                if boundaries:
                    end = boundaries[-1]
                    break

            # Count the exact prefixed substring rather than assuming token
            # counts are additive across prefix and passage boundaries.
            while end > start and self._count(prefix + text[start:end]) > self._max_tokens:
                end -= 1
            if end <= start or end <= previous_end:
                raise ValueError("Unable to fit additional passage text within token budget")

            yield start, end
            previous_end = end

            passage_offsets = self._offsets(text[start:end])
            overlap = min(self._overlap_tokens, max(0, len(passage_offsets) - 1))
            next_start = start + passage_offsets[-overlap][0] if overlap else end
            start = next_start if next_start > start else end
