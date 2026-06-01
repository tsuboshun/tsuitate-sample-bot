from lambda_bot import handler


def test_max_body_bytes_defaults_to_waf_stack_limit(monkeypatch):
    monkeypatch.delenv("MAX_BODY_BYTES", raising=False)

    assert handler._max_body_bytes() == 16384
