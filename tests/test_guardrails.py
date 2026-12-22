"""Tests for the hard trading guardrails."""

import pytest

from src.tools.guardrails import (
    GuardrailViolation,
    check_notional,
    check_stop_loss,
    check_symbol_allowed,
    max_order_notional,
)


def test_leveraged_etf_blocklist_is_rejected():
    for ticker in ("TQQQ", "SQQQ", "SOXL", "UPRO", "UVXY", "tqqq"):
        with pytest.raises(GuardrailViolation):
            check_symbol_allowed(ticker)


def test_multiplier_pattern_is_rejected():
    with pytest.raises(GuardrailViolation):
        check_symbol_allowed("SPY2X")


def test_normal_symbols_are_allowed():
    for ticker in ("AAPL", "NVDA", "MSFT", "VTI"):
        check_symbol_allowed(ticker)


def test_notional_cap_rejects_oversized_order():
    with pytest.raises(GuardrailViolation):
        check_notional(10, 2000.0)  # $20,000


def test_notional_cap_allows_order_under_cap():
    check_notional(50, 100.0)  # $5,000


def test_notional_cap_rejects_missing_price():
    with pytest.raises(GuardrailViolation):
        check_notional(10, None)


def test_stop_loss_mandatory():
    with pytest.raises(GuardrailViolation):
        check_stop_loss(None, "BUY", 100.0)


def test_stop_loss_must_be_positive():
    with pytest.raises(GuardrailViolation):
        check_stop_loss(0.0, "BUY", 100.0)


def test_buy_stop_loss_must_be_below_entry():
    with pytest.raises(GuardrailViolation):
        check_stop_loss(105.0, "BUY", 100.0)


def test_sell_stop_loss_must_be_above_entry():
    with pytest.raises(GuardrailViolation):
        check_stop_loss(95.0, "SELL", 100.0)


def test_valid_stop_losses_pass():
    check_stop_loss(90.0, "BUY", 100.0)
    check_stop_loss(110.0, "SELL", 100.0)


def test_max_order_notional_env_override(monkeypatch):
    monkeypatch.setenv("TIGER_MAX_ORDER_NOTIONAL", "5000")
    assert max_order_notional() == 5000.0
    with pytest.raises(GuardrailViolation):
        check_notional(10, 600.0)  # $6,000 > $5,000


def test_max_order_notional_invalid_env_falls_back(monkeypatch):
    monkeypatch.setenv("TIGER_MAX_ORDER_NOTIONAL", "abc")
    assert max_order_notional() == 10_000.0
