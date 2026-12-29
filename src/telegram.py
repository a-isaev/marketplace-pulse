"""Plain text delivery. Never retry a request with an uncertain result."""
import json
import os
import socket
import ssl
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from http.client import HTTPException


def split_report(text: str, limit: int = 4096) -> list[str]:
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n\n", 0, limit)
        if cut <= 0:
            cut = text.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        parts.append(text)
    return parts


def _failure(reason: str, status: str = "unknown") -> str:
    # Raw exceptions can contain the bot token in the URL.
    print(f"Telegram — {reason}.", file=sys.stderr)
    return status


def _send(token: str, chat_id: str, text: str) -> str:
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode()
    try:
        request = Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=10) as response:
            data = json.load(response)
    except HTTPError as exc:
        return _failure(f"HTTP {exc.code}", "error" if 400 <= exc.code < 500 else "unknown")
    except (OSError, HTTPException, ValueError) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(cause, ssl.SSLCertVerificationError):
            return _failure("не удалось проверить сертификат TLS")
        if isinstance(cause, socket.gaierror):
            return _failure("DNS не определил адрес api.telegram.org")
        if isinstance(cause, TimeoutError):
            return _failure("истекло время ожидания ответа")
        if isinstance(cause, ValueError):
            return _failure("некорректный запрос или ответ")
        return _failure(f"сбой соединения ({type(cause).__name__})")
    if isinstance(data, dict):
        if data.get("ok") is False:
            return _failure("API отклонил запрос", "error")
        result = data.get("result")
        message_id = result.get("message_id") if isinstance(result, dict) else None
        if data.get("ok") is True and type(message_id) is int and message_id > 0:
            return "sent"
    return _failure("нет подтверждения с ID сообщения")


def send_report(text: str) -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id or not text.strip():
        return "error"
    for index, part in enumerate(split_report(text)):
        status = _send(token, chat_id, part)
        if status != "sent":
            return "partial" if index else status
    return "sent"
