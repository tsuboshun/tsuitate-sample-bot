import unittest

from beta_site_adapter.move_codec import csa_to_usi, usi_to_csa
from beta_site_adapter.view_codec import player_view_to_sfen, remaining_fouls


def _view(color="sente"):
    return {
        "gameId": "game-1",
        "yourColor": color,
        "yourPieces": [
            {"square": "5i" if color == "sente" else "5a", "role": "king"},
            {"square": "7g" if color == "sente" else "3c", "role": "pawn"},
            {"square": "8h" if color == "sente" else "2b", "role": "bishop"},
        ],
        "yourHand": {"pawn": 2, "rook": 1},
        "turn": color,
        "moveNumber": 12,
        "clocks": {"senteMs": 299000, "goteMs": 298000},
        "fouls": {"you": 2, "opponent": 3},
        "youInCheck": False,
        "opponentInCheck": False,
        "status": "playing",
    }


class CodecTest(unittest.TestCase):
    def test_move_codec_for_move_promotion_and_drop(self):
        view = _view()
        self.assertEqual(usi_to_csa("7g7f", view), "+7776FU")
        self.assertEqual(usi_to_csa("8h2b+", view), "+8822UM")
        self.assertEqual(usi_to_csa("P*5e", view), "+0055FU")
        self.assertEqual(csa_to_usi("+7776FU", view), "7g7f")
        self.assertEqual(csa_to_usi("+8822UM", view), "8h2b+")
        self.assertEqual(csa_to_usi("+0055FU", view), "P*5e")

    def test_view_codec_builds_masked_sfen_and_remaining_fouls(self):
        view = _view()
        self.assertEqual(
            player_view_to_sfen(view),
            "9/9/9/9/9/9/2P6/1B7/4K4 b R2P 12",
        )
        self.assertEqual(remaining_fouls(view), (7, 6))

    def test_gote_view_uses_lowercase_sfen_and_reverses_fouls(self):
        view = _view("gote")
        self.assertEqual(
            player_view_to_sfen(view),
            "4k4/7b1/6p2/9/9/9/9/9/9 w r2p 12",
        )
        self.assertEqual(remaining_fouls(view), (6, 7))


if __name__ == "__main__":
    unittest.main()
