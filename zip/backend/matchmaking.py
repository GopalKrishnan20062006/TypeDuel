from __future__ import annotations

from collections import deque

from backend.player import Player


class MatchmakingQueue:
    def __init__(self) -> None:
        self._waiting: deque[Player] = deque()
        self._members: set[Player] = set()

    def add_or_pair(self, player: Player) -> Player | None:
        if player in self._members:
            raise ValueError("You are already searching for a match.")
        while self._waiting:
            opponent = self._waiting.popleft()
            self._members.discard(opponent)
            if opponent.connected:
                return opponent
        self._waiting.append(player)
        self._members.add(player)
        return None

    def remove(self, player: Player) -> bool:
        if player not in self._members:
            return False
        self._members.remove(player)
        self._waiting = deque(member for member in self._waiting if member is not player)
        return True

    def __contains__(self, player: Player) -> bool:
        return player in self._members

    def __len__(self) -> int:
        return len(self._members)
