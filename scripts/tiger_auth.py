"""One-time interactive Tiger MCP authorization.

Runs the OAuth 2.0 authorization-code + PKCE flow and caches the resulting
access/refresh tokens in ``.tiger_mcp_tokens.json`` so the CrewAI tools in
``src/tools/tiger_mcp_tools.py`` can use them without re-authorizing.

Usage:

    .venv\\Scripts\\python.exe scripts\\tiger_auth.py

Pass ``--reset`` to discard any cached token and re-authorize from scratch:

    .venv\\Scripts\\python.exe scripts\\tiger_auth.py --reset
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.tools.tiger_mcp_tools import _get_access_token, _TOKEN_FILE  # noqa: E402

if __name__ == "__main__":
    if "--reset" in sys.argv:
        if _TOKEN_FILE.exists():
            _TOKEN_FILE.unlink()
            print(f"Removed cached token file: {_TOKEN_FILE}")

    token = _get_access_token()
    print("\nTiger MCP authorization complete; tokens cached.")
    print(f"Cache file: {_TOKEN_FILE}")
