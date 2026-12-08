from __future__ import annotations

import asyncio
import logging
import secrets
from typing import Any

from websockets.exceptions import ConnectionClosed

from backend.matchmaking import MatchmakingQueue
from backend.player import Player
from backend.protocol import make_message
from backend.room import Room

logger = logging.getLogger(__name__)


class GameManager:
    def __init__(self, *, countdown_seconds: float = 3, reconnect_grace_seconds: float = 10) -> None:
        self.countdown_seconds = countdown_seconds
        self.reconnect_grace_seconds = reconnect_grace_seconds
        self._lock = asyncio.Lock()
        self.queue = MatchmakingQueue()
        self.rooms: dict[str, Room] = {}
        self.connections: dict[Any, Player] = {}
        self.players_by_token: dict[str, Player] = {}

    async def connect(self, websocket: Any) -> Player:
        player = Player(websocket=websocket, token=secrets.token_urlsafe(24))
        async with self._lock:
            self.connections[websocket] = player
            self.players_by_token[player.token] = player
            online_count = len(self.connections)
            existing_players = [member for connection, member in self.connections.items() if connection is not websocket]
        await self._send(player, "connection_established", {
            "online_players": online_count,
            "resume_token": player.token,
        })
        await asyncio.gather(*(
            self._send(member, "presence_update", {"online_players": online_count})
            for member in existing_players
        ))
        return player

    async def set_username(self, player: Player, username: str) -> None:
        async with self._lock:
            if player.room_id or player in self.queue:
                raise ValueError("Your username cannot be changed while queued or in a room.")
            player.username = username
        await self._send(player, "username_set", {"username": username})

    async def find_match(self, player: Player) -> None:
        async with self._lock:
            if not player.username:
                raise ValueError("Choose a username before finding a match.")
            if player.room_id:
                raise ValueError("You are already in a room.")
            opponent = self.queue.add_or_pair(player)
            if opponent is None:
                queued = True
                room = None
            else:
                room = Room(
                    (opponent, player),
                    countdown_seconds=self.countdown_seconds,
                )
                self.rooms[room.id] = room
                opponent.room_id = player.room_id = room.id
                queued = False

        if queued:
            await self._send(player, "matchmaking_status", {"status": "searching", "position": 1})
        elif room:
            await room.send_match_found()

    async def cancel_matchmaking(self, player: Player) -> None:
        async with self._lock:
            removed = self.queue.remove(player)
        if not removed:
            raise ValueError("You are not currently searching for a match.")
        await self._send(player, "matchmaking_status", {"status": "cancelled"})

    async def leave_room(self, player: Player) -> None:
        async with self._lock:
            room = self.rooms.pop(player.room_id, None) if player.room_id else None
            if not room:
                raise ValueError("You are not currently in a room.")
            for member in room.players:
                if member.reconnect_task and not member.reconnect_task.done():
                    member.reconnect_task.cancel()
                if not member.connected:
                    self.players_by_token.pop(member.token, None)
                member.room_id = None
                member.ready = False
        await room.notify_departure(player)

    async def disconnect(self, websocket: Any) -> None:
        async with self._lock:
            player = self.connections.pop(websocket, None)
            if player is None:
                return
            player.connected = False
            self.queue.remove(player)
            room = self.rooms.get(player.room_id or "")
            if player.reconnect_task and not player.reconnect_task.done():
                player.reconnect_task.cancel()
            player.reconnect_task = asyncio.create_task(self._expire_connection(player, room))

    async def _expire_connection(self, player: Player, room: Room | None) -> None:
        try:
            await asyncio.sleep(self.reconnect_grace_seconds)
            async with self._lock:
                if player.connected:
                    return
                self.players_by_token.pop(player.token, None)
                if room and self.rooms.get(room.id) is room:
                    if all(not member.connected for member in room.players):
                        self.rooms.pop(room.id, None)
                        for member in room.players:
                            member.room_id = None
                        return
            if room:
                await room.disconnect(player)
                async with self._lock:
                    if all(not member.connected for member in room.players):
                        self.rooms.pop(room.id, None)
                        for member in room.players:
                            member.room_id = None
        except asyncio.CancelledError:
            raise

    async def resume(self, websocket: Any, token: str) -> Player:
        async with self._lock:
            if not isinstance(token, str):
                raise ValueError("This session can no longer be resumed.")
            player = self.players_by_token.get(token)
            if player is None:
                raise ValueError("This session can no longer be resumed.")
            temporary_player = self.connections.pop(websocket, None)
            if temporary_player and temporary_player is not player:
                self.players_by_token.pop(temporary_player.token, None)
                temporary_player.connected = False
            old_websocket = player.websocket
            if old_websocket is not websocket:
                self.connections.pop(old_websocket, None)
            player.websocket = websocket
            player.connected = True
            self.connections[websocket] = player
            if player.reconnect_task and not player.reconnect_task.done():
                player.reconnect_task.cancel()
            room = self.rooms.get(player.room_id or "")
            online_count = len(self.connections)
            other_players = [member for member in self.connections.values() if member is not player]
            online_count = len(self.connections)
            remaining_players = list(self.connections.values())
        await asyncio.gather(*(
            self._send(member, "presence_update", {"online_players": online_count})
            for member in remaining_players
        ))
        try:
            await old_websocket.close()
        except ConnectionClosed:
            logger.debug("Previous connection was already closed")
        await self._send(player, "session_restored", {
            "username": player.username,
            "online_players": online_count,
            "room_id": player.room_id,
        })
        await asyncio.gather(*(
            self._send(member, "presence_update", {"online_players": online_count})
            for member in other_players
        ))
        if room:
            await self._send(player, "game_snapshot", await room.snapshot(player))
        return player

    async def player_for(self, websocket: Any) -> Player | None:
        async with self._lock:
            return self.connections.get(websocket)

    async def handle(self, player: Player, message_type: str, payload: dict[str, Any]) -> None:
        if message_type == "ping":
            await self._send(player, "pong", {"sent_at": payload.get("sent_at")})
        elif message_type == "set_username":
            from backend.protocol import validate_username

            await self.set_username(player, validate_username(payload.get("username")))
        elif message_type == "find_match":
            await self.find_match(player)
        elif message_type == "cancel_matchmaking":
            await self.cancel_matchmaking(player)
        elif message_type == "player_ready":
            await self._room_for(player).ready(player)
        elif message_type == "typing_update":
            await self._room_for(player).update_progress(
                player,
                payload.get("typed_text"),
                payload.get("sequence"),
            )
        elif message_type == "request_rematch":
            await self._room_for(player).begin_rematch(player)
        elif message_type == "leave_room":
            await self.leave_room(player)
        else:
            raise ValueError("Unsupported message.")

    def _room_for(self, player: Player) -> Room:
        room = self.rooms.get(player.room_id or "")
        if room is None:
            raise ValueError("You are not currently in a room.")
        return room

    @staticmethod
    async def _send(player: Player, message_type: str, payload: dict[str, Any]) -> None:
        if not player.connected:
            return
        try:
            await player.websocket.send(make_message(message_type, payload))
        except ConnectionClosed:
            logger.debug("Could not send %s to disconnected player", message_type)
