const STORAGE_USERNAME = "typeduel.username";
const STORAGE_TOKEN = "typeduel.resumeToken";

export class GameSocket {
  constructor(onMessage, onStatus) {
    this.onMessage = onMessage;
    this.onStatus = onStatus;
    this.socket = null;
    this.retryTimer = null;
    this.heartbeatTimer = null;
    this.retryDelay = 700;
    this.closedByUser = false;
    this.restoring = Boolean(sessionStorage.getItem(STORAGE_TOKEN));
    this.connect();
  }

  connect() {
    if (this.closedByUser) return;
    this.onStatus("Connecting");
    const configured = new URLSearchParams(location.search).get("server");
    const host = location.hostname || "localhost";
    const url = configured || `ws://${host}:8765`;
    this.socket = new WebSocket(url);
    this.socket.addEventListener("open", () => {
      this.retryDelay = 700;
      this.onStatus("Online");
      this.heartbeatTimer = window.setInterval(() => this.send("ping", { sent_at: Date.now() }), 25000);
      const token = sessionStorage.getItem(STORAGE_TOKEN);
      if (token) {
        this.restoring = true;
        this.send("resume", { token });
      } else {
        this.restoreUsername();
      }
    });
    this.socket.addEventListener("message", event => {
      let message;
      try {
        message = JSON.parse(event.data);
      } catch {
        this.onStatus("Offline");
        return;
      }
      if (message.type === "connection_established" && !this.restoring) {
        sessionStorage.setItem(STORAGE_TOKEN, message.payload.resume_token);
      }
      if (message.type === "session_restored") {
        this.restoring = false;
        sessionStorage.setItem(STORAGE_USERNAME, message.payload.username || "");
      }
      if (message.type === "error" && this.restoring && message.payload.code === "invalid_action") {
        this.restoring = false;
        sessionStorage.removeItem(STORAGE_TOKEN);
        this.restoreUsername();
      }
      this.onMessage(message);
    });
    this.socket.addEventListener("close", () => {
      clearInterval(this.heartbeatTimer);
      this.onStatus("Offline");
      this.scheduleReconnect();
    });
    this.socket.addEventListener("error", () => this.onStatus("Offline"));
  }

  restoreUsername() {
    const username = sessionStorage.getItem(STORAGE_USERNAME);
    if (username && this.socket?.readyState === WebSocket.OPEN) {
      this.send("set_username", { username });
    }
  }

  setUsername(username) {
    sessionStorage.setItem(STORAGE_USERNAME, username);
    this.send("set_username", { username });
  }

  send(type, payload = {}) {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return false;
    this.socket.send(JSON.stringify({ type, payload }));
    return true;
  }

  scheduleReconnect() {
    if (this.closedByUser || this.retryTimer) return;
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, this.retryDelay);
    this.retryDelay = Math.min(this.retryDelay * 1.7, 5000);
  }
}
