"""Check BGE readiness; --live loads the model and embeds synthetic text."""

import argparse
import json
from collections.abc import Sequence
from importlib.util import find_spec

from app.config import get_settings
from app.models.bge_embeddings import BGEEmbeddingError, BGEEmbeddingGateway


def main(argv: Sequence[str] | None = None) -> int:
    """Report local prerequisites or explicitly verify real BGE inference."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Load the pinned BGE model, downloading uncached artifacts",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    dependencies = {
        name: find_spec(name) is not None
        for name in ("sentence_transformers", "transformers", "torch", "tokenizers")
    }
    ready = all(dependencies.values())
    report: dict[str, object] = {
        "model": BGEEmbeddingGateway.model,
        "dimensions": BGEEmbeddingGateway.dimensions,
        "revision": settings.bge_model_revision,
        "device": "cpu",
        "dependencies": dependencies,
        "live_checks": "not_run",
        "compatible": None,
    }

    if not ready:
        report["error"] = "Install project dependencies from pyproject.toml first"
        print(json.dumps(report, indent=2))
        return 1

    if not args.live:
        print(json.dumps(report, indent=2))
        return 0

    try:
        gateway = BGEEmbeddingGateway(revision=settings.bge_model_revision)
        sample = (
            "Source: Jira\nTitle: Synthetic connection check\n"
            "Section: Description\n\nTest input."
        )
        document = gateway.embed_documents([sample])[0]
        query = gateway.embed_query("Synthetic connection check")
        if (
            len(document) != BGEEmbeddingGateway.dimensions
            or len(query) != BGEEmbeddingGateway.dimensions
        ):
            raise BGEEmbeddingError("BGE returned unexpected vector dimensions")
        report.update({
            "live_checks": "passed",
            "compatible": True,
            "document_dimensions": len(document),
            "query_dimensions": len(query),
        })
    except (BGEEmbeddingError, ValueError) as exc:
        report.update({
            "live_checks": "failed",
            "compatible": False,
            "error": str(exc),
        })

    print(json.dumps(report, indent=2))
    return 0 if report["compatible"] is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
