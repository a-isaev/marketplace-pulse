"""Plain text delivery. Never retry a request with an uncertain result."""
import json
import os
from urllib.error import HTTPError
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
        return "error" if 400 <= exc.code < 500 else "unknown"
    except (OSError, HTTPException, ValueError):
        return "unknown"
    if isinstance(data, dict):
        if data.get("ok") is False:
            return "error"
        result = data.get("result")
        message_id = result.get("message_id") if isinstance(result, dict) else None
        if data.get("ok") is True and type(message_id) is int and message_id > 0:
            return "sent"
    return "unknown"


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
