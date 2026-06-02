import time

import tsuitate_bindings as tb
from lambda_bot.strategy import choose_move


def _candidate_moves(
    sfen,
    game_kind,
    promotion_rank,
    color,
    b_fouls=9,
    w_fouls=9,
    draw_move_count=150,
    last_info=None,
):
    args = (sfen, game_kind, True, promotion_rank, b_fouls, w_fouls, draw_move_count)
    if last_info is not None:
        try:
            game = tb.Game(*args, last_info)
        except TypeError:
            game = tb.Game(*args)
    else:
        game = tb.Game(*args)
    return [
        game.action_index_to_move(action_index)
        for action_index in game.legal_action_indices(color)
    ]


def _tsuitate_positions_for_moves(moves):
    game = tb.Game(
        "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1",
        1,
        True,
        3,
        9,
        9,
        150,
    )
    positions = {
        "0": {
            "sfen": game.sfen,
            "fouls": {"b": game.fouls[0], "w": game.fouls[1]},
        },
    }

    for ply, move in enumerate(moves, start=1):
        assert game.make_move(move)
        position = {
            "sfen": game.sfen,
            "fouls": {"b": game.fouls[0], "w": game.fouls[1]},
            "lastMove": move,
            "lastInfo": game.last_info,
        }
        if game.last_capture is not None:
            position["lastCapture"] = game.last_capture
        positions[str(ply)] = position

    return positions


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


def test_choose_move_for_long_tsuitate_position_finishes_within_5_seconds(capsys):
    moves = (
        "+5948OU",
        "-3132GI",
        "+7776FU",
        "-1314FU",
        "+4746FU",
        "-2213KA",
        "+4847OU",
        "-8252HI",
        "+8786FU",
        "-6364FU",
        "+4736OU",
        "-5162OU",
        "+2858HI",
        "-7374FU",
        "+2726FU",
        "-7172GI",
        "+4938KI",
        "-9394FU",
        "+2625FU",
        "-5354FU",
        "+4645FU",
        "-4344FU",
        "+5756FU",
        "-3334FU",
        "+3627OU",
        "-1335KA",
        "+4544FU",
        "-4142KI",
        "+5655FU",
        "-6253OU",
        "+8977KE",
        "-5455FU",
        "+4443TO",
        "-3243GI",
        "+0054FU",
        "-4354GI",
        "+7765KE",
        "-5445GI",
        "-6465FU",
        "+8855KA",
        "-5455GI",
        "+5855HI",
        "-0054FU",
        "+5535HI",
        "-3435FU",
        "+0041KA",
        "-0043FU",
        "+0031GI",
        "-0044KE",
        "+3142NG",
        "-5342OU",
        "+0032KI",
        "-4253OU",
        "+0054FU",
        "+0055FU",
        "-0051GI",
        "+5554FU",
        "-5354OU",
        "+3221KI",
        "-1113KY",
        "+2111KI",
        "-5453OU",
        "+0057KE",
        "-5362OU",
        "+1112KI",
        "-0056FU",
        "+1213KI",
        "-5255HI",
        "+0056KY",
        "+0055KY",
        "+4152UM",
        "-5554HI",
        "-6271OU",
        "+0058KY",
        "-8384FU",
        "+5745KE",
        "-0078KA",
        "+5253UM",
        "-5162GI",
        "+3847KI",
        "-6253GI",
        "+4553NK",
        "-5553HI",
        "+0057FU",
        "-5373HI",
        "+5756FU",
        "-4456KE",
        "+5856KY",
        "-7856UM",
        "-0059HI",
        "+0055FU",
        "-5969RY",
        "+5554FU",
        "-6989RY",
        "-6979RY",
    )
    positions = _tsuitate_positions_for_moves(moves)
    current_position = positions[str(len(moves))]
    assert len(positions) == len(moves) + 1
    payload = {
        "type": "your_turn",
        "color": "b",
        "number": 0,
        "ply": len(moves),
        "deadlineMs": 5000,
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
        "positions": positions,
    }
    candidates = _candidate_moves(
        current_position["sfen"],
        1,
        3,
        "+",
        current_position["fouls"]["b"],
        current_position["fouls"]["w"],
        150,
        current_position["lastInfo"],
    )

    start = time.perf_counter()
    move = choose_move(payload, tb)
    elapsed = time.perf_counter() - start

    with capsys.disabled():
        print(
            f"\nchoose_move elapsed time: {elapsed:.3f} seconds. "
            "Set the response time to at least 3 seconds more than this value "
            "to account for AWS Lambda cold starts."
        )

    assert move in candidates
    assert elapsed < 5
