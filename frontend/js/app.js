import { GameView } from "./game.js";
import { UI } from "./ui.js";
import { GameSocket } from "./websocket.js";

const ui = new UI();
let game;
let socket;
let username = sessionStorage.getItem("typeduel.username") || "";
let sequence = 0;
let currentRoomId = null;

const form = document.querySelector("#match-form");
const nameInput = document.querySelector("#username");
const formError = document.querySelector("#form-error");
nameInput.value = username;

function findMatch() {
  if (!username) return;
  if (!socket.send("find_match")) {
    ui.toast("Still connecting to the arena. Try again in a moment.", true);
    return;
  }
  sequence = 0;
  document.querySelector("#find-match").disabled = true;
}

game = new GameView(typedText => {
  sequence += 1;
  socket.send("typing_update", { typed_text: typedText, sequence });
});

function onMessage(message) {
  const payload = message.payload || {};
  switch (message.type) {
    case "connection_established":
      ui.onlineCount(payload.online_players);
      break;
    case "presence_update":
      ui.onlineCount(payload.online_players);
      break;
    case "username_set":
      username = payload.username;
      sessionStorage.setItem("typeduel.username", username);
      document.querySelector("#find-match").disabled = false;
      break;
    case "session_restored":
      username = payload.username || username;
      if (!payload.room_id) {
        currentRoomId = null;
        ui.show("landing");
        ui.toast("Connection restored. Search again to rejoin matchmaking.");
      } else {
        ui.toast("Connection restored.");
      }
      break;
    case "game_snapshot":
      currentRoomId = payload.room_id;
      ui.show("game");
      game.start(payload, username);
      payload.players_progress?.forEach(player => {
        const kind = player.player_id === game.localPlayerId ? "self" : "opponent";
        game.updateProgress(kind, player);
      });
      if (payload.state === "IN_PROGRESS") game.raceStarted(payload.started_at);
      if (payload.state === "FINISHED" && payload.results) ui.showResults(payload.results, game.localPlayerId);
      break;
    case "matchmaking_status":
      if (payload.status === "searching") {
        ui.show("waiting");
        document.querySelector("#find-match").disabled = false;
      } else if (payload.status === "cancelled") {
        ui.show("landing");
        document.querySelector("#find-match").disabled = false;
      }
      break;
    case "match_found":
      currentRoomId = payload.room_id;
      sequence = 0;
      document.querySelector("#rematch-button").disabled = false;
      document.querySelector("#rematch-status").textContent = "";
      ui.show("game");
      game.start(payload, username);
      socket.send("player_ready");
      break;
    case "countdown":
      game.countdown(payload.value, payload.state);
      break;
    case "race_started":
      game.raceStarted(payload.started_at);
      break;
    case "player_progress":
      game.updateProgress("self", payload);
      break;
    case "opponent_progress":
      game.updateProgress("opponent", payload);
      break;
    case "race_finished":
      game.reset();
      document.querySelector("#rematch-button").disabled = false;
      ui.showResults(payload, game.localPlayerId);
      break;
    case "opponent_disconnected":
      document.querySelector("#opponent-live").textContent = "DISCONNECTED";
      document.querySelector("#opponent-live").dataset.state = "disconnected";
      ui.toast(`${payload.username || "Your opponent"} disconnected.`);
      break;
    case "rematch_status":
      document.querySelector("#rematch-status").textContent = payload.status === "waiting"
        ? "Rematch requested — waiting for your opponent."
        : "Rematch accepted. Get ready…";
      break;
    case "error":
      if (message.payload.code === "invalid_username") formError.textContent = payload.message;
      else ui.toast(payload.message || "That action could not be completed.", true);
      document.querySelector("#find-match").disabled = false;
      break;
    case "pong":
      break;
  }
}

socket = new GameSocket(onMessage, status => {
  ui.connection(status);
  if (status === "Offline") ui.toast("Connection lost. Reconnecting…", true);
});

form.addEventListener("submit", event => {
  event.preventDefault();
  formError.textContent = "";
  const value = nameInput.value.trim();
  if (!/^[A-Za-z0-9 _-]{2,18}$/.test(value)) {
    formError.textContent = "Use 2–18 letters, numbers, spaces, _ or -.";
    nameInput.focus();
    return;
  }
  username = value;
  socket.setUsername(username);
  findMatch();
});

document.querySelector("#cancel-match").addEventListener("click", () => {
  socket.send("cancel_matchmaking");
});
document.querySelector("#rematch-button").addEventListener("click", event => {
  event.currentTarget.disabled = true;
  document.querySelector("#rematch-status").textContent = "Requesting rematch…";
  socket.send("request_rematch");
});
document.querySelector("#another-match").addEventListener("click", () => {
  game.reset();
  if (currentRoomId) socket.send("leave_room");
  currentRoomId = null;
  document.querySelector("#rematch-button").disabled = false;
  ui.show("landing");
  findMatch();
});

window.addEventListener("beforeunload", () => game.reset());
