from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
from typing import Any, Protocol


class StrategyError(RuntimeError):
    pass


class NoMoveError(StrategyError):
    pass


class StrategyClient(Protocol):
    def choose_move(self, payload: dict[str, Any]) -> str: ...


class LocalStrategyClient:
    def __init__(self) -> None:
        try:
            import tsuitate_bindings as tb
            from app.lambda_bot.strategy import NoLegalMove, choose_move
        except ModuleNotFoundError as exc:
            raise StrategyError(
                "local mode requires app/lambda_bot and a locally installed "
                "tsuitate_bindings wheel"
            ) from exc
        self._tb = tb
        self._choose_move = choose_move
        self._no_legal_move = NoLegalMove

    def choose_move(self, payload: dict[str, Any]) -> str:
        try:
            return self._choose_move(payload, self._tb)
        except self._no_legal_move as exc:
            raise NoMoveError("strategy found no candidate move") from exc


class LambdaStrategyClient:
    def __init__(
        self,
        endpoint: str,
        webhook_secret: str,
        *,
        bot_id: str | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.endpoint = endpoint
        self.webhook_secret = webhook_secret
        self.bot_id = bot_id
        self.timeout_seconds = timeout_seconds

    def choose_move(self, payload: dict[str, Any]) -> str:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
        timestamp = str(int(time.time()))
        digest = hmac.new(
            self.webhook_secret.encode(),
            timestamp.encode() + b"." + body,
            hashlib.sha256,
        ).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-Amz-Content-Sha256": hashlib.sha256(body).hexdigest(),
            "X-Tsuitate-Timestamp": timestamp,
            "X-Tsuitate-Signature": f"sha256={digest}",
        }
        if self.bot_id:
            headers["X-Tsuitate-Bot-Id"] = self.bot_id
        request = urllib.request.Request(
            self.endpoint, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout_seconds
            ) as response:
                result = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 422:
                raise NoMoveError("Lambda strategy found no candidate move") from exc
            detail = exc.read().decode("utf-8", errors="replace")
            raise StrategyError(
                f"Lambda strategy returned HTTP {exc.code}: {detail}"
            ) from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise StrategyError(f"Lambda strategy request failed: {exc}") from exc

        move = result.get("move") if isinstance(result, dict) else None
        if not isinstance(move, str):
            raise StrategyError("Lambda strategy response does not contain a move")
        return move
