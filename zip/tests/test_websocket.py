import asyncio
import json

import pytest
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect

from backend.game_manager import GameManager
from backend.server import create_handler


async def receive_type(websocket, expected, timeout=2):
    async def receive():
        while True:
            message = json.loads(await websocket.recv())
            if message["type"] == expected:
                return message

    return await asyncio.wait_for(receive(), timeout)


@pytest.mark.asyncio
async def test_clients_match_and_complete_a_race_over_websockets():
    manager = GameManager(countdown_seconds=0.03, reconnect_grace_seconds=0)
    async with serve(create_handler(manager), "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        async with connect(f"ws://127.0.0.1:{port}") as first, connect(
            f"ws://127.0.0.1:{port}"
        ) as second:
            await receive_type(first, "connection_established")
            await receive_type(second, "connection_established")
            await first.send(json.dumps({"type": "set_username", "payload": {"username": "alpha"}}))
            await second.send(json.dumps({"type": "set_username", "payload": {"username": "bravo"}}))
            await receive_type(first, "username_set")
            await receive_type(second, "username_set")
            await first.send(json.dumps({"type": "find_match", "payload": {}}))
            await receive_type(first, "matchmaking_status")
            await second.send(json.dumps({"type": "find_match", "payload": {}}))
            first_match, second_match = await asyncio.gather(
                receive_type(first, "match_found"),
                receive_type(second, "match_found"),
            )
            passage = first_match["payload"]["passage"]
            assert second_match["payload"]["passage"] == passage

            await first.send(json.dumps({"type": "player_ready", "payload": {}}))
            await second.send(json.dumps({"type": "player_ready", "payload": {}}))
            await asyncio.gather(
                receive_type(first, "race_started"),
                receive_type(second, "race_started"),
            )
            await first.send(json.dumps({
                "type": "typing_update",
                "payload": {"typed_text": passage, "sequence": 1},
            }))
            result_a, result_b = await asyncio.gather(
                receive_type(first, "race_finished"),
                receive_type(second, "race_finished"),
            )
            assert result_a["payload"]["winner"] == "alpha"
            assert result_b["payload"]["winner"] == "alpha"


@pytest.mark.asyncio
async def test_invalid_messages_return_errors_without_closing_connection():
    manager = GameManager()
    async with serve(create_handler(manager), "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        async with connect(f"ws://127.0.0.1:{port}") as websocket:
            await receive_type(websocket, "connection_established")
            await websocket.send("{malformed")
            error = await receive_type(websocket, "error")
            assert error["payload"]["code"] == "invalid_message"
            await websocket.send(json.dumps({"type": [], "payload": {}}))
            invalid_type = await receive_type(websocket, "error")
            assert invalid_type["payload"]["code"] == "unknown_message_type"
            await websocket.send(json.dumps({"type": "ping", "payload": {"sent_at": 123}}))
            pong = await receive_type(websocket, "pong")
            assert pong["payload"]["sent_at"] == 123
