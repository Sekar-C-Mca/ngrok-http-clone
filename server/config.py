"""
server/config.py — Environment-driven configuration using pydantic-settings.
All values can be overridden via environment variables or a .env file.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # The public base domain of this deployment.
    # Used to construct the public URL shown to the client agent.
    # Example: "http-tunnel-server.onrender.com"
    base_domain: str = "localhost:8000"

    # Maximum number of simultaneously connected tunnels.
    max_tunnels: int = 100

    # Seconds to wait for a tunnel client to respond to a forwarded request
    # before returning 504 Gateway Timeout to the caller.
    request_timeout_seconds: float = 30.0

    # Seconds between server-side WebSocket ping frames.
    ping_interval_seconds: float = 20.0

    # Optional shared secret.  When non-empty the client must send this value
    # in the "secret" field of its registration frame.
    # Leave empty ("") to disable authentication (development only).
    tunnel_secret: str = ""

    # Port is managed by Render / uvicorn CLI — exposed here only for reference.
    port: int = 8000


# Module-level singleton — import this from other modules.
settings = Settings()
