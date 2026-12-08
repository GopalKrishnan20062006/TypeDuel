import asyncio
import json
import time

import pytest

from backend.player import Player
from backend.room import GameState, Room


class FakeWebSocket:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(json.loads(message))

    async def close(self):
        return None


def players():
    return Player(FakeWebSocket(), username="alpha"), Player(FakeWebSocket(), username="bravo")


@pytest.mark.asyncio
async def test_server_calculates_wpm_and_accuracy():
    first, second = players()
    room = Room((first, second), countdown_seconds=0, passage="abcde")
    room.state = GameState.IN_PROGRESS
    room.started_at = time.monotonic() - 60

    result = await room.update_progress(first, "abXde", 1)

    assert result["correct_characters"] == 4
    assert result["typed_characters"] == 5
    assert result["wpm"] == 0.8
    assert result["accuracy"] == 80


@pytest.mark.asyncio
async def test_completion_declares_first_correct_finisher_and_sends_results():
    first, second = players()
    room = Room((first, second), countdown_seconds=0, passage="race")
    room.state = GameState.IN_PROGRESS
    room.started_at = time.monotonic() - 2

    await room.update_progress(first, "race", 1)

    assert room.state is GameState.FINISHED
    assert room.winner is first
    events = [message["type"] for message in first.websocket.messages]
    assert "race_finished" in events
    result = next(message["payload"] for message in first.websocket.messages if message["type"] == "race_finished")
    assert result["winner"] == "alpha"
    assert result["players"][0]["position"] == 1
    assert result["players"][0]["completion_seconds"] is not None


@pytest.mark.asyncio
async def test_countdown_is_broadcast_and_race_starts_synchronously():
    first, second = players()
    room = Room((first, second), countdown_seconds=0.03, passage="race")
    await room.ready(first)
    await room.ready(second)
    await asyncio.sleep(0.06)

    assert room.state is GameState.IN_PROGRESS
    for player in (first, second):
        types = [message["type"] for message in player.websocket.messages]
        assert "countdown" in types
        assert "race_started" in types
    first_start = next(message for message in first.websocket.messages if message["type"] == "race_started")
    second_start = next(message for message in second.websocket.messages if message["type"] == "race_started")
    assert first_start["payload"]["started_at"] == second_start["payload"]["started_at"]


@pytest.mark.asyncio
async def test_rematch_resets_room_state_after_both_players_request():
    first, second = players()
    room = Room((first, second), countdown_seconds=0, passage="race")
    room.state = GameState.FINISHED
    room.winner = first
    first.typed_text = "race"

    assert await room.begin_rematch(first) is False
    assert await room.begin_rematch(second) is True

    assert room.state is GameState.WAITING
    assert room.winner is None
    assert first.typed_text == ""
    assert first.last_sequence == -1
    assert all(message["type"] == "match_found" for message in first.websocket.messages[-1:])


@pytest.mark.asyncio
async def test_simultaneous_updates_from_both_players_are_safe():
    first, second = players()
    room = Room((first, second), countdown_seconds=0, passage="abcdefghij")
    room.state = GameState.IN_PROGRESS
    room.started_at = time.monotonic()

    results = await asyncio.gather(
        room.update_progress(first, "abc", 1),
        room.update_progress(second, "ab", 1),
    )

    assert [result["progress"] for result in results] == [30, 20]
    assert first.typed_text == "abc"
    assert second.typed_text == "ab"


@pytest.mark.asyncio
async def test_stale_typing_updates_are_rejected():
    first, second = players()
    room = Room((first, second), countdown_seconds=0, passage="abcdefghij")
    room.state = GameState.IN_PROGRESS
    room.started_at = time.monotonic()
    await room.update_progress(first, "a", 2)

    with pytest.raises(ValueError, match="stale"):
        await room.update_progress(first, "ab", 1)


@pytest.mark.asyncio
async def test_disconnect_during_race_finishes_for_opponent():
    from backend.game_manager import GameManager

    manager = GameManager(countdown_seconds=0, reconnect_grace_seconds=0.01)
    sockets = [FakeWebSocket(), FakeWebSocket()]
    first = await manager.connect(sockets[0])
    second = await manager.connect(sockets[1])
    await manager.set_username(first, "alpha")
    await manager.set_username(second, "bravo")
    await manager.find_match(first)
    await manager.find_match(second)
    room = manager.rooms[first.room_id]
    room.state = GameState.IN_PROGRESS
    room.started_at = time.monotonic()

    await manager.disconnect(sockets[0])
    await asyncio.sleep(0.03)

    assert room.state is GameState.FINISHED
    assert room.winner is second
    assert any(message["type"] == "opponent_disconnected" for message in sockets[1].messages)


@pytest.mark.asyncio
async def test_session_resume_restores_snapshot_during_active_room():
    from backend.game_manager import GameManager

    manager = GameManager(countdown_seconds=0, reconnect_grace_seconds=60)
    old_socket, opponent_socket, new_socket = FakeWebSocket(), FakeWebSocket(), FakeWebSocket()
    first = await manager.connect(old_socket)
    second = await manager.connect(opponent_socket)
    await manager.set_username(first, "alpha")
    await manager.set_username(second, "bravo")
    await manager.find_match(first)
    await manager.find_match(second)
    room = manager.rooms[first.room_id]
    room.state = GameState.IN_PROGRESS
    room.started_at = time.monotonic()
    token = first.token

    await manager.disconnect(old_socket)
    temporary_player = await manager.connect(new_socket)
    restored_player = await manager.resume(new_socket, token)

    assert restored_player is first
    assert first.connected is True
    assert first.websocket is new_socket
    assert await manager.player_for(new_socket) is first
    assert temporary_player.token not in manager.players_by_token
    assert room.state is GameState.IN_PROGRESS

    restored_messages = [message for message in new_socket.messages if message["type"] == "session_restored"]
    snapshots = [message for message in new_socket.messages if message["type"] == "game_snapshot"]
    assert len(restored_messages) == 1
    assert restored_messages[0]["payload"]["room_id"] == room.id
    assert len(snapshots) == 1
    assert snapshots[0]["payload"]["room_id"] == room.id
    assert snapshots[0]["payload"]["state"] == GameState.IN_PROGRESS.value
    assert snapshots[0]["payload"]["opponent_connected"] is True
