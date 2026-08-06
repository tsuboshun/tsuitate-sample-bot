from lambda_bot import handler


class _ConditionalCheckFailed(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class _FakeTable:
    def __init__(self):
        self.item = None

    def get_item(self, *, Key, ConsistentRead):
        assert ConsistentRead is True
        if self.item is None:
            return {}
        if all(self.item[key] == value for key, value in Key.items()):
            return {"Item": self.item}
        return {}

    def put_item(
        self,
        *,
        Item,
        ConditionExpression,
        ExpressionAttributeValues,
        ExpressionAttributeNames=None,
    ):
        if ConditionExpression.startswith("attribute_not_exists"):
            now = ExpressionAttributeValues[":now"]
            if self.item is not None and self.item["expiresAt"] > now:
                raise _ConditionalCheckFailed()
        else:
            base_ply = ExpressionAttributeValues[":basePly"]
            if self.item is None or self.item["lastPly"] != base_ply:
                raise _ConditionalCheckFailed()
        self.item = Item
        return {}


def _initial_payload():
    return {
        "requestId": "game-1:0:b:0",
        "gameId": "game-1",
        "color": "b",
        "number": 0,
        "ply": 0,
        "positions": {
            "0": {
                "sfen": (
                    "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/"
                    "PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
                )
            }
        },
        "game": {
            "type": "ついたて",
            "param": "visibility_rule=tsuitate",
            "requiredPlayers": {"b": 1, "w": 1},
        },
    }


def _headers():
    return {"X-Tsuitate-Bot-Id": "bot-1"}


def test_max_body_bytes_defaults_to_128_kib(monkeypatch):
    monkeypatch.delenv("MAX_BODY_BYTES", raising=False)

    assert handler._max_body_bytes() == 128 * 1024


def test_initial_dispatch_is_normalized_and_saved_with_one_day_ttl(monkeypatch):
    table = _FakeTable()
    monkeypatch.setattr(handler, "_GAME_STATE_TABLE", table)
    monkeypatch.setattr(handler.time, "time", lambda: 1_700_000_000)
    monkeypatch.setenv("GAME_STATE_TTL_SECONDS", "86400")

    strategy_payload, context, cached_move = handler._prepare_turn(
        _initial_payload(),
        _headers(),
    )

    assert cached_move is None
    assert "type" not in strategy_payload
    assert strategy_payload["game"] == _initial_payload()["game"]
    assert handler._save_turn(context, "+7776FU") == "+7776FU"
    assert table.item["lastPly"] == 0
    assert table.item["expiresAt"] == 1_700_086_400


def test_subsequent_dispatch_merges_saved_game_and_positions(monkeypatch):
    table = _FakeTable()
    monkeypatch.setattr(handler, "_GAME_STATE_TABLE", table)
    monkeypatch.setattr(handler.time, "time", lambda: 1_700_000_000)
    monkeypatch.setenv("GAME_STATE_TTL_SECONDS", "86400")
    _, initial_context, _ = handler._prepare_turn(_initial_payload(), _headers())
    handler._save_turn(initial_context, "+7776FU")

    payload = {
        "requestId": "game-1:2:b:0",
        "gameId": "game-1",
        "color": "b",
        "number": 0,
        "ply": 2,
        "basePly": 0,
        "positions": {
            "1": {"sfen": "position-1 w - 2", "lastMove": "+7776FU"},
            "2": {"sfen": "position-2 b - 3", "lastMove": "-0000ZZ"},
        },
    }

    strategy_payload, context, cached_move = handler._prepare_turn(payload, _headers())

    assert cached_move is None
    assert "type" not in strategy_payload
    assert strategy_payload["game"] == _initial_payload()["game"]
    assert set(strategy_payload["positions"]) == {"0", "1", "2"}
    assert handler._save_turn(context, "+2726FU") == "+2726FU"
    assert table.item["lastPly"] == 2
    assert table.item["expiresAt"] == 1_700_086_400


def test_duplicate_dispatch_returns_saved_move_without_reprocessing(monkeypatch):
    table = _FakeTable()
    monkeypatch.setattr(handler, "_GAME_STATE_TABLE", table)
    monkeypatch.setattr(handler.time, "time", lambda: 1_700_000_000)
    monkeypatch.setenv("GAME_STATE_TTL_SECONDS", "86400")
    payload = _initial_payload()
    _, context, _ = handler._prepare_turn(payload, _headers())
    handler._save_turn(context, "+7776FU")

    strategy_payload, state_context, cached_move = handler._prepare_turn(
        payload,
        _headers(),
    )

    assert strategy_payload == {}
    assert state_context == {}
    assert cached_move == "+7776FU"
