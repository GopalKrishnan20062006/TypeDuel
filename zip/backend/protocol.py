from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any


class ProtocolError(ValueError):
    def __init__(self, message: str, code: str = "invalid_message") -> None:
        super().__init__(message)
        self.code = code


CLIENT_MESSAGE_TYPES = {
    "set_username",
    "resume",
    "find_match",
    "cancel_matchmaking",
    "player_ready",
    "typing_update",
    "request_rematch",
    "leave_room",
    "ping",
}
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9 _-]{2,18}$")


@dataclass(frozen=True)
class ClientMessage:
    type: str
    payload: dict[str, Any]


def parse_message(raw: str | bytes, max_bytes: int = 16_384) -> ClientMessage:
    if isinstance(raw, bytes):
        if len(raw) > max_bytes:
            raise ProtocolError("Message is too large.", "message_too_large")
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ProtocolError("Message must be valid UTF-8.") from error
    elif len(raw.encode("utf-8")) > max_bytes:
        raise ProtocolError("Message is too large.", "message_too_large")

    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, TypeError, RecursionError) as error:
        raise ProtocolError("Message must contain valid JSON.") from error
    if not isinstance(value, dict):
        raise ProtocolError("Message must be a JSON object.")

    message_type = value.get("type")
    payload = value.get("payload", {})
    if not isinstance(message_type, str) or message_type not in CLIENT_MESSAGE_TYPES:
        raise ProtocolError("Unknown message type.", "unknown_message_type")
    if not isinstance(payload, dict):
        raise ProtocolError("Message payload must be an object.")
    return ClientMessage(message_type, payload)


def validate_username(value: Any) -> str:
    if not isinstance(value, str):
        raise ProtocolError("Choose a username before finding a match.", "username_required")
    username = value.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ProtocolError(
            "Usernames must be 2–18 characters using letters, numbers, spaces, _ or -.",
            "invalid_username",
        )
    return username


def make_message(message_type: str, payload: dict[str, Any] | None = None) -> str:
    return json.dumps({"type": message_type, "payload": payload or {}}, separators=(",", ":"))
