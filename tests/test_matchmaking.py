import asyncio

import pytest

from backend.game_manager import GameManager


class FakeWebSocket:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)

    async def close(self):
        return None


async def make_player(manager, name):
    websocket = FakeWebSocket()
    player = await manager.connect(websocket)
    await manager.set_username(player, name)
    return player


@pytest.mark.asyncio
async def test_successful_matchmaking_and_unique_room():
    manager = GameManager(countdown_seconds=0)
    first = await make_player(manager, "first")
    second = await make_player(manager, "second")

    await manager.find_match(first)
    assert len(manager.queue) == 1
    await manager.find_match(second)

    assert len(manager.queue) == 0
    assert first.room_id == second.room_id
    assert first.room_id in manager.rooms
    assert manager.rooms[first.room_id].players == (first, second)


@pytest.mark.asyncio
async def test_multiple_matches_are_independent_and_room_ids_unique():
    manager = GameManager(countdown_seconds=0)
    players = [await make_player(manager, f"player{i}") for i in range(4)]
    for player in players:
        await manager.find_match(player)

    assert len(manager.rooms) == 2
    assert players[0].room_id != players[2].room_id
    assert len(set(player.room_id for player in players)) == 2
    assert manager.rooms[players[0].room_id].players == (players[0], players[1])
    assert manager.rooms[players[2].room_id].players == (players[2], players[3])


@pytest.mark.asyncio
async def test_duplicate_matchmaking_is_rejected():
    manager = GameManager()
    player = await make_player(manager, "fast typer")
    await manager.find_match(player)

    with pytest.raises(ValueError, match="already searching"):
        await manager.find_match(player)


@pytest.mark.asyncio
async def test_disconnecting_player_is_removed_from_queue():
    manager = GameManager(reconnect_grace_seconds=0)
    websocket = FakeWebSocket()
    player = await manager.connect(websocket)
    await manager.set_username(player, "queued")
    await manager.find_match(player)

    await manager.disconnect(websocket)
    await asyncio.sleep(0.01)

    assert len(manager.queue) == 0
    assert player not in manager.players_by_token.values()


@pytest.mark.asyncio
async def test_cancel_matchmaking_removes_player():
    manager = GameManager()
    player = await make_player(manager, "queued")
    await manager.find_match(player)

    await manager.cancel_matchmaking(player)

    assert len(manager.queue) == 0


@pytest.mark.asyncio
async def test_resume_replaces_a_still_active_connection():
    manager = GameManager()
    old_socket = FakeWebSocket()
    player = await manager.connect(old_socket)
    await manager.set_username(player, "returning")
    new_socket = FakeWebSocket()
    temporary_player = await manager.connect(new_socket)

    resumed = await manager.resume(new_socket, player.token)

    assert resumed is player
    assert player.connected
    assert manager.connections == {new_socket: player}
    assert temporary_player.token not in manager.players_by_token
    assert any('"type":"session_restored"' in message for message in new_socket.messages)


@pytest.mark.asyncio
async def test_leaving_room_cleans_up_room_and_resets_players():
    manager = GameManager(countdown_seconds=0)
    first = await make_player(manager, "first")
    second = await make_player(manager, "second")
    await manager.find_match(first)
    await manager.find_match(second)
    room = manager.rooms[first.room_id]

    await manager.leave_room(first)

    assert room.id not in manager.rooms
    assert first.room_id is None
    assert second.room_id is None
    assert first.ready is False
    assert second.ready is False
    assert any(message.startswith('{"type":"opponent_disconnected"') for message in second.websocket.messages)
