import json
from unittest.mock import Mock

import pytest

from app.config import Settings
from app.models.bge_embeddings import BGEEmbeddingError
from scripts import check_embedding_compatibility as check


@pytest.fixture
def gateway_factory(monkeypatch):
    settings = Settings(_env_file=None, cohere_api_key=None)
    gateway = Mock()
    gateway.embed_documents.return_value = [[1.0] + [0.0] * 383]
    gateway.embed_query.return_value = [1.0] + [0.0] * 383

    factory = Mock(return_value=gateway)
    factory.model = "BAAI/bge-small-en-v1.5"
    factory.dimensions = 384

    monkeypatch.setattr(check, "get_settings", lambda: settings)
    monkeypatch.setattr(check, "find_spec", lambda name: object())
    monkeypatch.setattr(check, "BGEEmbeddingGateway", factory, raising=False)
    return factory


def test_default_check_does_not_load_model_or_require_api_key(
    gateway_factory, capsys
):
    assert check.main([]) == 0
    gateway_factory.assert_not_called()

    report = json.loads(capsys.readouterr().out)
    assert report["model"] == "BAAI/bge-small-en-v1.5"
    assert report["dimensions"] == 384
    assert report["revision"] == Settings(_env_file=None).bge_model_revision
    assert report["live_checks"] == "not_run"
    assert report["compatible"] is None
    assert "api_key_present" not in report


def test_live_check_uses_pinned_revision_and_embeds_documents_and_query(
    gateway_factory, capsys
):
    assert check.main(["--live"]) == 0

    gateway_factory.assert_called_once_with(
        revision=Settings(_env_file=None).bge_model_revision
    )
    gateway = gateway_factory.return_value
    gateway.embed_documents.assert_called_once()
    gateway.embed_query.assert_called_once()

    report = json.loads(capsys.readouterr().out)
    assert report["compatible"] is True
    assert report["live_checks"] == "passed"
    assert report["document_dimensions"] == 384
    assert report["query_dimensions"] == 384


def test_model_loading_failure_is_reported(gateway_factory, capsys):
    gateway_factory.side_effect = BGEEmbeddingError(
        "The pinned BGE model could not be loaded"
    )

    assert check.main(["--live"]) == 1

    report = json.loads(capsys.readouterr().out)
    assert report["compatible"] is False
    assert report["live_checks"] == "failed"


def test_inference_failure_is_reported(gateway_factory, capsys):
    gateway_factory.return_value.embed_documents.side_effect = (
        BGEEmbeddingError("BGE embedding inference failed")
    )

    assert check.main(["--live"]) == 1

    report = json.loads(capsys.readouterr().out)
    assert report["compatible"] is False
    gateway_factory.return_value.embed_query.assert_not_called()


@pytest.mark.parametrize("arguments", [[], ["--live"]])
def test_missing_dependency_prevents_model_loading(
    gateway_factory, monkeypatch, capsys, arguments
):
    monkeypatch.setattr(check, "find_spec", lambda name: None)

    assert check.main(arguments) == 1
    gateway_factory.assert_not_called()

    report = json.loads(capsys.readouterr().out)
    assert report["live_checks"] == "not_run"
    assert report["compatible"] is None
