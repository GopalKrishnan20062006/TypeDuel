import { formatTime } from "./statistics.js";

export class UI {
  constructor() {
    this.screens = [...document.querySelectorAll(".screen")];
    this.toastTimer = null;
    this.toastElement = document.querySelector("#toast");
  }

  show(name) {
    this.screens.forEach(screen => { screen.hidden = screen.id !== `${name}-screen`; });
  }

  connection(status) {
    const element = document.querySelector("#connection-status");
    element.textContent = status;
    element.dataset.status = status.toLowerCase();
  }

  onlineCount(count) {
    document.querySelector("#online-count").textContent =
      Number.isFinite(count) ? `${count} online` : "Online";
  }

  toast(message, error = false) {
    this.toastElement.textContent = message;
    this.toastElement.classList.toggle("error", error);
    this.toastElement.classList.add("visible");
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => this.toastElement.classList.remove("visible"), 3600);
  }

  showResults(data, playerId) {
    const won = data.winner_id
      ? data.winner_id === playerId
      : data.winner === document.querySelector("#self-name").textContent;
    document.querySelector("#result-title").textContent = won ? "You took the win." : "A new champion.";
    document.querySelector("#result-subtitle").textContent = data.reason === "opponent_disconnected"
      ? "Your opponent disconnected. The duel is yours."
      : won ? "Precision and speed. Nicely played." : "Every race is a chance to get faster.";
    document.querySelector("#result-room").textContent = `ROOM ${data.room_id}`;
    const rows = [...(data.players || [])].sort((a, b) => a.position - b.position);
    document.querySelector("#results-rows").replaceChildren(...rows.map((player, index) => {
      const row = document.createElement("div");
      const isYou = player.player_id
        ? player.player_id === playerId
        : player.username === document.querySelector("#self-name").textContent;
      row.className = `result-row${isYou ? "" : " is-opponent"}`;
      const identity = document.createElement("div");
      identity.className = "result-player";
      const medal = document.createElement("span");
      medal.className = "result-medal";
      medal.textContent = index === 0 ? "1" : "2";
      const name = document.createElement("span");
      name.textContent = `${player.username}${isYou ? " (you)" : ""}`;
      identity.append(medal, name);
      const fields = [
        Math.round(player.wpm || 0),
        `${Math.round(player.accuracy ?? 100)}%`,
        formatTime(player.completion_seconds),
        player.position === 1 ? "WINNER" : "2ND",
      ];
      row.append(identity, ...fields.map((value, fieldIndex) => {
        const cell = document.createElement("span");
        cell.textContent = value;
        if (fieldIndex === 3) cell.className = "result-place";
        return cell;
      }));
      return row;
    }));
    this.show("results");
  }
}
