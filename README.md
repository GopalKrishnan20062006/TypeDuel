# TypeDuel

TypeDuel is a real-time, head-to-head typing race. Two players receive the same passage, start together, and compete to finish it accurately. The Python server owns matchmaking, room state, race timing, progress validation, and final results; the browser is a vanilla JavaScript WebSocket client.

## Features

- Async Python WebSocket server supporting independent simultaneous rooms.
- Username validation, FIFO matchmaking, cancel/search duplicate protection, unique room IDs, and disconnect cleanup.
- A `WAITING → COUNTDOWN → IN_PROGRESS → FINISHED` room lifecycle with synchronized countdown and server-timed race start.
- Server-calculated character progress, WPM, accuracy, completion time, winner, and final standings.
- Sequenced progress updates, bounded JSON message size, native WebSocket heartbeat, app-level ping/pong, and resumable sessions during a short reconnect grace period.
- Responsive dark arena UI with live opponent metrics, character-level feedback, rematches, and results.
- Async unit tests plus simulated WebSocket integration tests.

## Technology

- Python 3.11+
- `asyncio` and `websockets` (asyncio server API)
- HTML5, CSS, ES modules, and the browser's native `WebSocket`
- `pytest` and `pytest-asyncio`

## Architecture

```mermaid
flowchart LR
    BrowserA[Browser player A] <-->|JSON over WebSocket| Server[Async WebSocket server]
    BrowserB[Browser player B] <-->|JSON over WebSocket| Server
    Server --> Protocol[Protocol validation]
    Protocol --> Manager[Game manager]
    Manager --> Queue[Matchmaking queue]
    Manager --> RoomA[Independent room A]
    Manager --> RoomB[Independent room B]
    RoomA --> Passage[Passage selector]
    RoomB --> Passage
```

`backend.server` owns connection lifecycles and protocol dispatch. `GameManager` serializes queue and room-map mutations using a short-lived lock; each `Room` has its own lock, so one race does not block unrelated games. `MatchmakingQueue` pairs the oldest available player. `Player` instances retain their identity across reconnects; a resume token can restore the WebSocket within the configured grace period.

## WebSocket flow

Messages use a consistent envelope: `{"type":"message_name","payload":{...}}`. On connection, the server sends `connection_established` with a resume token. A client sets its name and sends `find_match`; the first player waits, and the next player is paired. Both receive `match_found` with a shared passage and each sends `player_ready`. When both are ready, the room broadcasts countdown ticks followed by `race_started`.

While racing, the client sends sequenced `typing_update` snapshots (not individual key events). The server rejects stale or malformed updates, computes progress and statistics, and broadcasts only the latest accepted progress. Finishing requires the submitted text to equal the entire passage. The first valid completion accepted under the room lock wins. `request_rematch`, `leave_room`, and `cancel_matchmaking` are available after their relevant state transitions. Invalid client messages return an `error` message without terminating the connection.

### Message types

Client messages: `set_username`, `resume`, `find_match`, `cancel_matchmaking`, `player_ready`, `typing_update`, `request_rematch`, `leave_room`, `ping`.

Server messages include: `connection_established`, `presence_update`, `username_set`, `session_restored`, `matchmaking_status`, `match_found`, `countdown`, `race_started`, `player_progress`, `opponent_progress`, `race_finished`, `rematch_status`, `opponent_disconnected`, `game_snapshot`, `error`, `pong`.

## Matchmaking and game-state lifecycle

The queue and room registry are protected by a manager-level asyncio lock, ensuring a player cannot be queued twice or assigned to overlapping rooms. Once paired, room state and progress are independent. Per-room locks protect readiness, accepted update sequences, race completion, and rematch transitions.

```text
WAITING --both ready--> COUNTDOWN --server timer--> IN_PROGRESS --finish/forfeit--> FINISHED
FINISHED --both request rematch--> WAITING
```

Invalid state transitions are rejected and returned as client-facing errors. Leaving removes the room and notifies the other player. A dropped connection gets a short resume window; if it is not resumed, the opponent wins by forfeit and the room remains available for the result/rematch flow.

## Statistics

- **WPM** = `(correct characters / 5) / elapsed minutes`
- **Accuracy** = `(correct characters / total currently typed characters) × 100`

Correct characters are compared position-by-position against the passage. The client sends the current text buffer, so backspacing removes characters from the current progress and accuracy calculation. Progress is based on typed-text length, capped at 100%; completion still requires an exact full-passage match. WPM and accuracy are calculated by the server, never trusted from client-supplied metrics.

## Installation and run

From the project root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m backend.server
```

The WebSocket server listens at `ws://127.0.0.1:8765` by default. In a second terminal, serve the frontend:

```powershell
python -m http.server 8000 --directory frontend
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in two browser windows/tabs, enter different callsigns, and start a match. To configure the backend, set `TYPEDUEL_HOST`, `TYPEDUEL_PORT`, `TYPEDUEL_COUNTDOWN`, and `TYPEDUEL_RECONNECT_GRACE`. The UI connects to the same hostname on port 8765; a different WebSocket endpoint can be passed as `?server=ws://host:port`.

## Tests

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
```

Tests cover matchmaking, independent rooms and unique IDs, duplicate prevention, queue removal, statistics, countdown synchronization, finish and winner logic, rematches, disconnections, stale updates, simultaneous updates, malformed protocol messages, and a full two-client WebSocket race.

## Screenshots

Screenshots can be added here:

- `docs/screenshots/landing.png` — matchmaking entry
- `docs/screenshots/race.png` — live race
- `docs/screenshots/results.png` — final standings

## Future improvements

- Persistent player profiles and long-term leaderboards.
- Regional matchmaking, ranked queues, and spectator mode.
- TLS termination and deployment behind a production reverse proxy.
- Browser automation for visual regression and broader device coverage.

## Project structure

```text
TypeDuel/
├── backend/
│   ├── config.py
│   ├── game_manager.py
│   ├── matchmaking.py
│   ├── player.py
│   ├── protocol.py
│   ├── room.py
│   ├── server.py
│   └── word_generator.py
├── frontend/
│   ├── css/style.css
│   ├── js/
│   │   ├── app.js
│   │   ├── game.js
│   │   ├── statistics.js
│   │   ├── ui.js
│   │   └── websocket.js
│   └── index.html
├── tests/
│   ├── test_game.py
│   ├── test_matchmaking.py
│   └── test_websocket.py
├── requirements.txt
└── README.md
```
