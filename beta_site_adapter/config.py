from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    bot_token: str
    strategy_mode: str
    site_url: str = "https://beta.tsuitate.info"
    lambda_endpoint: str | None = None
    lambda_webhook_secret: str | None = None
    lambda_bot_id: str | None = None
    strategy_timeout_seconds: float = 10.0

    @classmethod
    def from_env(cls) -> "Config":
        token = os.environ.get("TSUITATE_BOT_TOKEN", "").strip()
        if not token:
            raise ConfigurationError("TSUITATE_BOT_TOKEN is required")

        mode = os.environ.get("TSUITATE_STRATEGY_MODE", "local").strip().lower()
        if mode not in {"local", "lambda"}:
            raise ConfigurationError(
                "TSUITATE_STRATEGY_MODE must be 'local' or 'lambda'"
            )

        endpoint = os.environ.get("TSUITATE_LAMBDA_ENDPOINT", "").strip() or None
        secret = os.environ.get("TSUITATE_LAMBDA_WEBHOOK_SECRET", "").strip() or None
        bot_id = os.environ.get("TSUITATE_LAMBDA_BOT_ID", "").strip() or None
        if mode == "lambda" and (not endpoint or not secret or not bot_id):
            raise ConfigurationError(
                "lambda mode requires TSUITATE_LAMBDA_ENDPOINT and "
                "TSUITATE_LAMBDA_WEBHOOK_SECRET and TSUITATE_LAMBDA_BOT_ID"
            )

        try:
            timeout = float(os.environ.get("TSUITATE_STRATEGY_TIMEOUT_SECONDS", "10"))
        except ValueError as exc:
            raise ConfigurationError(
                "TSUITATE_STRATEGY_TIMEOUT_SECONDS must be numeric"
            ) from exc
        if timeout <= 0:
            raise ConfigurationError(
                "TSUITATE_STRATEGY_TIMEOUT_SECONDS must be positive"
            )

        return cls(
            bot_token=token,
            strategy_mode=mode,
            site_url=os.environ.get(
                "TSUITATE_URL", "https://beta.tsuitate.info"
            ).rstrip("/"),
            lambda_endpoint=endpoint,
            lambda_webhook_secret=secret,
            lambda_bot_id=bot_id,
            strategy_timeout_seconds=timeout,
        )
