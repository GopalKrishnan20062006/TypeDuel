from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
import uuid

if TYPE_CHECKING:
    from websockets.asyncio.server import ServerConnection


@dataclass(eq=False)
class Player:
    websocket: ServerConnection
    username: str | None = None
    token: str = ""
    public_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    room_id: str | None = None
    connected: bool = True
    last_sequence: int = -1
    typed_text: str = ""
    ready: bool = False
    reconnect_task: asyncio.Task[None] | None = field(default=None, repr=False)
