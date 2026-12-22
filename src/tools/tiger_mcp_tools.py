"""Tiger Broker MCP tools wrapper for CrewAI integration.

Tiger MCP is a remote Streamable HTTP server (https://mcp.tigerfintech.com/mcp)
protected by OAuth 2.0. This module:

1. Registers an OAuth client and runs the authorization-code + PKCE flow
   (no client secret, ``token_endpoint_auth_method: none``). The token request
   must include ``resource=https://mcp.tigerfintech.com/mcp`` so the issued
   access token carries the MCP resource in its ``aud`` claim; without it the
   MCP server rejects the token with ``401 invalid_token``.
2. Caches the access/refresh tokens in a local JSON file so the flow only
   runs once. Refresh tokens rotate on use.
3. Connects to the remote MCP endpoint over Streamable HTTP with a Bearer
   token and calls the requested tool.

The OAuth flow is interactive on first use: it opens/prints an authorization
URL and waits for the redirect (or a pasted URL) to capture the auth code.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from crewai.tools import BaseTool
from pydantic import BaseModel, Field

TIGER_MCP_URL = os.getenv("TIGER_MCP_URL", "https://mcp.tigerfintech.com/mcp")
TIGER_OAUTH_SERVER = os.getenv(
    "TIGER_OAUTH_SERVER", "https://openapi-oauth2.tigerfintech.com"
)
TIGER_OAUTH_REGISTER_URL = f"{TIGER_OAUTH_SERVER}/oauth2/register"
TIGER_OAUTH_AUTHORIZE_URL = f"{TIGER_OAUTH_SERVER}/oauth2/authorize"
TIGER_OAUTH_TOKEN_URL = f"{TIGER_OAUTH_SERVER}/oauth2/token"
TIGER_REDIRECT_URI = "http://localhost:3000/callback"
TIGER_OAUTH_SCOPES = os.getenv(
    "TIGER_MCP_SCOPES",
    "api.quote:read api.news:read api.basic:read api.account:read api.trade:read",
)

# Cache file lives in the project root and is gitignored.
_TOKEN_FILE = Path(__file__).resolve().parent.parent.parent / ".tiger_mcp_tokens.json"
_CLIENT_ID = "trading-research-agents"
# Optional pre-registered OAuth client id (public client, no secret).
TIGER_CLIENT_ID = os.getenv("TIGER_CLIENT_ID", "").strip()


class TigerMarketDataInput(BaseModel):
    symbols: str = Field(..., description="Comma-separated symbols, e.g. 'AAPL,MSFT' (max 50)")
    sec_type: str = Field(default="STK", description="STK, OPT, FUT, or CC")
    include_hour_trading: bool = Field(
        default=True, description="Include pre/after-hours prices for STK when permitted"
    )


class TigerPositionsInput(BaseModel):
    account: Optional[str] = Field(default=None, description="Authorized account number (optional when single account)")
    symbol: Optional[str] = Field(default=None, description="Filter by symbol")
    sec_type: str = Field(default="STK", description="STK, OPT, FUT, or FUND")
    market: Optional[str] = Field(default=None, description="US, HK, or CN")


class TigerAccountInfoInput(BaseModel):
    account: Optional[str] = Field(default=None, description="Authorized account number (optional when single account)")
    base_currency: Optional[str] = Field(
        default=None, description="Reporting currency (ALL, USD, HKD, CNH, SGD, ...)"
    )


class TigerSearchSymbolsInput(BaseModel):
    query: str = Field(..., description="Company name, product name, or code to search")
    limit: int = Field(default=10, description="Max results (default 10, max 30)")


def _load_tokens() -> Dict[str, Any]:
    if not _TOKEN_FILE.exists():
        return {}
    try:
        return json.loads(_TOKEN_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _save_tokens(data: Dict[str, Any]) -> None:
    _TOKEN_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _register_client() -> str:
    """Dynamically register an OAuth client, returning its client_id."""
    payload = {
        "client_name": _CLIENT_ID,
        "redirect_uris": [TIGER_REDIRECT_URI],
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "scope": TIGER_OAUTH_SCOPES,
    }
    resp = httpx.post(TIGER_OAUTH_REGISTER_URL, json=payload, timeout=30.0)
    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"OAuth client registration failed: {resp.status_code} {resp.text}"
        )
    client_id = resp.json().get("client_id")
    if not client_id:
        raise RuntimeError(f"OAuth registration missing client_id: {resp.text}")
    return client_id


class _CallbackHandler(BaseHTTPRequestHandler):
    """Capture the OAuth redirect (code query param) on localhost."""

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        self.server.captured = query.get("code", [None])[0]  # type: ignore[attr-defined]
        body = b"Tiger authorization received. You may close this tab."
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass


def _capture_auth_code(url: str) -> Optional[str]:
    """Open the authorize URL and capture the returned authorization code.

    Tries a localhost callback server first (works when the browser runs on
    the same machine), then falls back to asking the user to paste the
    redirected URL (needed when the browser is remote).
    """
    server: Optional[HTTPServer] = None
    try:
        server = HTTPServer(("127.0.0.1", 3000), _CallbackHandler)
        server.captured = None  # type: ignore[attr-defined]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
    except OSError:
        server = None

    try:
        try:
            webbrowser.open(url)
        except Exception:
            pass

        if server is not None:
            deadline = time.time() + 300
            while time.time() < deadline and server.captured is None:  # type: ignore[attr-defined]
                time.sleep(0.5)
            if server.captured:  # type: ignore[attr-defined]
                return server.captured  # type: ignore[attr-defined]

        print("\nThe local redirect was not received (browser may be on another machine).")
        print("If you approved access, copy the FULL redirected URL from the address bar.")
        try:
            pasted = input("Paste the redirected URL (or press Enter to cancel): ").strip()
        except EOFError:
            pasted = ""
        if pasted:
            query = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
            return query.get("code", [None])[0]
        return None
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()


def _authorization_code_flow(client_id: str) -> Dict[str, Any]:
    """Run the authorization-code + PKCE flow to obtain tokens."""
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode()).digest()
    ).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": TIGER_REDIRECT_URI,
        "scope": TIGER_OAUTH_SCOPES,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "resource": TIGER_MCP_URL,
        "state": state,
    }
    url = TIGER_OAUTH_AUTHORIZE_URL + "?" + urllib.parse.urlencode(params)

    print("\n" + "=" * 60, flush=True)
    print("Tiger MCP authorization required", flush=True)
    print("=" * 60, flush=True)
    print(f"Open this URL in your browser and approve access:\n\n   {url}\n", flush=True)
    print("After approving, the browser redirects to localhost:3000/callback.", flush=True)
    print("=" * 60 + "\n", flush=True)

    code = _capture_auth_code(url)
    if not code:
        raise RuntimeError("No authorization code obtained.")

    resp = httpx.post(
        TIGER_OAUTH_TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": TIGER_REDIRECT_URI,
            "client_id": client_id,
            "code_verifier": code_verifier,
            "resource": TIGER_MCP_URL,
        },
        timeout=30.0,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Token exchange failed: {resp.status_code} {resp.text}")
    return resp.json()


def _refresh_access_token(client_id: str, refresh_token: str) -> Dict[str, Any]:
    resp = httpx.post(
        TIGER_OAUTH_TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "resource": TIGER_MCP_URL,
        },
        timeout=30.0,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Token refresh failed: {resp.status_code} {resp.text}")
    return resp.json()


def _get_access_token() -> str:
    """Return a valid Bearer access token, refreshing or re-authorizing as needed."""
    cache = _load_tokens()
    client_id = TIGER_CLIENT_ID or cache.get("client_id")

    if client_id and cache.get("access_token"):
        expires_at = cache.get("expires_at", 0)
        if time.time() < expires_at - 60:
            return cache["access_token"]
        if cache.get("refresh_token"):
            try:
                tokens = _refresh_access_token(client_id, cache["refresh_token"])
                return _persist_token_response(client_id, tokens)
            except RuntimeError:
                pass  # fall through to re-authorization

    if not client_id:
        client_id = _register_client()
    cache["client_id"] = client_id
    _save_tokens(cache)

    tokens = _authorization_code_flow(client_id)
    return _persist_token_response(client_id, tokens)


def _persist_token_response(client_id: str, tokens: Dict[str, Any]) -> str:
    expires_in = int(tokens.get("expires_in", 3600))
    cache = {
        "client_id": client_id,
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token"),
        "expires_at": time.time() + expires_in,
    }
    _save_tokens(cache)
    return tokens["access_token"]


async def _call_mcp_tool(tool_name: str, arguments: Dict[str, Any]) -> str:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    token = _get_access_token()
    client = httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx.Timeout(30.0, read=300.0),
    )
    async with client:
        async with streamable_http_client(TIGER_MCP_URL, http_client=client) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                return _extract_text(result)


def _extract_text(result) -> str:
    content = getattr(result, "content", None)
    if not content:
        return str(result)
    parts = []
    for item in content:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(text)
        else:
            parts.append(str(item))
    return "\n".join(parts)


def _run_mcp_tool(tool_name: str, arguments: Dict[str, Any]) -> str:
    return asyncio.run(_call_mcp_tool(tool_name, arguments))


class TigerMarketDataTool(BaseTool):
    name: str = "tiger_market_data"
    description: str = "Fetch the latest quote (price, volume, bid/ask) for one or more symbols from Tiger Broker"
    args_schema: type[BaseModel] = TigerMarketDataInput

    def _run(
        self,
        symbols: str,
        sec_type: str = "STK",
        include_hour_trading: bool = True,
    ) -> str:
        try:
            return _run_mcp_tool(
                "get_quote",
                {
                    "symbols": symbols,
                    "sec_type": sec_type,
                    "include_hour_trading": include_hour_trading,
                },
            )
        except Exception as exc:
            return f"Error fetching quote for {symbols}: {exc}"


class TigerPositionsTool(BaseTool):
    name: str = "tiger_positions"
    description: str = "List current holdings/positions for an authorized Tiger Broker account"
    args_schema: type[BaseModel] = TigerPositionsInput

    def _run(
        self,
        account: Optional[str] = None,
        symbol: Optional[str] = None,
        sec_type: str = "STK",
        market: Optional[str] = None,
    ) -> str:
        try:
            payload: Dict[str, Any] = {"sec_type": sec_type}
            if account:
                payload["account"] = account
            if symbol:
                payload["symbol"] = symbol
            if market:
                payload["market"] = market
            return _run_mcp_tool("get_positions", payload)
        except Exception as exc:
            return f"Error fetching positions: {exc}"


class TigerAccountInfoTool(BaseTool):
    name: str = "tiger_account_info"
    description: str = "Get the current account asset snapshot (balance, buying power) from Tiger Broker"
    args_schema: type[BaseModel] = TigerAccountInfoInput

    def _run(self, account: Optional[str] = None, base_currency: Optional[str] = None) -> str:
        try:
            payload: Dict[str, Any] = {}
            if account:
                payload["account"] = account
            if base_currency:
                payload["base_currency"] = base_currency
            return _run_mcp_tool("get_assets", payload)
        except Exception as exc:
            return f"Error fetching account info: {exc}"


class TigerSearchSymbolsTool(BaseTool):
    name: str = "tiger_search_symbols"
    description: str = "Search Tiger Broker symbols by company name, product name, or code"
    args_schema: type[BaseModel] = TigerSearchSymbolsInput

    def _run(self, query: str, limit: int = 10) -> str:
        try:
            return _run_mcp_tool("search_symbols", {"query": query, "limit": limit})
        except Exception as exc:
            return f"Error searching symbols for {query}: {exc}"


def get_tiger_tools() -> List[BaseTool]:
    """Return all Tiger Broker MCP tools (read-only market data and account)."""
    return [
        TigerMarketDataTool(),
        TigerPositionsTool(),
        TigerAccountInfoTool(),
        TigerSearchSymbolsTool(),
    ]


async def _list_tools() -> List[Dict[str, Any]]:
    """Discover the tools exposed by the remote Tiger MCP server (for diagnostics)."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    token = _get_access_token()
    client = httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx.Timeout(30.0, read=300.0),
    )
    async with client:
        async with streamable_http_client(TIGER_MCP_URL, http_client=client) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                return [t.model_dump() for t in result.tools]


if __name__ == "__main__":
    tools = asyncio.run(_list_tools())
    for tool in tools:
        print(f"name={tool['name']}")
        print(f"  description={tool.get('description', '')}")
        print(f"  inputSchema={json.dumps(tool.get('inputSchema', {}), indent=2)}")
