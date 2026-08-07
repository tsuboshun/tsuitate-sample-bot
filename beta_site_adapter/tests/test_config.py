import unittest
from unittest.mock import patch

from beta_site_adapter.config import Config, ConfigurationError


class ConfigTest(unittest.TestCase):
    @patch.dict(
        "os.environ",
        {
            "TSUITATE_BOT_TOKEN": "token",
            "TSUITATE_STRATEGY_MODE": "lambda",
            "TSUITATE_LAMBDA_ENDPOINT": "https://example.invalid/webhook",
            "TSUITATE_LAMBDA_WEBHOOK_SECRET": "secret",
        },
        clear=True,
    )
    def test_lambda_mode_requires_bot_id(self):
        with self.assertRaisesRegex(ConfigurationError, "TSUITATE_LAMBDA_BOT_ID"):
            Config.from_env()

    @patch.dict(
        "os.environ",
        {
            "TSUITATE_BOT_TOKEN": "token",
            "TSUITATE_STRATEGY_MODE": "lambda",
            "TSUITATE_LAMBDA_ENDPOINT": "https://example.invalid/webhook",
            "TSUITATE_LAMBDA_WEBHOOK_SECRET": "secret",
            "TSUITATE_LAMBDA_BOT_ID": "bot-1",
        },
        clear=True,
    )
    def test_lambda_mode_reads_bot_id(self):
        self.assertEqual(Config.from_env().lambda_bot_id, "bot-1")


if __name__ == "__main__":
    unittest.main()
