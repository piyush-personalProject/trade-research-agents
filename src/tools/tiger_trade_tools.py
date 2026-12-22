"""Tiger Broker order execution tools (OpenAPI REST) for the Trading Agent.

The remote Tiger *MCP* server is read-only (all OAuth scopes are ``:read``), so
order placement is done through Tiger's OpenAPI REST gateway using the official
``tigeropen`` SDK. This is the same gateway the ``TIGER_API_KEY`` /
``TIGER_API_SECRET`` / ``TIGER_ACCOUNT_NUMBER`` credentials are intended for.

Credentials (environment):

- ``TIGER_TIGER_ID``       — Tiger developer app id (required to sign requests).
- ``TIGER_PRIVATE_KEY``    — RSA private key: PEM content, a path to a PEM file,
  or bare base64 (PKCS#1/PKCS#8). Falls back to ``TIGER_API_SECRET`` then
  ``TIGER_API_KEY``.
- ``TIGER_ACCOUNT_NUMBER`` — trading account number.
- ``TIGER_ENVIRONMENT``    — ``PROD`` (live) or ``SANDBOX`` (paper).
- ``TIGER_DRY_RUN``        — ``true`` (default) previews orders instead of
  placing them. Set to ``false`` to execute live orders.

Safety: order placement is *off by default*. With ``TIGER_DRY_RUN=true`` the
``tiger_place_order`` tool returns a preview and does not submit anything.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, List, Optional

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from src.tools.guardrails import check_notional, check_stop_loss, check_symbol_allowed

TIGER_TIGER_ID = os.getenv("TIGER_TIGER_ID", "").strip()
TIGER_ACCOUNT = os.getenv("TIGER_ACCOUNT_NUMBER", "").strip()
TIGER_ENVIRONMENT = os.getenv("TIGER_ENVIRONMENT", "PROD").strip().upper()
TIGER_DRY_RUN = os.getenv("TIGER_DRY_RUN", "true").strip().lower() in (
    "true",
    "1",
    "yes",
)

SANDBOX_SERVER_URL = "https://openapi-sandbox.tigerfintech.com/gateway"

_PEM_MARKERS = (
    "-----BEGIN PRIVATE KEY-----",
    "-----END PRIVATE KEY-----",
    "-----BEGIN RSA PRIVATE KEY-----",
    "-----END RSA PRIVATE KEY-----",
    "-----BEGIN EC PRIVATE KEY-----",
    "-----END EC PRIVATE KEY-----",
)


def _get_private_key() -> str:
    """Resolve the RSA private key to bare base64 (PKCS#1/PKCS#8) for the SDK."""
    raw = (
        os.getenv("TIGER_PRIVATE_KEY", "")
        or os.getenv("TIGER_API_SECRET", "")
        or os.getenv("TIGER_API_KEY", "")
    ).strip()
    if not raw:
        return ""

    if "\n" in raw or raw.startswith("-----BEGIN"):
        pem = raw
    else:
        path = Path(raw)
        pem = path.read_text(encoding="utf-8") if path.is_file() else raw

    for marker in _PEM_MARKERS:
        pem = pem.replace(marker, "")
    return "".join(pem.split())


def _build_trade_client():
    """Construct a ``tigeropen`` TradeClient from environment configuration."""
    try:
        from tigeropen.trade.trade_client import TradeClient
    except ImportError as exc:  # pragma: no cover - depends on install
        raise RuntimeError(
            "The 'tigeropen' package is not installed. Run `pip install tigeropen` "
            "to enable order placement."
        ) from exc

    return TradeClient(_build_client_config())


def _build_quote_client():
    """Construct a ``tigeropen`` QuoteClient for latest-price lookups."""
    try:
        from tigeropen.quote.quote_client import QuoteClient
    except ImportError as exc:  # pragma: no cover - depends on install
        raise RuntimeError(
            "The 'tigeropen' package is not installed. Run `pip install tigeropen` "
            "to enable quoting."
        ) from exc

    return QuoteClient(_build_client_config())


def _build_client_config():
    """Build a ``TigerOpenClientConfig`` from environment configuration."""
    from tigeropen.tiger_open_config import TigerOpenClientConfig

    if not TIGER_TIGER_ID:
        raise RuntimeError(
            "TIGER_TIGER_ID is not set. Order placement requires your Tiger "
            "developer app id (see developer.itigerup.com/profile)."
        )
    private_key = _get_private_key()
    if not private_key:
        raise RuntimeError(
            "Tiger RSA private key is not set. Provide TIGER_PRIVATE_KEY (or "
            "TIGER_API_SECRET / TIGER_API_KEY)."
        )
    if not TIGER_ACCOUNT:
        raise RuntimeError("TIGER_ACCOUNT_NUMBER is not set.")

    config = TigerOpenClientConfig(enable_dynamic_domain=False)
    config.tiger_id = TIGER_TIGER_ID
    config.private_key = private_key
    config.account = TIGER_ACCOUNT
    if TIGER_ENVIRONMENT == "SANDBOX":
        # The sandbox gateway signs responses with the same public key as PROD,
        # so only the endpoint changes; do not override tiger_public_key here.
        config.server_url = SANDBOX_SERVER_URL
    return config


def _build_order(
    client,
    symbol: str,
    currency: str,
    action: str,
    quantity: int,
    order_type: str,
    limit_price: Optional[float],
    time_in_force: str,
    outside_rth: bool,
):
    from tigeropen.common.util.contract_utils import stock_contract
    from tigeropen.common.util.order_utils import limit_order, market_order

    action = action.upper()
    order_type = order_type.upper()
    contract = stock_contract(symbol, currency)
    account = client._account

    if order_type == "MKT":
        order = market_order(account, contract, action, quantity, time_in_force=time_in_force)
    else:
        if limit_price is None:
            raise ValueError("limit_price is required for LMT orders")
        order = limit_order(
            account, contract, action, quantity, limit_price, time_in_force=time_in_force
        )
    order.outside_rth = outside_rth
    return order


def _preview_text(preview: Any) -> str:
    try:
        return str(preview)
    except Exception:
        return repr(preview)


def _get_latest_price(symbol: str) -> Optional[float]:
    """Latest traded price for a symbol, or None when unavailable."""
    try:
        frame = _build_quote_client().get_stock_briefs([symbol])
    except Exception:
        return None
    if frame is None or frame.empty:
        return None
    price = frame.iloc[0].get("latest_price")
    try:
        value = float(price)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _resolve_entry_price(
    order_type: str, limit_price: Optional[float], symbol: str
) -> Optional[float]:
    """The price used to check the notional cap and stop-loss direction."""
    if order_type.upper() == "LMT":
        return limit_price
    return _get_latest_price(symbol)


def _enforce_guardrails(
    symbol: str,
    action: str,
    quantity: int,
    order_type: str,
    limit_price: Optional[float],
    stop_loss: Optional[float],
) -> None:
    """Run all hard guardrails, raising ``GuardrailViolation`` on any breach."""
    check_symbol_allowed(symbol)
    entry_price = _resolve_entry_price(order_type, limit_price, symbol)
    check_notional(quantity, entry_price)
    check_stop_loss(stop_loss, action, entry_price)


def _build_stop_loss_order(
    client, symbol: str, currency: str, action: str, quantity: int, stop_loss: float
):
    """A stop order on the opposite side, protecting the filled position."""
    from tigeropen.common.util.contract_utils import stock_contract
    from tigeropen.common.util.order_utils import stop_order

    contract = stock_contract(symbol, currency)
    stop_action = "SELL" if action.upper() == "BUY" else "BUY"
    return stop_order(client._account, contract, stop_action, quantity, stop_loss)


class TigerOrderInput(BaseModel):
    symbol: str = Field(..., description="Ticker symbol, e.g. 'AAPL'")
    currency: str = Field(default="USD", description="Trading currency, e.g. USD/HKD")
    action: str = Field(..., description="BUY or SELL")
    quantity: int = Field(..., description="Order quantity (shares)")
    order_type: str = Field(default="LMT", description="LMT (limit) or MKT (market)")
    limit_price: Optional[float] = Field(
        default=None, description="Limit price (required for LMT orders)"
    )
    time_in_force: str = Field(default="DAY", description="DAY or GTC")
    outside_rth: bool = Field(
        default=False, description="Allow pre/after-hours trading (US only)"
    )
    stop_loss: float = Field(
        ..., description="Stop-loss price (mandatory for all BUY/SELL orders)"
    )


class TigerPlaceOrderTool(BaseTool):
    name: str = "tiger_place_order"
    description: str = (
        "Place a live order on Tiger Broker (BUY/SELL market or limit). Returns "
        "the order id. Disabled (preview only) while TIGER_DRY_RUN=true."
    )
    args_schema: type[BaseModel] = TigerOrderInput

    def _run(
        self,
        symbol: str,
        currency: str = "USD",
        action: str = "BUY",
        quantity: int = 0,
        order_type: str = "LMT",
        limit_price: Optional[float] = None,
        time_in_force: str = "DAY",
        outside_rth: bool = False,
        stop_loss: float = 0.0,
    ) -> str:
        try:
            _enforce_guardrails(
                symbol, action, quantity, order_type, limit_price, stop_loss
            )
            client = _build_trade_client()
            order = _build_order(
                client, symbol, currency, action, quantity, order_type,
                limit_price, time_in_force, outside_rth,
            )
            summary = f"{action.upper()} {quantity} {symbol} ({order_type.upper()}"
            if limit_price is not None:
                summary += f" @ {limit_price}"
            summary += f", stop loss @ {stop_loss})"

            if TIGER_DRY_RUN:
                preview = client.preview_order(order)
                return (
                    f"DRY RUN (TIGER_DRY_RUN=true): order NOT placed. Would place "
                    f"{summary}. Preview: {_preview_text(preview)}"
                )
            order_id = client.place_order(order)
            stop = _build_stop_loss_order(
                client, symbol, currency, action, quantity, stop_loss
            )
            stop_id = client.place_order(stop)
            return (
                f"Order placed successfully: {summary}. Order ID: {order_id}. "
                f"Stop-loss order ID: {stop_id}"
            )
        except Exception as exc:
            return f"Error placing order for {symbol}: {exc}"


class TigerPreviewOrderTool(BaseTool):
    name: str = "tiger_preview_order"
    description: str = "Preview an order on Tiger Broker without submitting it (cost/margin estimate)"
    args_schema: type[BaseModel] = TigerOrderInput

    def _run(
        self,
        symbol: str,
        currency: str = "USD",
        action: str = "BUY",
        quantity: int = 0,
        order_type: str = "LMT",
        limit_price: Optional[float] = None,
        time_in_force: str = "DAY",
        outside_rth: bool = False,
        stop_loss: float = 0.0,
    ) -> str:
        try:
            _enforce_guardrails(
                symbol, action, quantity, order_type, limit_price, stop_loss
            )
            client = _build_trade_client()
            order = _build_order(
                client, symbol, currency, action, quantity, order_type,
                limit_price, time_in_force, outside_rth,
            )
            preview = client.preview_order(order)
            return (
                f"Order preview: {_preview_text(preview)}. "
                f"Stop loss will be placed at {stop_loss} on execution."
            )
        except Exception as exc:
            return f"Error previewing order for {symbol}: {exc}"


class TigerCancelOrderInput(BaseModel):
    order_id: int = Field(..., description="Global order id returned by tiger_place_order")


class TigerCancelOrderTool(BaseTool):
    name: str = "tiger_cancel_order"
    description: str = "Cancel an open Tiger Broker order by its order id"
    args_schema: type[BaseModel] = TigerCancelOrderInput

    def _run(self, order_id: int) -> str:
        try:
            if TIGER_DRY_RUN:
                return (
                    f"DRY RUN: would cancel order {order_id}. Set "
                    f"TIGER_DRY_RUN=false to execute."
                )
            client = _build_trade_client()
            result = client.cancel_order(id=order_id)
            return f"Cancel requested for order {order_id}. Result: {result}"
        except Exception as exc:
            return f"Error cancelling order {order_id}: {exc}"


class TigerOrderStatusTool(BaseTool):
    name: str = "tiger_order_status"
    description: str = "Query the current status and fills of a Tiger Broker order by id"
    args_schema: type[BaseModel] = TigerCancelOrderInput

    def _run(self, order_id: int) -> str:
        try:
            client = _build_trade_client()
            order = client.get_order(id=order_id)
            if order is None:
                return f"No order found for id {order_id}"
            return (
                f"Order {order_id}: status={order.status}, action={order.action}, "
                f"quantity={order.quantity}, filled={order.filled}, "
                f"avg_fill_price={order.avg_fill_price}, limit_price={order.limit_price}"
            )
        except Exception as exc:
            return f"Error querying order {order_id}: {exc}"


def get_tiger_trade_tools() -> List[BaseTool]:
    """Return Tiger Broker order-execution tools for the Trading Agent."""
    return [
        TigerPlaceOrderTool(),
        TigerPreviewOrderTool(),
        TigerCancelOrderTool(),
        TigerOrderStatusTool(),
    ]
