"""Offline acceptance checks, including the installed OpenAI SDK parser."""
import json
from pathlib import Path
from unittest.mock import Mock

import httpx
import openai
import pytest

from src import main

SAMPLE = Path(__file__).resolve().parents[1] / "data/sample.csv"
# Independent choices for the seven known signals.
CHOICES = {
    ("HOME-003", "drop"): "check_availability",
    ("HOME-003", "low"): "plan_supply",
    ("HOME-004", "out"): "check_delivery",
    ("HOME-006", "drr"): "review_ads",
    ("HOME-009", "no_revenue"): "check_attribution",
    ("HOME-010", "drop"): "check_visibility",
    ("HOME-011", "low"): "check_delivery",
}


def read_result(root):
    path, = root.glob("*/result.json")
    result = json.loads(path.read_text(encoding="utf-8"))
    assert path.with_name("report.txt").read_text(encoding="utf-8").rstrip() == result["report"].rstrip()
    return result


def test_preview(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "send_report", Mock(side_effect=AssertionError))
    monkeypatch.setattr(openai, "OpenAI", Mock(side_effect=AssertionError))
    assert main.main(["--csv", str(SAMPLE)]) == 0
    data = read_result(tmp_path / "output")
    assert data["delivery"] == "preview"
    assert data["advice"]["source"] == "fallback"
    assert len(data["advice"]["items"]) == 7
    assert "HOME-001" not in data["report"]
    assert data["report"].count("HOME-003") == 1
    assert data["report"].index("HOME-004") < data["report"].index("HOME-003")


def test_sdk_to_delivery(tmp_path, monkeypatch):
    def respond(request):
        body = json.loads(request.content)
        assert body["text"]["format"]["strict"] is True
        signals = json.loads(body["input"])["signals"]
        items = [{"signal_id": s["id"], "action": CHOICES[s["sku"], s["kind"]]} for s in signals]
        return httpx.Response(200, json={
            "id": "resp_mock", "object": "response", "status": "completed",
            "model": "gpt-4.1-mini", "created_at": 1,
            "output": [{"type": "message", "id": "msg_mock", "role": "assistant",
                        "status": "completed", "content": [{"type": "output_text",
                        "text": json.dumps({"items": items}), "annotations": []}]}],
        })

    sdk = openai.OpenAI
    client = httpx.Client(transport=httpx.MockTransport(respond))
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-offline-key")
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: sdk(http_client=client, **kw))

    def deliver(text):
        saved = read_result(tmp_path)
        assert saved["report"] == text
        assert saved["delivery"] == "pending"
        assert saved["advice"]["source"] == "llm"
        assert "dummy-offline-key" not in json.dumps(saved)
        return "sent"

    sender = Mock(side_effect=deliver)
    monkeypatch.setattr(main, "send_report", sender)
    assert main.run(SAMPLE, tmp_path, True, True) == 0
    sender.assert_called_once()
    assert read_result(tmp_path)["delivery"] == "sent"


@pytest.mark.parametrize("status", ["error", "unknown", "partial"])
def test_failed_delivery_preserves_report(tmp_path, monkeypatch, status):
    sender = Mock(return_value=status)
    monkeypatch.setattr(main, "send_report", sender)
    assert main.run(SAMPLE, tmp_path, False, True) == 1
    sender.assert_called_once()
    assert read_result(tmp_path)["delivery"] == status


def test_invalid_input_never_sends(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "send_report", Mock(side_effect=AssertionError))
    Path("bad.csv").write_text("wrong\n1\n")
    assert main.main(["--csv", "bad.csv", "--send"]) == 1
    assert not Path("output").exists()


@pytest.mark.parametrize("flag", ["--s", "--l"])
def test_require_explicit_flags(monkeypatch, flag):
    monkeypatch.setattr(main, "run", Mock(side_effect=AssertionError))
    with pytest.raises(SystemExit) as exc:
        main.main([flag])
    assert exc.value.code == 2
