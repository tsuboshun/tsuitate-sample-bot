from __future__ import annotations

from typing import Any

from .move_codec import RANKS


ROLE_TO_SFEN = {
    "pawn": "P",
    "lance": "L",
    "knight": "N",
    "silver": "S",
    "gold": "G",
    "bishop": "B",
    "rook": "R",
    "king": "K",
    "tokin": "+P",
    "promotedlance": "+L",
    "promotedknight": "+N",
    "promotedsilver": "+S",
    "horse": "+B",
    "dragon": "+R",
}
HAND_ORDER = (
    ("rook", "R"),
    ("bishop", "B"),
    ("gold", "G"),
    ("silver", "S"),
    ("knight", "N"),
    ("lance", "L"),
    ("pawn", "P"),
)


def player_view_to_sfen(view: dict[str, Any]) -> str:
    own_is_sente = view.get("yourColor") == "sente"
    board: dict[tuple[int, int], str] = {}
    for visible in view.get("yourPieces") or []:
        if not isinstance(visible, dict):
            continue
        square = visible.get("square")
        role = visible.get("role")
        if not isinstance(square, str) or len(square) != 2 or role not in ROLE_TO_SFEN:
            raise ValueError(f"invalid visible piece: {visible!r}")
        if square[0] not in "123456789" or square[1] not in RANKS:
            raise ValueError(f"invalid visible piece square: {square!r}")
        token = ROLE_TO_SFEN[role]
        board[(int(square[0]), RANKS.index(square[1]) + 1)] = (
            token if own_is_sente else token.lower()
        )

    rows: list[str] = []
    for rank in range(1, 10):
        row = ""
        empty = 0
        for file in range(9, 0, -1):
            token = board.get((file, rank))
            if token is None:
                empty += 1
                continue
            if empty:
                row += str(empty)
                empty = 0
            row += token
        if empty:
            row += str(empty)
        rows.append(row)

    hand = ""
    raw_hand = view.get("yourHand") or {}
    for role, letter in HAND_ORDER:
        count = int(raw_hand.get(role, 0))
        if count <= 0:
            continue
        token = letter if own_is_sente else letter.lower()
        hand += (str(count) if count > 1 else "") + token

    turn = "b" if view.get("turn") == "sente" else "w"
    move_number = max(1, int(view.get("moveNumber", 1)))
    return f"{'/'.join(rows)} {turn} {hand or '-'} {move_number}"


def remaining_fouls(view: dict[str, Any]) -> tuple[int, int]:
    fouls = view.get("fouls") or {}
    yours = max(0, 9 - int(fouls.get("you", 0)))
    opponent = max(0, 9 - int(fouls.get("opponent", 0)))
    return (yours, opponent) if view.get("yourColor") == "sente" else (opponent, yours)


def clock_seconds(view: dict[str, Any]) -> tuple[int, int]:
    clocks = view.get("clocks") or {}
    return (
        max(0, int(clocks.get("senteMs", 0)) // 1000),
        max(0, int(clocks.get("goteMs", 0)) // 1000),
    )

