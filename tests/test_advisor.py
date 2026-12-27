import json
from unittest.mock import patch

import httpx
import openai
import pytest

from src.advisor import advise
from src.models import Analysis, Signal


@pytest.fixture
def analysis():
    day = "2026-03-03"
    signal = Signal(
        id="A:out", sku="A", name="Чашка", kind="out", priority="Critical",
        start=day, end=day, values={"stock": 0}, threshold=0, reason="Остаток 0 шт.",
    )
    return Analysis(day=day, metrics=[], signals=[signal], warnings=[])


@pytest.fixture
def parse(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    with patch("openai.OpenAI") as factory:
        parser = factory.return_value.__enter__.return_value.responses.parse
        parser.return_value.status = "completed"
        parser.return_value.usage = None
        yield parser


def test_sdk_structured_response(analysis, monkeypatch):
    # Exercise SDK schema generation and parsing without an HTTP connection.
    def handler(request):
        body = json.loads(request.content)
        assert body["text"]["format"]["strict"] is True
        assert body["store"] is False
        assert "Чашка" not in body["input"]
        text = '{"items":[{"signal_id":"A:out","action":"check_delivery"}]}'
        return httpx.Response(200, json={
            "id": "resp_mock", "object": "response", "status": "completed",
            "output": [{
                "type": "message", "role": "assistant", "status": "completed",
                "id": "msg_mock",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }],
            "usage": {"input_tokens": 130, "output_tokens": 23, "total_tokens": 153},
        })

    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    client = openai.OpenAI(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    with patch("openai.OpenAI", return_value=client):
        result = advise(analysis, True)
    assert result.source == "llm"
    assert result.items[0].action == "check_delivery"
    assert result.usage == {"input_tokens": 130, "output_tokens": 23}


@pytest.mark.parametrize("items", [
    [],
    [{"signal_id": "B:out", "action": "check_delivery"}],
    [{"signal_id": "A:out", "action": "review_ads"}],
    [{"signal_id": "A:out", "action": "check_delivery"}] * 2,
    [{"signal_id": "A:out", "action": "check_delivery", "sku": "B"}],
    "wrong",
])
def test_invalid_response_uses_full_fallback(analysis, parse, items):
    parse.return_value.output_parsed = {"items": items}
    result = advise(analysis, True)
    parse.assert_called_once()
    assert result.source == "fallback"
    assert result.items[0].action == "check_stock"
    assert "проверк" in result.reason


@pytest.mark.parametrize("exc", [
    openai.APITimeoutError(request=httpx.Request("POST", "https://example.org")),
    openai.APIConnectionError(request=httpx.Request("POST", "https://example.org")),
    ValueError("dummy"),
])
def test_api_failure(analysis, parse, exc):
    parse.side_effect = exc
    result = advise(analysis, True)
    assert result.source == "fallback"
    assert result.reason and "dummy" not in result.reason


def test_no_call(analysis, parse, monkeypatch):
    assert advise(analysis, False).source == "fallback"
    monkeypatch.delenv("OPENAI_API_KEY")
    assert "ключ" in advise(analysis, True).reason
    analysis.signals.clear()
    assert advise(analysis, True).items == []
    parse.assert_not_called()


@pytest.mark.parametrize("body", [
    {}, {"status": "completed", "output": None},
    {"status": "completed", "output": [], "usage": {}},
])
def test_broken_http_envelope(analysis, monkeypatch, body):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=body))
    client = openai.OpenAI(http_client=httpx.Client(transport=transport))
    with patch("openai.OpenAI", return_value=client):
        result = advise(analysis, True)
    assert result.source == "fallback"
    assert result.usage == {}
    assert result.items[0].action == "check_stock"
