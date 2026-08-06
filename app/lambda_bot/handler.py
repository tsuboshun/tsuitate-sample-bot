import base64
import hashlib
import hmac
import json
import math
import os
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

try:
    from strategy import BadRequest, NoLegalMove, choose_move
except ImportError:
    from .strategy import BadRequest, NoLegalMove, choose_move


_TSUITATE_BINDINGS = None
_GAME_STATE_TABLE = None
DEFAULT_MAX_BODY_BYTES = 128 * 1024
DEFAULT_GAME_STATE_TTL_SECONDS = 24 * 60 * 60
MAX_GAME_STATE_BYTES = 350 * 1024


class ConfigurationError(Exception):
    pass


class StateConflict(Exception):
    pass


class StateStoreUnavailable(Exception):
    pass


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if _http_method(event) != "POST":
        return _json_response(405, {"error": "method_not_allowed"})

    try:
        raw_body = _raw_body(event)
        if len(raw_body) > _max_body_bytes():
            return _json_response(413, {"error": "request_too_large"})

        if not _verify_signature(event.get("headers") or {}, raw_body):
            return _json_response(401, {"error": "unauthorized"})
    except ConfigurationError as exc:
        print(f"configuration_error: {exc}")
        return _json_response(500, {"error": "server_misconfigured"})

    try:
        payload = json.loads(raw_body)
        strategy_payload, state_context, cached_move = _prepare_turn(
            payload,
            event.get("headers") or {},
        )
        if cached_move is not None:
            return _json_response(200, {"move": cached_move})

        move = choose_move(strategy_payload, _import_tsuitate_bindings())
        move = _save_turn(state_context, move)
    except json.JSONDecodeError:
        return _json_response(400, {"error": "invalid_json"})
    except BadRequest as exc:
        return _json_response(400, {"error": str(exc)})
    except StateConflict:
        return _json_response(409, {"error": "state_conflict"})
    except StateStoreUnavailable as exc:
        print(f"state_store_unavailable: {exc}")
        return _json_response(503, {"error": "state_store_unavailable"})
    except ConfigurationError as exc:
        print(f"configuration_error: {exc}")
        return _json_response(500, {"error": "server_misconfigured"})
    except NoLegalMove:
        return _json_response(422, {"error": "no_legal_move"})

    return _json_response(200, {"move": move})


def _prepare_turn(
    payload: Any,
    headers: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    if not isinstance(payload, dict):
        raise BadRequest("invalid_payload")

    bot_id = _required_string(_header(headers, "x-tsuitate-bot-id"), "missing_bot_id")
    request_id = _required_string(payload.get("requestId"), "missing_request_id")
    game_id = _required_string(payload.get("gameId"), "missing_game_id")
    color = payload.get("color")
    if color not in ("b", "w"):
        raise BadRequest("invalid_color")
    number = _non_negative_int(payload.get("number"), "invalid_number")
    ply = _non_negative_int(payload.get("ply"), "invalid_ply")

    key = {
        "botGameId": f"{bot_id}#{game_id}",
        "seat": f"{color}#{number}",
    }
    now = int(time.time())
    state = _load_game_state(key)
    if state is not None and _item_int(state.get("expiresAt"), 0) <= now:
        state = None

    if state is not None and state.get("lastRequestId") == request_id:
        cached_move = state.get("lastMove")
        if isinstance(cached_move, str) and cached_move:
            return {}, {}, cached_move

    game = payload.get("game")
    has_game = isinstance(game, dict)
    has_base_ply = "basePly" in payload

    if has_game and not has_base_ply:
        _validate_positions(payload.get("positions"), 0, ply)
        if state is not None:
            raise StateConflict()
        merged_positions = dict(payload["positions"])
        strategy_payload = dict(payload)
        state_context = {
            "key": key,
            "initial": True,
            "basePly": None,
            "requestId": request_id,
            "game": game,
            "positions": merged_positions,
            "ply": ply,
            "now": now,
        }
        return strategy_payload, state_context, None

    if has_base_ply and not has_game:
        base_ply = _non_negative_int(payload.get("basePly"), "invalid_base_ply")
        if base_ply >= ply:
            raise BadRequest("invalid_base_ply")
        _validate_positions(payload.get("positions"), base_ply + 1, ply)
        if state is None:
            raise StateConflict()
        if _item_int(state.get("lastPly"), -1) != base_ply:
            raise StateConflict()
        stored_game = state.get("game")
        stored_positions = state.get("positions")
        if not isinstance(stored_game, dict) or not isinstance(stored_positions, dict):
            raise StateConflict()

        merged_positions = {**stored_positions, **payload["positions"]}
        strategy_payload = {
            **payload,
            "game": stored_game,
            "positions": merged_positions,
        }
        state_context = {
            "key": key,
            "initial": False,
            "basePly": base_ply,
            "requestId": request_id,
            "game": stored_game,
            "positions": merged_positions,
            "ply": ply,
            "now": now,
        }
        return strategy_payload, state_context, None

    raise BadRequest("invalid_dispatch_shape")


def _save_turn(state_context: dict[str, Any], move: str) -> str:
    now = state_context["now"]
    item = _truncate_floats(
        {
            **state_context["key"],
            "game": state_context["game"],
            "positions": state_context["positions"],
            "lastPly": state_context["ply"],
            "lastRequestId": state_context["requestId"],
            "lastMove": move,
            "updatedAt": now,
            "expiresAt": now + _game_state_ttl_seconds(),
        }
    )
    serialized_size = len(
        json.dumps(item, ensure_ascii=False, separators=(",", ":"), default=str).encode(
            "utf-8"
        )
    )
    if serialized_size > MAX_GAME_STATE_BYTES:
        raise BadRequest("game_state_too_large")

    table = _game_state_table()
    try:
        if state_context["initial"]:
            table.put_item(
                Item=item,
                ConditionExpression=(
                    "attribute_not_exists(botGameId) OR expiresAt <= :now"
                ),
                ExpressionAttributeValues={":now": now},
            )
        else:
            table.put_item(
                Item=item,
                ConditionExpression="#lastPly = :basePly",
                ExpressionAttributeNames={"#lastPly": "lastPly"},
                ExpressionAttributeValues={":basePly": state_context["basePly"]},
            )
    except Exception as exc:
        if not _is_conditional_check_failure(exc):
            raise StateStoreUnavailable(str(exc)) from exc

        winner = _load_game_state(state_context["key"])
        if winner is not None and winner.get("lastRequestId") == state_context["requestId"]:
            winner_move = winner.get("lastMove")
            if isinstance(winner_move, str) and winner_move:
                return winner_move
        raise StateConflict() from exc

    return move


def _truncate_floats(value: Any) -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise BadRequest("invalid_number")
        return math.floor(value)
    if isinstance(value, dict):
        return {key: _truncate_floats(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_truncate_floats(item) for item in value]
    return value


def _load_game_state(key: dict[str, str]) -> dict[str, Any] | None:
    try:
        response = _game_state_table().get_item(Key=key, ConsistentRead=True)
    except Exception as exc:
        raise StateStoreUnavailable(str(exc)) from exc
    item = response.get("Item")
    return item if isinstance(item, dict) else None


def _game_state_table() -> Any:
    global _GAME_STATE_TABLE

    if _GAME_STATE_TABLE is not None:
        return _GAME_STATE_TABLE

    table_name = os.environ.get("GAME_STATE_TABLE_NAME")
    if not table_name:
        raise ConfigurationError("GAME_STATE_TABLE_NAME is not set")

    import boto3

    _GAME_STATE_TABLE = boto3.resource("dynamodb").Table(table_name)
    return _GAME_STATE_TABLE


def _game_state_ttl_seconds() -> int:
    value = os.environ.get(
        "GAME_STATE_TTL_SECONDS",
        str(DEFAULT_GAME_STATE_TTL_SECONDS),
    )
    try:
        ttl_seconds = int(value)
    except ValueError:
        raise ConfigurationError("GAME_STATE_TTL_SECONDS must be an integer")
    if ttl_seconds != DEFAULT_GAME_STATE_TTL_SECONDS:
        raise ConfigurationError("GAME_STATE_TTL_SECONDS must be 86400")
    return ttl_seconds


def _validate_positions(value: Any, first_ply: int, last_ply: int) -> None:
    if not isinstance(value, dict) or not value:
        raise BadRequest("missing_positions")
    expected_keys = {str(ply) for ply in range(first_ply, last_ply + 1)}
    if set(value) != expected_keys:
        raise BadRequest("invalid_positions_range")
    for position in value.values():
        if not isinstance(position, dict):
            raise BadRequest("invalid_position")
        sfen = position.get("sfen")
        if not isinstance(sfen, str) or not sfen:
            raise BadRequest("invalid_position")


def _required_string(value: Any, error: str) -> str:
    if not isinstance(value, str) or not value:
        raise BadRequest(error)
    return value


def _non_negative_int(value: Any, error: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BadRequest(error)
    return value


def _item_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_conditional_check_failure(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return False
    error = response.get("Error")
    return isinstance(error, dict) and error.get("Code") == "ConditionalCheckFailedException"


def _verify_signature(headers: dict[str, Any], raw_body: bytes) -> bool:
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        raise ConfigurationError("WEBHOOK_SECRET is not set")

    timestamp = _header(headers, "x-tsuitate-timestamp")
    signature = _header(headers, "x-tsuitate-signature")
    if not timestamp or not signature:
        return False

    try:
        request_time = int(timestamp)
    except ValueError:
        return False

    tolerance = int(os.environ.get("WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS", "300"))
    if abs(int(time.time()) - request_time) > tolerance:
        return False

    signed_body = timestamp.encode("utf-8") + b"." + raw_body
    digest = hmac.new(secret.encode("utf-8"), signed_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={digest}", signature)


def _max_body_bytes() -> int:
    value = os.environ.get("MAX_BODY_BYTES", str(DEFAULT_MAX_BODY_BYTES))
    try:
        max_body_bytes = int(value)
    except ValueError:
        raise ConfigurationError("MAX_BODY_BYTES must be an integer")

    if max_body_bytes < 1:
        raise ConfigurationError("MAX_BODY_BYTES must be positive")

    return max_body_bytes


def _import_tsuitate_bindings() -> Any:
    global _TSUITATE_BINDINGS

    if _TSUITATE_BINDINGS is not None:
        return _TSUITATE_BINDINGS

    try:
        import tsuitate_bindings as tb
    except ModuleNotFoundError:
        wheel = _find_bindings_wheel()
        if wheel is None:
            raise

        extracted_dir = Path("/tmp") / wheel.stem
        if not extracted_dir.exists():
            with zipfile.ZipFile(wheel) as archive:
                archive.extractall(extracted_dir)
        sys.path.insert(0, str(extracted_dir))

        import tsuitate_bindings as tb

    _TSUITATE_BINDINGS = tb
    return tb


def _find_bindings_wheel() -> Path | None:
    search_roots = [
        Path("/opt"),
        Path("/var/task"),
    ]

    for root in search_roots:
        if not root.exists():
            continue
        for wheel in root.rglob("tsuitate_bindings*.whl"):
            return wheel

    return None


def _raw_body(event: dict[str, Any]) -> bytes:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return base64.b64decode(body)
    if isinstance(body, bytes):
        return body
    return body.encode("utf-8")


def _http_method(event: dict[str, Any]) -> str:
    return event.get("requestContext", {}).get("http", {}).get("method", "POST").upper()


def _header(headers: dict[str, Any], name: str) -> str | None:
    for key, value in headers.items():
        if key.lower() == name:
            return str(value)
    return None


def _json_response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, separators=(",", ":")),
    }
