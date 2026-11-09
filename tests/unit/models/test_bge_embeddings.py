"""BGE adapter acceptance tests; all model loading and inference are mocked."""

import math
import sys
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

MODEL = "BAAI/bge-small-en-v1.5"
# Synthetic immutable revision for mocks, not a real downloadable model revision.
REVISION = "a" * 40
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


@pytest.fixture
def runtime(monkeypatch):
    def tokenize(text, *, add_special_tokens=True, truncation=False, **kwargs):
        assert add_special_tokens is True
        assert truncation is False
        # Deliberately synthetic: two special tokens plus whitespace-delimited words.
        return {"input_ids": [101, *([1] * len(text.split())), 102]}

    def encode(texts, **kwargs):
        vectors = []
        for index, _ in enumerate(texts):
            vector = [0.0] * 384
            vector[index % 384] = 1.0
            vectors.append(vector)
        return SimpleNamespace(tolist=lambda: vectors)

    model = Mock()
    model.tokenizer = Mock(side_effect=tokenize)
    model.encode.side_effect = encode
    model.max_seq_length = 512
    model.get_embedding_dimension.return_value = 384
    factory = Mock(return_value=model)
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=factory)
    )
    module = import_module("app.models.bge_embeddings")
    return SimpleNamespace(module=module, model=model, factory=factory)


def make_gateway(runtime, *, revision=REVISION):
    return runtime.module.BGEEmbeddingGateway(revision=revision)


def test_loads_selected_model_on_cpu_at_explicit_revision(runtime):
    make_gateway(runtime)

    runtime.factory.assert_called_once()
    args, kwargs = runtime.factory.call_args
    assert args == (MODEL,)
    assert kwargs["revision"] == REVISION
    assert kwargs["device"] == "cpu"


@pytest.mark.parametrize("revision", ["", " ", "main", "latest"])
def test_unpinned_revision_is_rejected_before_loading(runtime, revision):
    with pytest.raises(ValueError):
        make_gateway(runtime, revision=revision)

    runtime.factory.assert_not_called()


def test_documents_preserve_text_order_and_return_normalized_vectors(runtime):
    gateway = make_gateway(runtime)
    texts = ["Source: Jira\nTitle: Timeout\n\nCheckout stalled.", "PR fixes the timeout."]

    vectors = gateway.embed_documents(texts)

    args, kwargs = runtime.model.encode.call_args
    assert list(args[0]) == texts
    assert kwargs["normalize_embeddings"] is True
    assert len(vectors) == 2
    assert vectors[0][0] == 1.0
    assert vectors[1][1] == 1.0
    for vector in vectors:
        assert isinstance(vector, list)
        assert len(vector) == 384
        assert all(isinstance(value, float) and math.isfinite(value) for value in vector)
        assert math.sqrt(sum(value * value for value in vector)) == pytest.approx(1.0)


def test_query_instruction_is_added_once_and_vector_is_normalized(runtime):
    gateway = make_gateway(runtime)

    vector = gateway.embed_query("Why did checkout fail?")

    args, kwargs = runtime.model.encode.call_args
    assert list(args[0]) == [QUERY_INSTRUCTION + "Why did checkout fail?"]
    assert kwargs["normalize_embeddings"] is True
    assert len(vector) == 384
    assert math.sqrt(sum(value * value for value in vector)) == pytest.approx(1.0)


def test_empty_document_batch_skips_inference(runtime):
    gateway = make_gateway(runtime)

    assert gateway.embed_documents([]) == []
    runtime.model.encode.assert_not_called()


@pytest.mark.parametrize("text", ["", " \n\t"])
@pytest.mark.parametrize("role", ["document", "query"])
def test_blank_inputs_are_rejected_before_inference(runtime, text, role):
    gateway = make_gateway(runtime)

    with pytest.raises(ValueError):
        if role == "document":
            gateway.embed_documents([text])
        else:
            gateway.embed_query(text)

    runtime.model.encode.assert_not_called()


def test_document_at_512_tokens_including_special_tokens_is_accepted(runtime):
    gateway = make_gateway(runtime)
    text = " ".join(["word"] * 510)

    assert len(gateway.embed_documents([text])[0]) == 384
    assert runtime.model.tokenizer.call_args.args[0] == text


def test_entire_batch_is_checked_before_embedding_oversized_document(runtime):
    gateway = make_gateway(runtime)
    oversized = "Source: Jira " + " ".join(["word"] * 509)

    with pytest.raises(ValueError):
        gateway.embed_documents(["valid passage", oversized])

    runtime.model.encode.assert_not_called()


def test_query_instruction_and_special_tokens_count_toward_limit(runtime):
    gateway = make_gateway(runtime)
    budget = 512 - 2 - len(QUERY_INSTRUCTION.split())
    query = " ".join(["word"] * budget)

    assert len(gateway.embed_query(query)) == 384
    assert runtime.model.tokenizer.call_args.args[0] == QUERY_INSTRUCTION + query
    runtime.model.encode.reset_mock()

    with pytest.raises(ValueError):
        gateway.embed_query(query + " extra")

    runtime.model.encode.assert_not_called()
