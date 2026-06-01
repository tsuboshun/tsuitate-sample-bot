import tsuitate_bindings as tb
from lambda_bot.strategy import choose_move


def _candidate_moves(sfen, game_kind, promotion_rank, color):
    game = tb.Game(sfen, game_kind, True, promotion_rank, 9, 9, 150)
    return [
        game.action_index_to_move(action_index)
        for action_index in game.legal_action_indices(color)
    ]


def test_choose_move_returns_candidate_for_tsuitate_first_move():
    payload = {
        "type": "your_turn",
        "color": "b",
        "number": 0,
        "ply": 0,
        "deadlineMs": 1000,
        "game": {
            "type": "ついたて",
            "gameKind": 1,
            "promotionRank": 3,
            "drawMoveCount": 150,
            "requiredPlayers": {
                "b": 1,
                "w": 1,
            },
        },
        "positions": {
            "0": {
                "sfen": (
                    "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/" "PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
                ),
                "fouls": {"b": 9, "w": 9},
                "times": {"b": 300, "w": 300},
                "byoyomiActive": {"b": False, "w": False},
            },
        },
    }

    candidates = _candidate_moves(payload["positions"]["0"]["sfen"], 1, 3, "+")

    assert choose_move(payload, tb) in candidates


def test_choose_move_returns_candidate_for_tsuitate55_second_move():
    payload = {
        "type": "your_turn",
        "color": "w",
        "number": 0,
        "ply": 1,
        "deadlineMs": 1000,
        "game": {
            "type": "ついたて5五",
            "gameKind": 1,
            "promotionRank": 1,
            "drawMoveCount": 100,
            "requiredPlayers": {
                "b": 1,
                "w": 1,
            },
        },
        "positions": {
            "0": {
                "sfen": "rbsgk/4p/5/P4/KGSBR b - 1",
                "fouls": {"b": 9, "w": 9},
                "times": {"b": 300, "w": 300},
                "byoyomiActive": {"b": False, "w": False},
            },
            "1": {
                "sfen": "rbsgk/4R/5/P4/KGSB1 w P 2",
                "fouls": {"b": 9, "w": 9},
                "times": {"b": 297, "w": 300},
                "byoyomiActive": {"b": False, "w": False},
                "lastMove": "+1512HI",
                "lastCapture": "P",
                "lastInfo": 3,
            },
        },
    }

    candidates = _candidate_moves(payload["positions"]["1"]["sfen"], 1, 1, "-")

    assert choose_move(payload, tb) in candidates


def test_choose_move_returns_candidate_for_custom_3x4_third_move():
    payload = {
        "type": "your_turn",
        "color": "b",
        "number": 0,
        "ply": 2,
        "deadlineMs": 1000,
        "game": {
            "type": "カスタム",
            "param": "gameKind=2&promotionRank=1",
            "drawMoveCount": 100,
            "requiredPlayers": {
                "b": 1,
                "w": 1,
            },
        },
        "positions": {
            "0": {
                "sfen": "gks/1p1/1P1/SKG b - 1",
                "fouls": {"b": 9, "w": 9},
                "times": {"b": 300, "w": 300},
                "byoyomiActive": {"b": False, "w": False},
            },
            "1": {
                "sfen": "gks/1p1/1PG/SK1 w - 2",
                "fouls": {"b": 9, "w": 9},
                "times": {"b": 297, "w": 300},
                "byoyomiActive": {"b": False, "w": False},
                "lastMove": "+1413KI",
                "lastInfo": 0,
            },
            "2": {
                "sfen": "gks/3/1pG/SK1 b p 3",
                "fouls": {"b": 9, "w": 9},
                "times": {"b": 297, "w": 297},
                "byoyomiActive": {"b": False, "w": False},
                "lastMove": "-2223FU",
                "lastCapture": "P",
                "lastInfo": 3,
            },
        },
    }

    candidates = _candidate_moves(payload["positions"]["2"]["sfen"], 2, 1, "+")

    assert choose_move(payload, tb) in candidates
