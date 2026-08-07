from __future__ import annotations

from typing import Any


RANKS = "abcdefghi"

ROLE_TO_CSA = {
    "pawn": "FU",
    "lance": "KY",
    "knight": "KE",
    "silver": "GI",
    "gold": "KI",
    "bishop": "KA",
    "rook": "HI",
    "king": "OU",
    "tokin": "TO",
    "promotedlance": "NY",
    "promotedknight": "NK",
    "promotedsilver": "NG",
    "horse": "UM",
    "dragon": "RY",
}
CSA_TO_DROP = {
    "FU": "P",
    "KY": "L",
    "KE": "N",
    "GI": "S",
    "KI": "G",
    "KA": "B",
    "HI": "R",
}
DROP_TO_CSA = {value: key for key, value in CSA_TO_DROP.items()}
PROMOTED_CSA = {"TO", "NY", "NK", "NG", "UM", "RY"}
PROMOTED_ROLES = {
    "tokin",
    "promotedlance",
    "promotedknight",
    "promotedsilver",
    "horse",
    "dragon",
}


def parse_square(square: str) -> tuple[int, int]:
    if len(square) != 2 or square[0] not in "123456789" or square[1] not in RANKS:
        raise ValueError(f"invalid USI square: {square!r}")
    return int(square[0]), RANKS.index(square[1]) + 1


def make_square(file: int, rank: int) -> str:
    if not (1 <= file <= 9 and 1 <= rank <= 9):
        raise ValueError(f"invalid square coordinates: {(file, rank)!r}")
    return f"{file}{RANKS[rank - 1]}"


def role_at(view: dict[str, Any], square: str) -> str | None:
    for piece in view.get("yourPieces") or []:
        if isinstance(piece, dict) and piece.get("square") == square:
            role = piece.get("role")
            return role if isinstance(role, str) else None
    return None


def usi_to_csa(usi: str, view: dict[str, Any]) -> str:
    color = "+" if view.get("yourColor") == "sente" else "-"
    if len(usi) == 4 and usi[1] == "*":
        piece = DROP_TO_CSA.get(usi[0])
        if piece is None:
            raise ValueError(f"invalid USI drop: {usi!r}")
        to_file, to_rank = parse_square(usi[2:4])
        return f"{color}00{to_file}{to_rank}{piece}"

    if len(usi) not in {4, 5} or (len(usi) == 5 and usi[4] != "+"):
        raise ValueError(f"invalid USI move: {usi!r}")
    from_square = usi[0:2]
    to_square = usi[2:4]
    from_file, from_rank = parse_square(from_square)
    to_file, to_rank = parse_square(to_square)
    role = role_at(view, from_square)
    if role is None:
        raise ValueError(f"no own piece at {from_square!r}")
    piece = ROLE_TO_CSA.get(role)
    if piece is None:
        raise ValueError(f"unknown piece role: {role!r}")
    if len(usi) == 5:
        piece = {
            "FU": "TO",
            "KY": "NY",
            "KE": "NK",
            "GI": "NG",
            "KA": "UM",
            "HI": "RY",
        }.get(piece, piece)
    return f"{color}{from_file}{from_rank}{to_file}{to_rank}{piece}"


def csa_to_usi(csa: str, view: dict[str, Any]) -> str:
    expected_color = "+" if view.get("yourColor") == "sente" else "-"
    if len(csa) != 7 or csa[0] != expected_color or not csa[1:5].isdigit():
        raise ValueError(f"invalid CSA move for this player: {csa!r}")

    from_file, from_rank, to_file, to_rank = map(int, csa[1:5])
    piece = csa[5:7]
    destination = make_square(to_file, to_rank)
    if (from_file, from_rank) == (0, 0):
        drop = CSA_TO_DROP.get(piece)
        if drop is None:
            raise ValueError(f"invalid CSA drop: {csa!r}")
        return f"{drop}*{destination}"

    source = make_square(from_file, from_rank)
    source_role = role_at(view, source)
    if source_role is None:
        raise ValueError(f"no own piece at {source!r}")
    promotes = piece in PROMOTED_CSA and source_role not in PROMOTED_ROLES
    return f"{source}{destination}{'+' if promotes else ''}"

