"""Hard trading guardrails enforced before any order is placed or previewed.

These are code-level checks, not prompt suggestions, so that even a misbehaving
agent cannot exceed them:

- Order notional cap (``TIGER_MAX_ORDER_NOTIONAL``, default $10,000).
- Mandatory stop loss on every BUY/SELL order.
- Blocklist of leveraged/inverse ETFs.

Each check raises :class:`GuardrailViolation` with a message the agent can act on.
"""

from __future__ import annotations

import os
import re
from typing import Optional

DEFAULT_MAX_ORDER_NOTIONAL = 10_000.0


class GuardrailViolation(Exception):
    """Raised when an order violates a trading guardrail."""


# Common US leveraged / inverse ETFs. Not exhaustive — extend as needed.
# The regex below additionally rejects tickers that embed an explicit multiplier.
_LEVERAGED_ETF_SYMBOLS = {
    "TQQQ", "SQQQ", "UPRO", "SPXU", "SPXL", "SPXS", "SPUU", "UDOW", "SDOW",
    "SSO", "SDS", "QLD", "QID", "TNA", "TZA", "SOXL", "SOXS", "TECL", "TECS",
    "FAS", "FAZ", "LABU", "LABD", "ERX", "ERY", "NUGT", "DUST", "JNUG", "JDST",
    "WEBL", "WEBS", "FNGU", "FNGD", "CURE", "DPST", "NAIL", "GUSH", "DRIP",
    "MIDU", "MIDL", "HIBL", "HIBS", "WANT", "NEED", "RETL", "KORU", "BULZ",
    "BERZ", "UCO", "SCO", "BOIL", "KOLD", "AGQ", "ZSL", "UGL", "GLL", "UVXY",
    "SVXY", "BIB", "BIS", "ROM", "REW", "DIG", "DUG",
}

_LEVERAGED_MULTIPLIER = re.compile(r"(?:2x|3x|4x|5x)", re.IGNORECASE)


def max_order_notional() -> float:
    """The configured per-order notional cap, or the $10,000 default."""
    raw = os.getenv("TIGER_MAX_ORDER_NOTIONAL", "").strip()
    if raw:
        try:
            value = float(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return DEFAULT_MAX_ORDER_NOTIONAL


def check_symbol_allowed(symbol: str) -> None:
    """Reject leveraged/inverse ETF tickers."""
    sym = symbol.strip().upper()
    if sym in _LEVERAGED_ETF_SYMBOLS or _LEVERAGED_MULTIPLIER.search(sym):
        raise GuardrailViolation(f"Leveraged ETF '{symbol}' is not allowed")


def check_notional(quantity: int, price: Optional[float]) -> None:
    """Reject orders whose notional exceeds the configured cap."""
    if price is None or price <= 0:
        raise GuardrailViolation("Cannot determine order price to check the notional cap")
    cap = max_order_notional()
    notional = float(quantity) * float(price)
    if notional > cap:
        raise GuardrailViolation(
            f"Order notional ${notional:,.2f} exceeds the ${cap:,.2f} maximum"
        )


def check_stop_loss(
    stop_loss: Optional[float], action: str, entry_price: Optional[float]
) -> None:
    """Require a stop loss on the correct side of the entry price."""
    action = action.upper()
    if stop_loss is None:
        raise GuardrailViolation("A stop loss is mandatory for BUY/SELL orders")
    if stop_loss <= 0:
        raise GuardrailViolation("Stop loss must be a positive price")
    if entry_price is None:
        raise GuardrailViolation("Cannot determine entry price to validate the stop loss")
    if action == "BUY" and stop_loss >= entry_price:
        raise GuardrailViolation(
            f"Buy stop loss {stop_loss} must be below the entry price {entry_price}"
        )
    if action == "SELL" and stop_loss <= entry_price:
        raise GuardrailViolation(
            f"Sell stop loss {stop_loss} must be above the entry price {entry_price}"
        )
