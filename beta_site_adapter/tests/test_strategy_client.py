import hashlib
import hmac
import json
import unittest
from unittest.mock import patch

from beta_site_adapter.strategy_client import LambdaStrategyClient


class _Response:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return b'{"move":"+7776FU"}'


class LambdaStrategyClientTest(unittest.TestCase):
    @patch("beta_site_adapter.strategy_client.time.time", return_value=1234567890)
    @patch("beta_site_adapter.strategy_client.urllib.request.urlopen")
    def test_posts_the_existing_webhook_contract(self, urlopen, _time):
        urlopen.return_value = _Response()
        payload = {
            "requestId": "request-1",
            "gameId": "game-1",
            "color": "b",
            "number": 0,
            "ply": 0,
            "positions": {"0": {"sfen": "..."}},
            "game": {
                "type": "ついたて",
                "param": "visibility_rule=tsuitate",
                "requiredPlayers": {"b": 1, "w": 1},
            },
        }
        client = LambdaStrategyClient(
            "https://example.invalid/webhook/path",
            "secret",
            bot_id="bot-1",
        )

        self.assertEqual(client.choose_move(payload), "+7776FU")

        request = urlopen.call_args.args[0]
        body = json.dumps(
            payload, separators=(",", ":"), ensure_ascii=False
        ).encode()
        expected = hmac.new(
            b"secret", b"1234567890." + body, hashlib.sha256
        ).hexdigest()
        self.assertEqual(request.data, body)
        self.assertEqual(
            request.get_header("X-amz-content-sha256"),
            hashlib.sha256(body).hexdigest(),
        )
        self.assertEqual(request.get_header("X-tsuitate-timestamp"), "1234567890")
        self.assertEqual(
            request.get_header("X-tsuitate-signature"), f"sha256={expected}"
        )
        self.assertEqual(request.get_header("X-tsuitate-bot-id"), "bot-1")


if __name__ == "__main__":
    unittest.main()
