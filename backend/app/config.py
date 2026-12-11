"""Runtime settings read from environment variables (see .env.example)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv(
        "DATABASE_URL", "postgresql+psycopg://controllab:controllab@localhost:5432/controllab"))
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY", "dev-only-change-me"))
    token_ttl_hours: int = field(default_factory=lambda: int(os.getenv("TOKEN_TTL_HOURS", "12")))
    admin_username: str = field(default_factory=lambda: os.getenv("ADMIN_USERNAME", "admin"))
    admin_password: str = field(default_factory=lambda: os.getenv("ADMIN_PASSWORD", "admin123"))
    ci_api_token: str = field(default_factory=lambda: os.getenv("CI_API_TOKEN", ""))
    cors_origins: list[str] = field(default_factory=lambda: [o.strip() for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://localhost:8080").split(",") if o.strip()])

    # execution: "worker" (separate process polls the DB) or "inline" (FastAPI background task)
    execution_mode: str = field(default_factory=lambda: os.getenv("EXECUTION_MODE", "worker"))
    max_requests_per_run: int = field(default_factory=lambda: int(os.getenv("MAX_REQUESTS_PER_RUN", "500")))
    max_concurrency: int = field(default_factory=lambda: int(os.getenv("MAX_CONCURRENCY", "8")))
    default_timeout_s: float = field(default_factory=lambda: float(os.getenv("DEFAULT_TIMEOUT_S", "30")))
    redact_stored_outputs: bool = field(default_factory=lambda: _bool("REDACT_STORED_OUTPUTS", True))
    default_pricing: dict = field(default_factory=lambda: json.loads(os.getenv(
        "DEFAULT_PRICING", '{"input_per_1m": 0.15, "output_per_1m": 0.60}')))

    # optional LLM judge (OpenAI-compatible endpoint)
    judge_base_url: str = field(default_factory=lambda: os.getenv("JUDGE_BASE_URL", "https://api.openai.com/v1"))
    judge_api_key: str = field(default_factory=lambda: os.getenv("JUDGE_API_KEY", ""))
    judge_model: str = field(default_factory=lambda: os.getenv("JUDGE_MODEL", "gpt-4o-mini"))

    @property
    def judge_configured(self) -> bool:
        return bool(self.judge_api_key)


settings = Settings()
