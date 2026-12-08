from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    host: str = os.getenv("TYPEDUEL_HOST", "127.0.0.1")
    port: int = int(os.getenv("TYPEDUEL_PORT", "8765"))
    countdown_seconds: float = float(os.getenv("TYPEDUEL_COUNTDOWN", "3"))
    reconnect_grace_seconds: float = float(os.getenv("TYPEDUEL_RECONNECT_GRACE", "10"))
    max_message_bytes: int = int(os.getenv("TYPEDUEL_MAX_MESSAGE_BYTES", "16384"))


settings = Settings()
