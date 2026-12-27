import io
import json
import os

import boto3
import httpx
import pytest

from core.ai import Generation
from providers.ai import embedder_from_env, generator_from_env


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in tuple(os.environ):
        if name.startswith(("AI_", "OPENAI_", "OLLAMA_", "EMBEDDING_")):
            monkeypatch.delenv(name)


def configure(env, provider="openai"):
    for prefix in ("AI", "EMBEDDING"):
        env.setenv(prefix + "_PROVIDER", provider)
        env.setenv(prefix + "_MODEL", "demo")
        env.setenv(prefix + "_BUDGET_USD", "0.001")
        env.setenv(prefix + "_INPUT_USD_PER_MILLION", "1")
    env.setenv("AI_OUTPUT_USD_PER_MILLION", "2")
    env.setenv("OPENAI_API_KEY", "synthetic")


def test_disabled(monkeypatch):
    assert generator_from_env() is embedder_from_env() is None
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    with pytest.raises(ValueError):
        generator_from_env()
    monkeypatch.setenv("AI_MODEL", "test")
    assert generator_from_env()
    assert embedder_from_env() is None
    monkeypatch.setenv("OLLAMA_BASE_URL", "https://remote.test/v1")
    with pytest.raises(ValueError):
        generator_from_env()


@pytest.mark.parametrize(
    "url",
    ["http://remote.test", "https://user@host", "http://[::1]remote", "https://host/?private", "https://host\\@other"],
)
def test_endpoint(monkeypatch, url):
    configure(monkeypatch)
    monkeypatch.setenv("OPENAI_BASE_URL", url)
    with pytest.raises(ValueError) as exc:
        generator_from_env()
    assert url not in str(exc.value)


@pytest.mark.parametrize("name", ["AI_BUDGET_USD", "AI_INPUT_USD_PER_MILLION", "AI_OUTPUT_USD_PER_MILLION"])
@pytest.mark.parametrize("value", ["", "0", "NaN", "inf", "-1"])
def test_prices(monkeypatch, name, value):
    configure(monkeypatch)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        generator_from_env()


def reply():
    return {
        "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
        "usage": {"prompt_tokens": 2, "completion_tokens": 1},
    }


def test_reserve_and_settle(monkeypatch, respx_mock):
    configure(monkeypatch)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://demo.test/base")
    route = respx_mock.post("https://demo.test/base/chat/completions").respond(json=reply())
    model = generator_from_env()
    with pytest.raises(RuntimeError):
        model.generate("input", 500)
    assert not route.called
    for _ in range(2):
        assert model.generate("input", 300) == Generation("ok", 2, 1)
    assert route.calls.last.request.headers["Authorization"] == "Bearer synthetic"


def test_inflight(monkeypatch, respx_mock):
    configure(monkeypatch)
    model = generator_from_env()

    def handler(request):
        with pytest.raises(RuntimeError):
            model.generate("input", 300)
        return httpx.Response(200, json=reply())

    route = respx_mock.post().mock(side_effect=handler)
    assert model.generate("input", 300).text == "ok"
    assert route.call_count == 1


@pytest.mark.parametrize(
    "usage", [{}, {"prompt_tokens": True, "completion_tokens": 1}, {"prompt_tokens": 2, "completion_tokens": -1}]
)
def test_unknown_usage_stops_dispatch(monkeypatch, respx_mock, usage):
    configure(monkeypatch)
    route = respx_mock.post().respond(json={**reply(), "usage": usage})
    model = generator_from_env()
    for _ in range(2):
        with pytest.raises(RuntimeError):
            model.generate("input", 5)
    assert route.call_count == 1


def test_incomplete(monkeypatch, respx_mock):
    configure(monkeypatch)
    payload = reply()
    payload["choices"][0]["finish_reason"] = "length"
    respx_mock.post().respond(json=payload)
    with pytest.raises(RuntimeError):
        generator_from_env().generate("input", 5)


@pytest.mark.parametrize("vector", [[], [True], ["1"], [0], [1, 2]])
def test_ollama(monkeypatch, respx_mock, vector):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "ollama")
    monkeypatch.setenv("EMBEDDING_MODEL", "demo")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    route = respx_mock.post("http://127.0.0.1:11434/v1/embeddings").respond(json={"data": [{"embedding": vector}]})
    model = embedder_from_env()
    if vector == [1, 2]:
        assert model.embed("x") == [1.0, 2.0]
    else:
        with pytest.raises(RuntimeError):
            model.embed("x")
    assert "Authorization" not in route.calls.last.request.headers


@pytest.mark.parametrize("status", [200, 500])
def test_private_errors(monkeypatch, respx_mock, caplog, status):
    configure(monkeypatch)
    caplog.set_level("INFO")
    respx_mock.post().mock(
        return_value=httpx.Response(status, text="sensitive", extensions={"reason_phrase": b"private reason"})
    )
    with pytest.raises(RuntimeError) as exc:
        generator_from_env().generate("input", 1)
    for value in ("sensitive", "synthetic", "private reason"):
        assert value not in str(exc.value) + caplog.text
    assert exc.value.__context__ is exc.value.__cause__ is None


def test_bedrock(monkeypatch, mocker):
    configure(monkeypatch, "bedrock")
    client = mocker.patch.object(boto3, "client")
    runtime = client.return_value
    runtime.converse.return_value = {
        "usage": {"inputTokens": 3, "outputTokens": 1},
        "stopReason": "end_turn",
        "output": {"message": {"content": [{"text": "ok"}]}},
    }
    runtime.invoke_model.return_value = {
        "body": io.BytesIO(json.dumps({"embedding": [1.5], "inputTextTokenCount": 2}).encode())
    }
    assert generator_from_env().generate("hi", 2) == Generation("ok", 3, 1)
    assert embedder_from_env().embed("hi") == [1.5]
    assert client.call_args.kwargs["config"].retries["total_max_attempts"] == 1


def test_paid_embeddings_require_usage(monkeypatch, respx_mock):
    configure(monkeypatch)
    route = respx_mock.post().respond(json={"data": [{"embedding": [1]}]})
    model = embedder_from_env()
    for _ in range(2):
        with pytest.raises(RuntimeError):
            model.embed("x")
    assert route.call_count == 1


def test_actual_usage_depletes_balance(monkeypatch, respx_mock):
    configure(monkeypatch)
    monkeypatch.setenv("AI_BUDGET_USD", "0.000135")
    route = respx_mock.post().respond(json=reply())
    model = generator_from_env()
    assert model.generate("x", 2) == Generation("ok", 2, 1)
    with pytest.raises(RuntimeError):
        model.generate("x", 2)
    assert route.call_count == 1


def test_inconsistent_usage(monkeypatch, respx_mock):
    configure(monkeypatch)
    payload = reply()
    payload["usage"]["total_tokens"] = 999
    respx_mock.post().respond(json=payload)
    with pytest.raises(RuntimeError):
        generator_from_env().generate("x", 2)
