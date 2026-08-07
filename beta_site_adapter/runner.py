from __future__ import annotations

import json
import logging
import queue
import threading
from typing import Any

from .config import Config
from .move_codec import csa_to_usi, usi_to_csa
from .session import GameSession
from .strategy_client import (
    LambdaStrategyClient,
    LocalStrategyClient,
    NoMoveError,
    StrategyClient,
    StrategyError,
)

LOG = logging.getLogger("beta_site_adapter")
REJOIN_DELAY_SECONDS = 20.0


class BetaSiteAdapter:
    def __init__(self, config: Config, strategy: StrategyClient) -> None:
        try:
            import socketio
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "python-socketio is required; install beta_site_adapter/requirements.txt"
            ) from exc

        self.config = config
        self.strategy = strategy
        self.socket = socketio.Client(reconnection=True)
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.session: GameSession | None = None
        self.pending_uncertain_move: tuple[str, int, int] | None = None
        self._rejoin_timer: threading.Timer | None = None
        self._rejoin_generation = 0
        self._worker = threading.Thread(target=self._run_events, daemon=True)
        self._register_handlers()

    def run(self) -> None:
        self._worker.start()
        self.socket.connect(
            self.config.site_url,
            auth={"token": self.config.bot_token},
            transports=["websocket"],
        )
        LOG.info("connected to %s", self.config.site_url)
        self.socket.wait()

    def _register_handlers(self) -> None:
        @self.socket.event
        def connect() -> None:
            self.events.put(("connect", None))

        @self.socket.event
        def connect_error(data: Any) -> None:
            LOG.error("connection failed: %s", data)

        @self.socket.event
        def disconnect(reason: Any = None) -> None:
            LOG.warning("disconnected: %s", reason)

        @self.socket.on("match:found")
        def match_found(data: Any) -> None:
            self.events.put(("match_found", data))

        @self.socket.on("game:state")
        def game_state(data: Any) -> None:
            self.events.put(("state", data))

        @self.socket.on("game:opponentMoved")
        def opponent_moved(data: Any) -> None:
            self.events.put(("sync", data))

        @self.socket.on("game:foul")
        def game_foul(data: Any) -> None:
            self.events.put(("sync", data))

        @self.socket.on("game:end")
        def game_end(data: Any) -> None:
            self.events.put(("end", data))

    def _run_events(self) -> None:
        while True:
            event, data = self.events.get()
            try:
                self._handle_event(event, data)
            except Exception:
                LOG.exception("failed to handle %s", event)

    def _handle_event(self, event: str, data: Any) -> None:
        if event == "connect":
            if self.session:
                if self.pending_uncertain_move:
                    self._recover_uncertain_move(*self.pending_uncertain_move)
                else:
                    self._sync()
                self._maybe_think()
            elif self._rejoin_timer is None:
                self._join_queue()
            return

        if event == "match_found":
            if not isinstance(data, dict):
                return
            game_id = data.get("gameId")
            color = data.get("yourColor")
            if not isinstance(game_id, str) or color not in {"sente", "gote"}:
                LOG.error("invalid match:found payload: %r", data)
                return
            if self.session:
                if game_id != self.session.game_id:
                    LOG.warning(
                        "ignoring match for %s while game %s is active",
                        game_id,
                        self.session.game_id,
                    )
                return
            self._cancel_rejoin()
            self.session = GameSession(game_id, color)
            self.pending_uncertain_move = None
            LOG.info("match found: game=%s color=%s", game_id, color)
            self._sync()
            self._maybe_think()
            return

        if event == "state" and isinstance(data, dict):
            if self.session and data.get("gameId") == self.session.game_id:
                self.session.ingest_server_view(data)
                self._maybe_think()
            return

        if event == "sync":
            if not self.session:
                return
            event_game_id = data.get("gameId") if isinstance(data, dict) else None
            if event_game_id is not None and event_game_id != self.session.game_id:
                return
            if self.pending_uncertain_move:
                self._recover_uncertain_move(*self.pending_uncertain_move)
            else:
                self._sync()
            self._maybe_think()
            return

        if event == "end":
            if not self.session:
                return
            event_game_id = data.get("gameId") if isinstance(data, dict) else None
            if event_game_id is not None and event_game_id != self.session.game_id:
                return
            LOG.info("game ended: %s", self.session.game_id)
            self.session = None
            self.pending_uncertain_move = None
            self._schedule_rejoin()
            return

        if event == "join":
            if data != self._rejoin_generation:
                return
            self._rejoin_timer = None
            if self.session is None and self.socket.connected:
                self._join_queue()

    def _cancel_rejoin(self) -> None:
        self._rejoin_generation += 1
        if self._rejoin_timer is not None:
            self._rejoin_timer.cancel()
            self._rejoin_timer = None

    def _schedule_rejoin(self) -> None:
        self._cancel_rejoin()
        generation = self._rejoin_generation
        self._rejoin_timer = threading.Timer(
            REJOIN_DELAY_SECONDS,
            lambda: self.events.put(("join", generation)),
        )
        self._rejoin_timer.start()

    def _join_queue(self) -> None:
        ack = self.socket.call("queue:join", timeout=10)
        if isinstance(ack, dict) and not ack.get("ok"):
            LOG.error("queue:join rejected: %s", ack.get("error"))
        else:
            LOG.info("waiting for a match")

    def _sync(self) -> dict[str, Any] | None:
        if not self.session or not self.socket.connected:
            return None
        try:
            ack = self.socket.call(
                "game:sync", {"gameId": self.session.game_id}, timeout=10
            )
        except Exception as exc:
            LOG.warning(
                "game synchronization deferred after %s",
                type(exc).__name__,
            )
            return None
        view = ack.get("state") if isinstance(ack, dict) else None
        if isinstance(view, dict):
            self.session.ingest_server_view(view)
            return view
        if view is None:
            LOG.warning("active game was not found during sync")
        return None

    def _maybe_think(self) -> None:
        session = self.session
        if not session or not session.should_think() or not session.latest_view:
            return

        before = session.latest_view
        payload = session.strategy_payload(
            full_history=self.config.strategy_mode == "local"
        )
        LOG.info(
            "bot input: %s",
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
        )
        try:
            csa_move = self.strategy.choose_move(payload)
            usi_move = csa_to_usi(csa_move, before)
            session.mark_strategy_response(payload)
        except NoMoveError:
            LOG.warning("no candidate move; resigning")
            self.socket.emit("game:resign", {"gameId": session.game_id})
            return
        except (StrategyError, ValueError):
            LOG.exception("strategy failed")
            return

        LOG.info("trying move %s (%s)", usi_move, csa_move)
        before_move_number = int(before.get("moveNumber", 1))
        before_foul_count = int((before.get("fouls") or {}).get("you", 0))
        self.pending_uncertain_move = (
            csa_move,
            before_move_number,
            before_foul_count,
        )
        try:
            ack = self.socket.call(
                "game:move",
                {"gameId": session.game_id, "usi": usi_move},
                timeout=self.config.strategy_timeout_seconds,
            )
        except Exception:
            LOG.exception("move acknowledgement failed; synchronizing")
            if self.socket.connected:
                self._recover_uncertain_move(*self.pending_uncertain_move)
            return

        if isinstance(ack, dict) and ack.get("ok") is True:
            view = self._sync_raw()
            if view is not None and self.session is session:
                session.record_own_accepted(csa_move, view)
                self.pending_uncertain_move = None
            return

        self.pending_uncertain_move = None
        if isinstance(ack, dict) and ack.get("reason") == "foul":
            session.record_own_foul(
                csa_move, int(ack.get("foulCount", before_foul_count + 1))
            )
            LOG.info("move was a foul; choosing another move")
            self._maybe_think()
            return

        LOG.error("game:move rejected: %r", ack)
        self._sync()

    def _sync_raw(self) -> dict[str, Any] | None:
        if not self.session or not self.socket.connected:
            return None
        try:
            ack = self.socket.call(
                "game:sync", {"gameId": self.session.game_id}, timeout=10
            )
        except Exception as exc:
            LOG.warning(
                "game synchronization deferred after %s",
                type(exc).__name__,
            )
            return None
        view = ack.get("state") if isinstance(ack, dict) else None
        return view if isinstance(view, dict) else None

    def _recover_uncertain_move(
        self, csa_move: str, old_move_number: int, old_foul_count: int
    ) -> None:
        session = self.session
        if not session:
            return
        view = self._sync_raw()
        if view is None:
            return
        new_move_number = int(view.get("moveNumber", 1))
        new_foul_count = int((view.get("fouls") or {}).get("you", 0))
        if new_move_number > old_move_number:
            session.record_own_accepted(csa_move, view)
        elif new_foul_count > old_foul_count:
            session.record_own_foul(csa_move, new_foul_count)
        else:
            session.ingest_server_view(view)
            session.last_thought_marker = None
        self.pending_uncertain_move = None


def _strategy(config: Config) -> StrategyClient:
    if config.strategy_mode == "local":
        return LocalStrategyClient()
    assert config.lambda_endpoint is not None
    assert config.lambda_webhook_secret is not None
    return LambdaStrategyClient(
        config.lambda_endpoint,
        config.lambda_webhook_secret,
        bot_id=config.lambda_bot_id,
        timeout_seconds=config.strategy_timeout_seconds,
    )


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = Config.from_env()
    BetaSiteAdapter(config, _strategy(config)).run()
