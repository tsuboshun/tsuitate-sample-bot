import base64
import hashlib
import hmac
import json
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
DEFAULT_MAX_BODY_BYTES = 128 * 1024


class ConfigurationError(Exception):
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
        move = choose_move(payload, _import_tsuitate_bindings())
    except json.JSONDecodeError:
        return _json_response(400, {"error": "invalid_json"})
    except BadRequest as exc:
        return _json_response(400, {"error": str(exc)})
    except NoLegalMove:
        return _json_response(422, {"error": "no_legal_move"})

    return _json_response(200, {"move": move})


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
