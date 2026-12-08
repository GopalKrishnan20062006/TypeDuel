import { formatTime, setProgress } from "./statistics.js";

export class GameView {
  constructor(onTyping) {
    this.onTyping = onTyping;
    this.passage = "";
    this.localName = "";
    this.localPlayerId = "";
    this.opponentName = "";
    this.typingTimer = null;
    this.startedAt = null;
    this.clockTimer = null;
    this.elements = {
      input: document.querySelector("#typing-input"),
      passage: document.querySelector("#passage-text"),
      progress: document.querySelector("#passage-progress"),
      overlay: document.querySelector("#countdown-overlay"),
      countdown: document.querySelector("#countdown-value"),
      hint: document.querySelector("#typing-hint"),
    };
    this.elements.input.addEventListener("input", () => this.handleInput());
  }

  start(payload, username) {
    this.stopClock();
    this.passage = payload.passage;
    this.localName = username;
    const self = payload.players.find(player => player.is_you);
    const opponent = payload.players.find(player => !player.is_you);
    this.localName = self?.username || username;
    this.localPlayerId = self?.player_id || "";
    this.opponentName = opponent?.username || "Opponent";
    document.querySelector("#room-id").textContent = payload.room_id;
    document.querySelector("#self-name").textContent = this.localName;
    document.querySelector("#opponent-name").textContent = this.opponentName;
    document.querySelector("#self-avatar").textContent = this.localName.slice(0, 1).toUpperCase();
    document.querySelector("#opponent-avatar").textContent = this.opponentName.slice(0, 1).toUpperCase();
    this.elements.input.value = "";
    this.elements.input.maxLength = this.passage.length + 32;
    this.elements.input.disabled = true;
    this.elements.hint.textContent = "Waiting for both players to be ready…";
    this.elements.progress.textContent = `0 / ${this.passage.length}`;
    this.renderPassage("");
    this.setRacer("self", {});
    this.setRacer("opponent", {});
    document.querySelector("#self-live").textContent = "READY";
    document.querySelector("#opponent-live").textContent = "READY";
    this.countdown(null);
  }

  countdown(value, state) {
    const overlay = this.elements.overlay;
    if (state === "waiting") {
      overlay.hidden = true;
      this.elements.input.disabled = true;
      this.elements.hint.textContent = `Waiting for the other player (${value?.ready_count || 1}/2 ready)…`;
      return;
    }
    if (value === null || value === undefined) {
      overlay.hidden = true;
      return;
    }
    overlay.hidden = false;
    this.elements.countdown.textContent = String(value);
    this.elements.countdown.style.animation = "none";
    requestAnimationFrame(() => { this.elements.countdown.style.animation = ""; });
    this.elements.hint.textContent = "Get ready…";
  }

  raceStarted(startedAt) {
    this.elements.overlay.hidden = true;
    this.elements.input.disabled = false;
    this.elements.input.placeholder = "Start typing here…";
    this.elements.hint.textContent = "Every character counts. Finish the passage to win.";
    this.elements.input.focus();
    this.startedAt = Date.now();
    this.stopClock();
    this.clockTimer = window.setInterval(() => {
      document.querySelector("#race-clock").textContent = formatTime((Date.now() - this.startedAt) / 1000);
    }, 250);
    document.querySelector("#race-clock").textContent = "00:00";
    void startedAt;
  }

  handleInput() {
    const value = this.elements.input.value;
    this.renderPassage(value);
    this.elements.progress.textContent = `${Math.min(value.length, this.passage.length)} / ${this.passage.length}`;
    if (this.typingTimer) clearTimeout(this.typingTimer);
    this.typingTimer = window.setTimeout(() => this.onTyping(value), 80);
  }

  renderPassage(value) {
    const fragment = document.createDocumentFragment();
    for (let index = 0; index < this.passage.length; index += 1) {
      const character = this.passage[index];
      const span = document.createElement("span");
      span.textContent = character;
      if (index < value.length) {
        span.className = value[index] === character ? "correct" : "incorrect";
      } else if (index === value.length) {
        span.className = "next";
      }
      fragment.append(span);
    }
    this.elements.passage.replaceChildren(fragment);
  }

  updateProgress(kind, data) {
    this.setRacer(kind, data);
    if (kind === "self") {
      setProgress(document.querySelector("#self-progress"), data.progress);
      if (data.finished) {
        document.querySelector("#self-live").textContent = "FINISHED";
        this.elements.input.disabled = true;
      }
    } else {
      setProgress(document.querySelector("#opponent-progress"), data.progress);
      if (data.finished) document.querySelector("#opponent-live").textContent = "FINISHED";
    }
  }

  setRacer(kind, data) {
    document.querySelector(`#${kind}-wpm`).textContent = Math.round(data.wpm || 0);
    const accuracy = document.querySelector(`#${kind}-accuracy`);
    const percent = document.createElement("span");
    percent.textContent = "%";
    accuracy.replaceChildren(String(Math.round(data.accuracy ?? 100)), percent);
    setProgress(document.querySelector(`#${kind}-progress`), data.progress);
  }

  stopClock() {
    if (this.clockTimer) clearInterval(this.clockTimer);
    this.clockTimer = null;
  }

  reset() {
    this.stopClock();
    if (this.typingTimer) clearTimeout(this.typingTimer);
    this.typingTimer = null;
    this.elements.input.disabled = true;
  }
}
