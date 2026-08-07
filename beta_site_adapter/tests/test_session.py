from copy import deepcopy
import unittest

from beta_site_adapter.session import GameSession


def _view():
    return {
        "gameId": "game-1",
        "yourColor": "sente",
        "yourPieces": [
            {"square": "5i", "role": "king"},
            {"square": "7g", "role": "pawn"},
        ],
        "yourHand": {},
        "turn": "sente",
        "moveNumber": 1,
        "clocks": {"senteMs": 300000, "goteMs": 300000},
        "fouls": {"you": 0, "opponent": 0},
        "youInCheck": False,
        "opponentInCheck": False,
        "status": "playing",
    }


class GameSessionTest(unittest.TestCase):
    def test_first_payload_contains_game_and_full_history(self):
        session = GameSession("game-1", "sente")
        session.ingest_initial(_view())

        payload = session.strategy_payload()

        self.assertNotIn("type", payload)
        self.assertNotIn("deadlineMs", payload)
        self.assertNotIn("basePly", payload)
        self.assertEqual(list(payload["positions"]), ["0"])
        self.assertEqual(payload["game"]["param"], "visibility_rule=tsuitate")
        self.assertNotIn("gameKind", payload["game"])

    def test_later_payload_contains_only_positions_after_base_ply(self):
        session = GameSession("game-1", "sente")
        session.ingest_initial(_view())
        first_payload = session.strategy_payload()
        session.mark_strategy_response(first_payload)
        session.record_own_foul("+7776FU", 1)

        payload = session.strategy_payload()

        self.assertEqual(payload["basePly"], 0)
        self.assertEqual(list(payload["positions"]), ["1"])
        self.assertNotIn("game", payload)

    def test_full_history_payload_keeps_game_and_all_positions(self):
        session = GameSession("game-1", "sente")
        session.ingest_initial(_view())
        first_payload = session.strategy_payload(full_history=True)
        session.mark_strategy_response(first_payload)
        session.record_own_foul("+7776FU", 1)
        second_payload = session.strategy_payload(full_history=True)
        session.mark_strategy_response(second_payload)
        session.record_own_foul("+2726FU", 2)

        payload = session.strategy_payload(full_history=True)

        self.assertNotIn("basePly", payload)
        self.assertEqual(list(payload["positions"]), ["0", "1", "2"])
        self.assertEqual(payload["game"]["type"], "ついたて")
        self.assertEqual(payload["positions"]["1"]["lastMove"], "+7776FU")
        self.assertEqual(payload["positions"]["2"]["lastMove"], "+2726FU")

    def test_pending_payload_is_reused_until_strategy_responds(self):
        session = GameSession("game-1", "sente")
        session.ingest_initial(_view())

        first = session.strategy_payload()
        retry = session.strategy_payload()

        self.assertEqual(retry, first)
        self.assertEqual(retry["requestId"], first["requestId"])

    def test_foul_is_added_as_a_synthetic_ply_and_can_retry(self):
        session = GameSession("game-1", "sente")
        session.ingest_initial(_view())
        self.assertTrue(session.should_think())
        self.assertFalse(session.should_think())

        session.record_own_foul("+7776FU", 1)

        payload = session.strategy_payload()
        self.assertEqual(payload["ply"], 1)
        self.assertEqual(payload["positions"]["1"]["lastMove"], "+7776FU")
        self.assertEqual(payload["positions"]["1"]["lastInfo"], 1)
        self.assertEqual(payload["positions"]["1"]["fouls"]["b"], 8)
        self.assertTrue(session.should_think())

    def test_opponent_capture_is_converted_to_a_masked_csa_move(self):
        session = GameSession("game-1", "sente")
        initial = _view()
        initial["turn"] = "gote"
        session.ingest_initial(initial)

        after = deepcopy(initial)
        after["yourPieces"] = [{"square": "5i", "role": "king"}]
        after["turn"] = "sente"
        after["moveNumber"] = 2
        after["youInCheck"] = True
        session.ingest_server_view(after)

        latest = session.strategy_payload()["positions"]["1"]
        self.assertEqual(latest["lastMove"], "-0077ZZ")
        self.assertEqual(latest["lastCapture"], "FU")
        self.assertEqual(latest["lastInfo"], 3)

    def test_accepted_capture_is_derived_from_hand_difference(self):
        session = GameSession("game-1", "sente")
        session.ingest_initial(_view())
        after = deepcopy(_view())
        after["yourPieces"][1]["square"] = "7f"
        after["yourHand"] = {"pawn": 1}
        after["turn"] = "gote"
        after["moveNumber"] = 2

        session.record_own_accepted("+7776FU", after)

        latest = session.strategy_payload()["positions"]["1"]
        self.assertEqual(latest["lastMove"], "+7776FU")
        self.assertEqual(latest["lastCapture"], "FU")

    def test_stale_server_view_does_not_roll_back_or_create_a_false_capture(self):
        session = GameSession("game-1", "sente")
        initial = _view()
        session.ingest_initial(initial)

        after_own_move = deepcopy(initial)
        after_own_move["yourPieces"][1]["square"] = "7f"
        after_own_move["turn"] = "gote"
        after_own_move["moveNumber"] = 2
        session.record_own_accepted("+7776FU", after_own_move)

        session.ingest_server_view(deepcopy(initial))
        session.ingest_server_view(deepcopy(after_own_move))

        payload = session.strategy_payload()
        self.assertEqual(session.latest_view["moveNumber"], 2)
        self.assertEqual(session.synthetic_ply, 1)
        self.assertEqual(list(payload["positions"]), ["0", "1"])
        self.assertNotIn("lastCapture", payload["positions"]["1"])

    def test_reconnect_after_multiple_server_moves_keeps_history_contiguous(self):
        session = GameSession("game-1", "sente")
        initial = _view()
        initial["turn"] = "gote"
        session.ingest_initial(initial)

        recovered = deepcopy(initial)
        recovered["moveNumber"] = 3
        recovered["turn"] = "sente"
        session.ingest_server_view(recovered)

        payload = session.strategy_payload(full_history=True)
        self.assertEqual(session.synthetic_ply, 1)
        self.assertEqual(list(payload["positions"]), ["0", "1"])


if __name__ == "__main__":
    unittest.main()
