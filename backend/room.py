from __future__ import annotations

import asyncio
import logging
import time
import uuid
from enum import StrEnum
from typing import Any

from websockets.exceptions import ConnectionClosed

from backend.player import Player
from backend.protocol import make_message
from backend.word_generator import random_passage

logger = logging.getLogger(__name__)


class GameState(StrEnum):
    WAITING = "WAITING"
    COUNTDOWN = "COUNTDOWN"
    IN_PROGRESS = "IN_PROGRESS"
    FINISHED = "FINISHED"


class Room:
    def __init__(
        self,
        players: tuple[Player, Player],
        *,
        countdown_seconds: float = 3,
        passage: str | None = None,
    ) -> None:
        self.id = uuid.uuid4().hex[:8].upper()
        self.players = players
        self.countdown_seconds = max(0, countdown_seconds)
        self.passage = passage or random_passage()
        self.state = GameState.WAITING
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.winner: Player | None = None
        self.finish_reason: str | None = None
        self._lock = asyncio.Lock()
        self._countdown_task: asyncio.Task[None] | None = None
        self._rematch_requests: set[Player] = set()

    def contains(self, player: Player) -> bool:
        return player in self.players

    def opponent_of(self, player: Player) -> Player:
        if player not in self.players:
            raise ValueError("Player is not in this room.")
        return self.players[1] if self.players[0] is player else self.players[0]

    def match_payload(self, recipient: Player) -> dict[str, Any]:
        return {
            "room_id": self.id,
            "passage": self.passage,
            "players": [
                {
                    "username": player.username,
                    "player_id": player.public_id,
                    "is_you": player is recipient,
                }
                for player in self.players
            ],
        }

    async def send_match_found(self) -> None:
        await asyncio.gather(
            *(self._send(player, "match_found", self.match_payload(player)) for player in self.players)
        )

    async def ready(self, player: Player) -> None:
        async with self._lock:
            self._require_member(player)
            if self.state is not GameState.WAITING:
                raise ValueError("The room is not waiting for players.")
            player.ready = True
            all_ready = all(member.ready and member.connected for member in self.players)
            if all_ready:
                self.state = GameState.COUNTDOWN
                self._countdown_task = asyncio.create_task(self._run_countdown())
            ready_count = sum(member.ready for member in self.players)
        await self._broadcast("countdown", {
            "state": "waiting",
            "ready_count": ready_count,
            "player_count": len(self.players),
        })

    async def _run_countdown(self) -> None:
        try:
            steps = max(1, int(self.countdown_seconds))
            for number in range(steps, 0, -1):
                if self.countdown_seconds:
                    await self._broadcast("countdown", {"state": "counting", "value": number})
                    await asyncio.sleep(self.countdown_seconds / steps)
            async with self._lock:
                if self.state is not GameState.COUNTDOWN or not all(p.connected for p in self.players):
                    return
                self.state = GameState.IN_PROGRESS
                self.started_at = time.monotonic()
            await self._broadcast("race_started", {"started_at": time.time()})
        except asyncio.CancelledError:
            raise

    async def update_progress(self, player: Player, typed_text: str, sequence: int) -> dict[str, Any]:
        if not isinstance(typed_text, str):
            raise ValueError("Typed text must be a string.")
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
            raise ValueError("Update sequence must be a non-negative integer.")

        async with self._lock:
            self._require_member(player)
            if self.state is not GameState.IN_PROGRESS or self.started_at is None:
                raise ValueError("The race has not started.")
            if sequence <= player.last_sequence:
                raise ValueError("This typing update is stale.")
            if len(typed_text) > len(self.passage) + 32:
                raise ValueError("Typed text is longer than the passage.")

            player.last_sequence = sequence
            player.typed_text = typed_text
            stats = self._statistics(player, time.monotonic())
            progress = {
                **stats,
                "username": player.username,
                "finished": typed_text == self.passage,
            }
            opponent = self.opponent_of(player)
            should_finish = typed_text == self.passage and self.state is GameState.IN_PROGRESS
            if should_finish:
                self.state = GameState.FINISHED
                self.finished_at = time.monotonic()
                self.winner = player
                self.finish_reason = "completed"
                results = self._results()
            else:
                results = None

        await self._send(player, "player_progress", progress)
        await self._send(opponent, "opponent_progress", progress)
        if results is not None:
            await self._broadcast("race_finished", results)
        return progress

    def _statistics(self, player: Player, now: float) -> dict[str, Any]:
        elapsed = max(0.001, now - (self.started_at or now))
        correct = sum(
            1 for index, character in enumerate(player.typed_text[: len(self.passage)])
            if character == self.passage[index]
        )
        total = len(player.typed_text)
        return {
            "progress": round(min(len(player.typed_text), len(self.passage)) / len(self.passage) * 100, 1),
            "wpm": round((correct / 5) / (elapsed / 60), 1),
            "accuracy": round(correct / total * 100, 1) if total else 100.0,
            "correct_characters": correct,
            "typed_characters": total,
            "elapsed_seconds": round(elapsed, 2),
        }

    def _results(self) -> dict[str, Any]:
        now = self.finished_at or time.monotonic()
        rows = []
        for player in self.players:
            stats = self._statistics(player, now)
            completed = player is self.winner and self.finish_reason == "completed"
            rows.append({
                "username": player.username,
                "player_id": player.public_id,
                "wpm": stats["wpm"],
                "accuracy": stats["accuracy"],
                "completion_seconds": round(now - (self.started_at or now), 2) if completed else None,
                "progress": stats["progress"],
                "finished": completed,
                "position": 1 if player is self.winner else 2,
            })
        return {
            "room_id": self.id,
            "winner": self.winner.username if self.winner else None,
            "winner_id": self.winner.public_id if self.winner else None,
            "reason": self.finish_reason,
            "players": rows,
        }

    async def disconnect(self, player: Player) -> None:
        async with self._lock:
            if player not in self.players:
                return
            if self.state is GameState.FINISHED:
                opponent = self.opponent_of(player)
                results = None
            else:
                if self._countdown_task and not self._countdown_task.done():
                    self._countdown_task.cancel()
                self.state = GameState.FINISHED
                self.finished_at = time.monotonic()
                self.finish_reason = "opponent_disconnected"
                opponent = self.opponent_of(player)
                self.winner = opponent if opponent.connected else None
                results = self._results()
        await self._send(opponent, "opponent_disconnected", {"username": player.username})
        if opponent.connected and results is not None:
            await self._broadcast("race_finished", results)

    async def notify_departure(self, player: Player) -> None:
        self._require_member(player)
        if self._countdown_task and not self._countdown_task.done():
            self._countdown_task.cancel()
        await self._send(
            self.opponent_of(player),
            "opponent_disconnected",
            {"username": player.username},
        )

    async def begin_rematch(self, player: Player) -> bool:
        async with self._lock:
            self._require_member(player)
            if self.state is not GameState.FINISHED:
                raise ValueError("A rematch is only available after the race.")
            self._rematch_requests.add(player)
            all_requested = all(member in self._rematch_requests for member in self.players)
            if all_requested:
                self.passage = random_passage()
                self.state = GameState.WAITING
                self.started_at = None
                self.finished_at = None
                self.winner = None
                self.finish_reason = None
                self._rematch_requests.clear()
                for member in self.players:
                    member.ready = False
                    member.typed_text = ""
                    member.last_sequence = -1
            requests = len(self._rematch_requests)
            payload = {
                "status": "ready" if all_requested else "waiting",
                "requested_count": 2 if all_requested else requests,
                "player_count": len(self.players),
                "passage": self.passage if all_requested else None,
            }
        await self._broadcast("rematch_status", payload)
        if all_requested:
            await self.send_match_found()
        return all_requested

    async def snapshot(self, player: Player) -> dict[str, Any]:
        async with self._lock:
            self._require_member(player)
            opponent = self.opponent_of(player)
            return {
                **self.match_payload(player),
                "state": self.state.value,
                "started_at": self.started_at,
                "players_progress": [
                    {
                        "username": member.username,
                        "player_id": member.public_id,
                        **self._statistics(member, time.monotonic()),
                        "ready": member.ready,
                    }
                    for member in self.players
                ],
                "opponent_connected": opponent.connected,
                "results": self._results() if self.state is GameState.FINISHED else None,
            }

    async def _broadcast(self, message_type: str, payload: dict[str, Any]) -> None:
        await asyncio.gather(*(self._send(player, message_type, payload) for player in self.players))

    @staticmethod
    async def _send(player: Player, message_type: str, payload: dict[str, Any]) -> None:
        if not player.connected:
            return
        try:
            await player.websocket.send(make_message(message_type, payload))
        except ConnectionClosed:
            logger.debug("Could not send %s to disconnected player", message_type)

    def _require_member(self, player: Player) -> None:
        if player not in self.players:
            raise ValueError("You are not a player in this room.")
