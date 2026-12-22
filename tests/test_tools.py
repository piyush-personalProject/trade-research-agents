"""Tests for tool modules (no network access required)."""

from types import SimpleNamespace

import pytest

from src.tools.tiger_mcp_tools import _extract_text, get_tiger_tools
from src.tools.tiger_trade_tools import (
    _build_order,
    _build_trade_client,
    _enforce_guardrails,
    _get_private_key,
    get_tiger_trade_tools,
)
import src.tools.tiger_trade_tools as trade_tools

READ_ONLY_TOOL_NAMES = {
    "tiger_market_data",
    "tiger_positions",
    "tiger_account_info",
    "tiger_search_symbols",
}

ORDER_TOOL_NAMES = {
    "tiger_place_order",
    "tiger_preview_order",
    "tiger_cancel_order",
    "tiger_order_status",
}


def test_get_tiger_tools_returns_read_only_tools():
    assert {t.name for t in get_tiger_tools()} == READ_ONLY_TOOL_NAMES


def test_get_tiger_trade_tools_returns_order_tools():
    assert {t.name for t in get_tiger_trade_tools()} == ORDER_TOOL_NAMES


class _Item:
    def __init__(self, text=None):
        self.text = text

    def __str__(self):
        return "item-str"


class _Result:
    def __init__(self, content):
        self.content = content


def test_extract_text_joins_text_items_and_falls_back_to_str():
    result = _Result([_Item("alpha"), _Item(None), _Item("beta")])
    assert _extract_text(result) == "alpha\nitem-str\nbeta"


def test_extract_text_without_content_returns_str():
    result = _Result(None)
    assert _extract_text(result) == str(result)


def test_get_private_key_from_pem_env(monkeypatch):
    pem = "-----BEGIN PRIVATE KEY-----\nMIIB\n-----END PRIVATE KEY-----"
    monkeypatch.setenv("TIGER_PRIVATE_KEY", pem)
    monkeypatch.delenv("TIGER_API_SECRET", raising=False)
    monkeypatch.delenv("TIGER_API_KEY", raising=False)
    assert _get_private_key() == "MIIB"


def test_get_private_key_from_file(tmp_path, monkeypatch):
    key_file = tmp_path / "key.pem"
    key_file.write_text("-----BEGIN RSA PRIVATE KEY-----\nABC123\n-----END RSA PRIVATE KEY-----")
    monkeypatch.setenv("TIGER_PRIVATE_KEY", str(key_file))
    monkeypatch.delenv("TIGER_API_SECRET", raising=False)
    monkeypatch.delenv("TIGER_API_KEY", raising=False)
    assert _get_private_key() == "ABC123"


def test_get_private_key_empty_when_unset(monkeypatch):
    monkeypatch.delenv("TIGER_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("TIGER_API_SECRET", raising=False)
    monkeypatch.delenv("TIGER_API_KEY", raising=False)
    assert _get_private_key() == ""


def test_build_order_requires_limit_price_for_lmt():
    client = SimpleNamespace(_account="12345")
    with pytest.raises(ValueError):
        _build_order(
            client, "AAPL", "USD", "BUY", 10, "LMT", None, "DAY", False
        )


def test_build_order_market_order_does_not_require_limit_price():
    client = SimpleNamespace(_account="12345")
    order = _build_order(
        client, "AAPL", "USD", "SELL", 5, "MKT", None, "DAY", False
    )
    assert order is not None
    assert order.outside_rth is False


def test_build_trade_client_requires_tiger_id(monkeypatch):
    monkeypatch.setattr(trade_tools, "TIGER_TIGER_ID", "")
    with pytest.raises(RuntimeError):
        _build_trade_client()


def test_enforce_guardrails_rejects_leveraged_etf():
    from src.tools.guardrails import GuardrailViolation

    with pytest.raises(GuardrailViolation):
        _enforce_guardrails("TQQQ", "BUY", 10, "LMT", 100.0, 90.0)


def test_enforce_guardrails_rejects_missing_stop_loss():
    from src.tools.guardrails import GuardrailViolation

    with pytest.raises(GuardrailViolation):
        _enforce_guardrails("AAPL", "BUY", 10, "LMT", 100.0, None)


def test_enforce_guardrails_accepts_valid_limit_order():
    _enforce_guardrails("AAPL", "BUY", 50, "LMT", 100.0, 90.0)
