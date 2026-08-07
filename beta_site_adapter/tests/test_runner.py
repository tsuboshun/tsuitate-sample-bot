import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from beta_site_adapter.runner import BetaSiteAdapter, REJOIN_DELAY_SECONDS
from beta_site_adapter.session import GameSession


class _Session:
    game_id = "game-1"
    latest_view = {
        "moveNumber": 1,
        "fouls": {"you": 0},
    }

    def __init__(self, payload):
        self.payload = payload
        self.marked_payload = None
        self.full_history = None

    def should_think(self):
        return True

    def strategy_payload(self, *, full_history=False):
        self.full_history = full_history
        return self.payload

    def mark_strategy_response(self, payload):
        self.marked_payload = payload


class _Strategy:
    def __init__(self):
        self.received = None

    def choose_move(self, payload):
        self.received = payload
        return "+7776FU"


class _Socket:
    connected = False

    def call(self, *_args, **_kwargs):
        return {"ok": False}


class BetaSiteAdapterTest(unittest.TestCase):
    @patch("beta_site_adapter.runner.threading.Timer")
    def test_delayed_end_from_previous_game_does_not_clear_active_session(
        self, timer
    ):
        adapter = self._adapter(GameSession("game-2", "sente"))

        adapter._handle_event("end", {"gameId": "game-1"})

        self.assertEqual(adapter.session.game_id, "game-2")
        timer.assert_not_called()

    @patch("beta_site_adapter.runner.threading.Timer")
    def test_matching_end_clears_session_and_schedules_one_rejoin(self, timer):
        adapter = self._adapter(GameSession("game-2", "sente"))

        adapter._handle_event("end", {"gameId": "game-2"})

        self.assertIsNone(adapter.session)
        timer.assert_called_once()
        self.assertEqual(timer.call_args.args[0], REJOIN_DELAY_SECONDS)
        timer.return_value.start.assert_called_once_with()

    @patch("beta_site_adapter.runner.threading.Timer")
    def test_end_without_game_id_schedules_rejoin_for_active_game(self, timer):
        adapter = self._adapter(GameSession("game-2", "sente"))

        adapter._handle_event("end", {})

        self.assertIsNone(adapter.session)
        timer.assert_called_once()
        timer.return_value.start.assert_called_once_with()

    @patch("beta_site_adapter.runner.threading.Timer")
    def test_only_latest_rejoin_timer_generation_can_join_queue(self, timer):
        first_timer = MagicMock()
        second_timer = MagicMock()
        timer.side_effect = [first_timer, second_timer]
        adapter = self._adapter(None)
        adapter._join_queue = MagicMock()

        adapter._schedule_rejoin()
        adapter._schedule_rejoin()
        adapter._handle_event("join", 1)

        first_timer.cancel.assert_called_once_with()
        adapter._join_queue.assert_not_called()

        adapter._handle_event("join", 2)
        adapter._join_queue.assert_called_once_with()

    def test_delayed_sync_from_previous_game_is_ignored(self):
        adapter = self._adapter(GameSession("game-2", "sente"))
        adapter._sync = MagicMock()
        adapter._maybe_think = MagicMock()

        adapter._handle_event("sync", {"gameId": "game-1"})

        adapter._sync.assert_not_called()
        adapter._maybe_think.assert_not_called()

    def test_sync_without_game_id_updates_active_game(self):
        adapter = self._adapter(GameSession("game-2", "gote"))
        adapter._sync = MagicMock()
        adapter._maybe_think = MagicMock()

        adapter._handle_event("sync", {})

        adapter._sync.assert_called_once_with()
        adapter._maybe_think.assert_called_once_with()

    def test_sync_recovers_an_uncertain_move_before_normal_sync(self):
        adapter = self._adapter(GameSession("game-2", "gote"))
        adapter.pending_uncertain_move = ("-3334FU", 4, 1)
        adapter._recover_uncertain_move = MagicMock()
        adapter._sync = MagicMock()
        adapter._maybe_think = MagicMock()

        adapter._handle_event("sync", {"gameId": "game-2"})

        adapter._recover_uncertain_move.assert_called_once_with("-3334FU", 4, 1)
        adapter._sync.assert_not_called()
        adapter._maybe_think.assert_called_once_with()

    def test_transport_failure_during_sync_is_deferred(self):
        adapter = self._adapter(GameSession("game-2", "gote"))
        adapter.socket = MagicMock(connected=True)
        adapter.socket.call.side_effect = TimeoutError("disconnected")

        with self.assertLogs("beta_site_adapter", level="WARNING") as logs:
            view = adapter._sync()

        self.assertIsNone(view)
        self.assertIn(
            "game synchronization deferred after TimeoutError",
            logs.output[0],
        )

    def test_new_match_does_not_overwrite_active_session(self):
        adapter = self._adapter(GameSession("game-2", "sente"))

        with self.assertLogs("beta_site_adapter", level="WARNING"):
            adapter._handle_event(
                "match_found",
                {"gameId": "game-3", "yourColor": "gote"},
            )

        self.assertEqual(adapter.session.game_id, "game-2")

    @patch("beta_site_adapter.runner.csa_to_usi", return_value="7g7f")
    def test_writes_game_metadata_then_numerically_sorted_positions(
        self, _csa_to_usi
    ):
        payload = {
            "requestId": "request-1",
            "gameId": "game-1",
            "color": "b",
            "number": 0,
            "game": {"type": "ついたて"},
            "positions": {
                "10": {"sfen": "ten"},
                "2": {"sfen": "two"},
                "1": {"sfen": "one"},
            },
        }
        strategy = _Strategy()
        adapter = object.__new__(BetaSiteAdapter)
        adapter.config = SimpleNamespace(
            strategy_timeout_seconds=10,
            strategy_mode="local",
        )
        adapter.strategy = strategy
        adapter.socket = _Socket()
        adapter.session = _Session(payload)
        adapter.pending_uncertain_move = None
        adapter._initialized_log_games = set()
        adapter._last_logged_position_ply = {}

        with tempfile.TemporaryDirectory() as temp_dir, patch(
            "beta_site_adapter.runner.BOT_INPUT_LOG_DIR", Path(temp_dir)
        ):
            adapter._maybe_think()
            adapter._write_bot_input(
                {
                    **payload,
                    "positions": {
                        **payload["positions"],
                        "11": {"sfen": "eleven"},
                    },
                }
            )
            lines = (Path(temp_dir) / "game-1.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()

        self.assertEqual(
            json.loads(lines[0]),
            {
                "gameId": "game-1",
                "color": "b",
                "number": 0,
                "game": {"type": "ついたて"},
            },
        )
        self.assertLess(lines[1].index('"1"'), lines[1].index('"2"'))
        self.assertLess(lines[1].index('"2"'), lines[1].index('"10"'))
        self.assertEqual(set(json.loads(lines[1])), {"positions"})
        self.assertEqual(
            json.loads(lines[2]), {"positions": {"11": {"sfen": "eleven"}}}
        )
        self.assertIs(strategy.received, payload)
        self.assertIs(adapter.session.marked_payload, payload)
        self.assertTrue(adapter.session.full_history)

    def test_shutdown_without_active_game_completes_immediately(self):
        adapter = self._adapter(None)

        adapter._handle_event("shutdown", None)

        self.assertTrue(adapter._shutdown_requested)
        self.assertTrue(adapter._shutdown_complete.is_set())
        adapter.socket.disconnect.assert_called_once_with()

    @patch("beta_site_adapter.runner.threading.Timer")
    def test_shutdown_during_game_waits_for_matching_game_end(self, timer):
        adapter = self._adapter(GameSession("game-2", "sente"))

        adapter._request_shutdown()
        self.assertFalse(adapter._shutdown_complete.is_set())

        adapter._handle_event("end", {"gameId": "game-2"})

        self.assertTrue(adapter._shutdown_complete.is_set())
        self.assertIsNone(adapter.session)
        adapter.socket.disconnect.assert_called_once_with()
        timer.assert_not_called()

    def test_shutdown_during_game_keeps_thinking_after_opponent_event(self):
        adapter = self._adapter(GameSession("game-2", "sente"))
        adapter.pending_uncertain_move = ("+7776FU", 1, 0)
        adapter._recover_uncertain_move = MagicMock()
        adapter._maybe_think = MagicMock()

        adapter._request_shutdown()
        adapter._handle_event("sync", {"gameId": "game-2"})

        adapter._recover_uncertain_move.assert_called_once_with("+7776FU", 1, 0)
        adapter._maybe_think.assert_called_once_with()
        self.assertFalse(adapter._shutdown_complete.is_set())

    @patch("beta_site_adapter.runner.csa_to_usi", return_value="7g7f")
    def test_successful_move_keeps_recovery_data_when_followup_sync_fails(
        self, _csa_to_usi
    ):
        payload = {"requestId": "request-1", "gameId": "game-1"}
        adapter = object.__new__(BetaSiteAdapter)
        adapter.config = SimpleNamespace(
            strategy_timeout_seconds=10,
            strategy_mode="local",
        )
        adapter.strategy = _Strategy()
        adapter.socket = MagicMock(connected=True)
        adapter.socket.call.side_effect = [
            {"ok": True},
            TimeoutError("disconnected"),
        ]
        adapter.session = _Session(payload)
        adapter.pending_uncertain_move = None
        adapter._initialized_log_games = set()
        adapter._last_logged_position_ply = {}

        with tempfile.TemporaryDirectory() as temp_dir, patch(
            "beta_site_adapter.runner.BOT_INPUT_LOG_DIR", Path(temp_dir)
        ), self.assertLogs("beta_site_adapter", level="WARNING") as logs:
            adapter._maybe_think()

        self.assertEqual(adapter.pending_uncertain_move, ("+7776FU", 1, 0))
        self.assertIn(
            "game synchronization deferred after TimeoutError",
            logs.output[0],
        )

    @staticmethod
    def _adapter(session):
        adapter = object.__new__(BetaSiteAdapter)
        adapter.session = session
        adapter.pending_uncertain_move = None
        adapter._rejoin_timer = None
        adapter._rejoin_generation = 0
        adapter._shutdown_requested = False
        adapter._shutdown_complete = threading.Event()
        adapter._initialized_log_games = set()
        adapter._last_logged_position_ply = {}
        adapter.events = MagicMock()
        adapter.socket = SimpleNamespace(connected=True, disconnect=MagicMock())
        return adapter


if __name__ == "__main__":
    unittest.main()
