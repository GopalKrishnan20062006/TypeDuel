from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from backend.config import settings
from backend.game_manager import GameManager
from backend.protocol import ProtocolError, make_message, parse_message

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def create_handler(manager: GameManager) -> Callable[[ServerConnection], Any]:
    async def handler(websocket: ServerConnection) -> None:
        try:
            player = await manager.connect(websocket)
            async for raw_message in websocket:
                try:
                    message = parse_message(raw_message, settings.max_message_bytes)
                    if message.type == "resume":
                        player = await manager.resume(websocket, message.payload.get("token", ""))
                    else:
                        await manager.handle(player, message.type, message.payload)
                except (ProtocolError, ValueError) as error:
                    payload = {"message": str(error), "code": getattr(error, "code", "invalid_action")}
                    await websocket.send(make_message("error", payload))
        except ConnectionClosed:
            pass
        finally:
            await manager.disconnect(websocket)

    return handler


async def main() -> None:
    manager = GameManager(
        countdown_seconds=settings.countdown_seconds,
        reconnect_grace_seconds=settings.reconnect_grace_seconds,
    )
    async with serve(
        create_handler(manager),
        settings.host,
        settings.port,
        ping_interval=20,
        ping_timeout=20,
        max_size=settings.max_message_bytes,
    ) as server:
        sockets = server.sockets or []
        address = sockets[0].getsockname() if sockets else (settings.host, settings.port)
        logger.info("TypeDuel WebSocket server listening on %s:%s", address[0], address[1])
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Server stopped.")
