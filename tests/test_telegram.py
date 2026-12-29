import io
import json
from unittest.mock import patch
from urllib.error import HTTPError

import pytest

from src.telegram import send_report, split_report


def success():
    return io.BytesIO(b'{"ok":true,"result":{"message_id":42}}')


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "dummy")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    with patch("src.telegram.urlopen") as mock:
        yield mock


def test_plain_text_delivery(api):
    api.return_value = success()
    text = "Лампа <A> & B"
    assert send_report(text) == "sent"
    request = api.call_args.args[0]
    assert request.full_url == "https://api.telegram.org/botdummy/sendMessage"
    assert json.loads(request.data) == {"chat_id": "123", "text": text}


@pytest.mark.parametrize("error, expected", [
    (TimeoutError(), "unknown"),
    (HTTPError("", 400, "bad chat", {}, None), "error"),
    (HTTPError("", 401, "bad token", {}, None), "error"),
    (HTTPError("", 502, "gateway", {}, None), "unknown"),
])
def test_no_retry(api, error, expected):
    api.side_effect = error
    assert send_report("Тест") == expected
    api.assert_called_once()


def test_invalid_result(api):
    api.side_effect = [io.BytesIO(b'{"ok":false}'), io.BytesIO(b'unknown')]
    assert send_report("Тест") == "error"
    assert send_report("Тест") == "unknown"


def test_partial_delivery(api):
    text = "а" * 4000 + "\n\n" + "б" * 5000
    assert split_report(text) == ["а" * 4000, "б" * 4096, "б" * 904]
    api.side_effect = [success(), TimeoutError()]
    assert send_report(text) == "partial"
    assert api.call_count == 2


def test_missing_chat_id(api, monkeypatch):
    monkeypatch.delenv("TELEGRAM_CHAT_ID")
    assert send_report("Тест") == "error"
    api.assert_not_called()


@pytest.mark.parametrize("message_id", [None, True, 0, "42"])
def test_unconfirmed_message(api, message_id):
    body = {"ok": True, "result": {"message_id": message_id}}
    api.return_value = io.BytesIO(json.dumps(body).encode())
    assert send_report("Тест") == "unknown"
    api.assert_called_once()


def test_network_diagnostic_hides_token(api, capsys):
    from urllib.error import URLError

    api.side_effect = URLError(ConnectionResetError("https://api.telegram.org/botdummy/sendMessage"))
    assert send_report("Тест") == "unknown"
    err = capsys.readouterr().err
    assert "ConnectionResetError" in err
    assert "dummy" not in err
    api.assert_called_once()
