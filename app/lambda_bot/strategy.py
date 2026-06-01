import random
from typing import Any
from urllib.parse import parse_qsl

DEFAULT_GAME_KIND = 1
DEFAULT_PROMOTION_RANK = 3
DEFAULT_DRAW_MOVE_COUNT = 150
DEFAULT_FOULS = (9, 9)


class BadRequest(Exception):
    pass


class NoLegalMove(Exception):
    pass


def choose_move(payload: dict[str, Any], tb: Any) -> str:
    if payload.get("type") != "your_turn":
        raise BadRequest("unsupported_request_type")

    color = _csa_color(payload.get("color"))
    position = _current_position(payload)
    game = _new_game(tb, payload, position)

    candidates = [
        game.action_index_to_move(action_index)
        for action_index in game.legal_action_indices(color)
    ]
    if not candidates:
        raise NoLegalMove()

    return random.choice(candidates)


def _current_position(payload: dict[str, Any]) -> dict[str, Any]:
    positions = payload.get("positions")
    if not isinstance(positions, dict) or not positions:
        raise BadRequest("missing_positions")

    current: dict[str, Any] | None = None
    current_ply: int | None = None
    for fallback_index, (key, value) in enumerate(positions.items()):
        if not isinstance(value, dict):
            continue
        if not isinstance(value.get("sfen"), str) or not value["sfen"]:
            continue

        ply = _position_key(key, fallback_index)
        if current_ply is None or ply > current_ply:
            current = value
            current_ply = ply

    if current is None:
        raise BadRequest("missing_positions")
    return current


def _new_game(tb: Any, payload: dict[str, Any], position: dict[str, Any]) -> Any:
    game = payload.get("game") if isinstance(payload.get("game"), dict) else {}
    param = _param_object(game.get("param"))
    fouls = _position_fouls(position)
    last_info = _int_or_none(_field(position, "lastInfo", "last_info"))

    args = (
        position["sfen"],
        int(_setting(game, param, ("gameKind", "game_kind"), DEFAULT_GAME_KIND)),
        True,
        int(
            _setting(
                game,
                param,
                ("promotionRank", "promotion_rank"),
                DEFAULT_PROMOTION_RANK,
            )
        ),
        int(fouls[0]),
        int(fouls[1]),
        int(
            _setting(
                game,
                param,
                ("drawMoveCount", "draw_move_count"),
                DEFAULT_DRAW_MOVE_COUNT,
            )
        ),
    )
    if last_info is not None:
        try:
            return tb.Game(*args, int(last_info))
        except TypeError:
            pass
    return tb.Game(*args)


def _position_fouls(position: dict[str, Any]) -> tuple[int, int]:
    fouls = position.get("fouls")
    if not isinstance(fouls, dict):
        return DEFAULT_FOULS
    return (
        _int_or_default(fouls.get("b"), DEFAULT_FOULS[0]),
        _int_or_default(fouls.get("w"), DEFAULT_FOULS[1]),
    )


def _setting(
    game: dict[str, Any],
    param: dict[str, Any],
    keys: tuple[str, ...],
    default: Any,
) -> Any:
    for source in (game, param):
        for key in keys:
            if key in source:
                return source[key]
    return default


def _param_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value:
        return {}

    parsed = dict(parse_qsl(value, keep_blank_values=True))
    return parsed if parsed else {}


def _csa_color(color: Any) -> str:
    try:
        return {"b": "+", "w": "-"}[color]
    except (KeyError, TypeError):
        raise BadRequest("invalid_color") from None


def _position_key(key: str, fallback_index: int) -> int:
    try:
        return int(key)
    except ValueError:
        return fallback_index


def _field(value: dict[str, Any], camel: str, snake: str) -> Any:
    return value.get(camel, value.get(snake))


def _int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _int_or_default(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
