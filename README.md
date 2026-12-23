# Trading & Research Agents

A [CrewAI](https://crewai.com)-based multi-agent system that runs **multiple config-driven Research Agents** alongside a **Trading Analyst Agent**, integrated with the **Tiger Broker MCP server** for live market data and account/portfolio information.

The system takes a stock symbol, produces research briefs from several specialist researchers (each defined in `config/agents.yaml`), lets the trading analyst **choose** the most relevant brief, validates it against live Tiger Broker data, and outputs a concrete **buy / sell / hold** recommendation with supporting evidence.

---

## Table of Contents

1. [Overview](#overview)
2. [How the Agents Work](#how-the-agents-work)
3. [Architecture](#architecture)
4. [Project Structure](#project-structure)
5. [Prerequisites](#prerequisites)
6. [Setup](#setup)
7. [Tiger MCP Configuration](#tiger-mcp-configuration)
8. [Trading guardrails](#trading-guardrails)
9. [Running](#running)
10. [Tracing](#tracing)
11. [Configuration Files](#configuration-files)
12. [Troubleshooting](#troubleshooting)

---

## Overview

The crew runs multiple research agents in parallel, then a single trading analyst
(`Process.sequential`):

```
┌──────────────────────┐
│  Research Agents     │
│  (from config, e.g.  │
│   Equity Screener /  │
│   DCF / Risk /       │
│   Earnings /         │
│   Portfolio /        │
│   Technical)         │
└──────────┬───────────┘
           │  one brief each
           ▼
┌──────────────────────────────┐     ┌──────────────────────────────┐
│  Portfolio & Trading Analyst │ ──▶ │  Tiger Broker live quote,    │
│  (chooses a researcher)      │     │  positions, account + orders │
└──────────────────────────────┘     └──────────────────────────────┘
           │                              │
           ▼                              ▼
   Selected thesis + rationale    Concrete recommendation
                                  (BUY / SELL / HOLD, possibly an order)
```

Every research agent's system prompt (role/goal/backstory) is read from
`config/agents.yaml` under `research_agents`, so adding a researcher is a config-only
change. The trading analyst receives all briefs and picks the most relevant one to
reason on, then validates it against live Tiger Broker data.

---

## How the Agents Work

### 1. Research Agents — `src/agents/research_agent.py`

Research agents are **config-driven**: each entry under `research_agents` in
`config/agents.yaml` becomes one CrewAI Agent whose role/goal/backstory is its system
prompt and whose `task_description` / `expected_output` drive its task instructions.
The default profiles are six specialist researchers, each named for a famous
investment manager and following that manager's strategy. They run **in
parallel** (`async_execution=True` on research tasks); the trading analyst
runs after all briefs complete:

| Researcher | Manager — Strategy |
|-----------|--------------------|
| `equity_screener` | **Warren Buffett — Value & Moat Screening**: top-10 stock screen (P/E vs sector, growth, D/E, dividends, moat, targets, risk) |
| `dcf_valuator` | **Benjamin Graham — Intrinsic Value (DCF) Analysis**: DCF deep dive (projections, WACC, terminal value, sensitivity) |
| `risk_analyst` | **Ray Dalio — All-Weather Portfolio Risk**: correlation, concentration, stress test, hedging |
| `earnings_analyst` | **Peter Lynch — Earnings & Growth (GARP) Research**: pre-earnings breakdown (beat/miss, consensus, implied move, play call) |
| `portfolio_strategist` | **David Swensen — Endowment Portfolio Construction**: allocation, ETFs, IPS, rebalancing |
| `quant_technical` | **Jim Simons — Quantitative & Technical Analysis**: trends, indicators, patterns, entry/stop/target |

Each research agent is wired to the **read-only Tiger MCP tools** via
`get_tiger_tools()` — live quotes (`tiger_market_data`), positions
(`tiger_positions`), account info (`tiger_account_info`), and symbol search
(`tiger_search_symbols`) — so it can pull current market data to ground its analysis.
It combines that data with the LLM's reasoning to produce a *concise, structured*
brief rather than a raw data dump. Each brief includes:

- Specialty analysis (technical / fundamental / sentiment)
- A directional bias — **bullish / bearish / neutral** — with rationale

Add, remove, or rename researchers in `config/agents.yaml`; the runtime builds one
agent (and one task) per entry. Research agents do **not** delegate
(`allow_delegation=False`) and always run before the trading analyst. All briefs are
passed to the trading analyst, which chooses the most relevant one.

### 2. Trading Analyst Agent — `src/agents/trading_agent.py`

**Role:** Portfolio & Trading Analyst
**Goal:** Analyze the portfolio and current market state through Tiger Broker and
produce a concrete trade recommendation grounded in the research brief, while
respecting risk limits and account constraints.

The trading analyst is **attached to the live Tiger Broker tools** — the same read-only
MCP tools via `get_tiger_tools()` as the research agents, plus the order-execution tools
via `get_tiger_trade_tools()`. It is expected to *call these tools itself* during the
task to gather hard evidence and act:

| It can ask Tiger Broker for... | Using the tool |
|--------------------------------|----------------|
| Latest real-time quote(s) | `tiger_market_data` → MCP `get_quote` |
| Current account holdings | `tiger_positions` → MCP `get_positions` |
| Account balance / buying power | `tiger_account_info` → MCP `get_assets` |
| Resolve a name/ticker | `tiger_search_symbols` → MCP `search_symbols` |

Its output contract (defined by `create_trading_task`) is:

- A clear **buy / sell / hold** recommendation
- Supporting live price, position, and account context
- A risk assessment and the reason for the recommendation

> **Two data paths.** Tiger's *MCP* server exposes only read tools (all OAuth
> scopes are `:read`), so it provides quotes, positions, and account data only.
> **Order execution** goes through Tiger's *OpenAPI REST* gateway (the official
> `tigeropen` SDK) via `src/tools/tiger_trade_tools.py`, which is wired only to the
> trading analyst. Research agents get the read-only MCP tools but never place orders.
> Execution is **off by default** (`TIGER_DRY_RUN=true` previews orders instead of
> submitting them).

### The hand-off between them

```
Research brief (qualitative)
   ├─ current price / movement
   ├─ news + sentiment
   ├─ fundamentals
   └─ bias: bullish / bearish / neutral
              │
              ▼  passed as research_context
Trading Analyst (quantitative validation)
   ├─ tiger_market_data   → confirm live price vs. brief
   ├─ tiger_positions     → existing exposure?
   ├─ tiger_account_info  → capacity / buying power?
   └─ tiger_search_symbols→ resolve symbol if needed
              │
              ▼
   BUY / SELL / HOLD recommendation + rationale + risk note
```

---

## Architecture

For the full architecture — detailed diagrams (component, sequence, tool-routing, and data
flow), how CrewAI glues agents/tasks together, and the rationale behind each design choice —
see [`ARCHITECTURE.md`](ARCHITECTURE.md).

---

## Project Structure

```
trading-research-agents/
├── config/
│   ├── agents.yaml          # Declarative agent roles/goals/backstories
│   └── tasks.yaml           # Declarative task templates
├── src/
│   ├── main.py              # Entry point: builds crew and runs it
│   ├── agents/
│   │   ├── research_agent.py   # Research agent factory
│   │   └── trading_agent.py    # Trading analyst agent factory
│   ├── tasks/
│   │   └── research_task.py    # Research + trading task factories
│   └── tools/
│       ├── tiger_mcp_tools.py    # CrewAI tools wrapping Tiger MCP (read-only)
│       └── tiger_trade_tools.py  # CrewAI tools wrapping Tiger OpenAPI (orders)
├── scripts/
│   └── tiger_auth.py        # One-time OAuth authorization helper
├── tests/                     # pytest suite (agents, tasks, tools, guardrails, CLI)
├── mcp_config.json          # Tiger Broker MCP server reference
├── .env.example             # Environment variable template
├── pyproject.toml           # Package/dependency config
└── README.md
```

---

## Prerequisites

- Python >= 3.10
- A Tiger Broker account with MCP access
- An OpenAI API key (used by the CrewAI agents' LLM)

No Node.js or `npx` is required — Tiger MCP is a remote Streamable HTTP server, not an
npm package.

---

## Setup

The steps are the same on all platforms; only the activation command differs.

### Windows (PowerShell)

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install the package and dependencies
pip install -e .

# 3. Create your environment file from the template
Copy-Item .env.example .env

# 4. Edit .env with your real credentials (see below)
```

### Linux / macOS (bash) — full quick start from a fresh checkout

```bash
# 1. Clone the repository
git clone https://github.com/piyush-personalProject/trade-research-agents.git
cd trade-research-agents

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install the package and dependencies
pip install -e .

# 4. Create your environment file from the template
cp .env.example .env
# Edit .env with your real credentials (see below). Start safely with:
#   TIGER_ENVIRONMENT=SANDBOX
#   TIGER_DRY_RUN=true

# 5. One-time Tiger MCP OAuth authorization (opens a browser; approve access)
python scripts/tiger_auth.py
# If the browser is remote/headless, paste the redirected
# localhost:3000/callback?code=... URL when prompted.

# 6. (optional) enable CrewAI trace upload
.venv/bin/crewai traces enable

# 7. Run
python -m src.main NVDA
```

---

## Tiger MCP Configuration

Tiger Broker's MCP server is a **remote Streamable HTTP** endpoint at
`https://mcp.tigerfintech.com/mcp`, protected by **OAuth 2.0** (authorization-code +
PKCE, public client, no secret). The Python wrapper in `src/tools/tiger_mcp_tools.py`
handles client registration, the OAuth flow, token caching, and automatic token refresh.

### 1. Credentials — `.env`

Actual secrets live in `.env` (never commit this file; it is git-ignored). Copy
`.env.example` and fill in:

| Variable | Description |
|----------|-------------|
| `OPENAI_API_KEY` | OpenAI key used by the agents' LLM |
| `TIGER_API_KEY` | Tiger Broker API key (OpenAPI REST auth; not used by MCP) |
| `TIGER_API_SECRET` | Tiger Broker API secret (OpenAPI REST auth; not used by MCP) |
| `TIGER_ACCOUNT_NUMBER` | Your Tiger Broker account number |
| `TIGER_ENVIRONMENT` | `PROD` (live) or `SANDBOX` (paper) |
| `TIGER_CLIENT_ID` | Optional pre-registered OAuth client id (public client). If empty, the app auto-registers one on first run. |
| `TIGER_TIGER_ID` | Tiger developer app id (required for order placement) |
| `TIGER_PRIVATE_KEY` | RSA private key for OpenAPI signing (PEM, path, or base64) |
| `TIGER_DRY_RUN` | `true` (default) = preview orders only; `false` = place live orders |
| `TIGER_MAX_ORDER_NOTIONAL` | Per-order notional cap in dollars (default `10000`) |

### 2. One-time OAuth authorization

The first time the tools are used, Tiger requires interactive approval. Run:

**Windows (PowerShell):**

```powershell
.venv\Scripts\python.exe scripts\tiger_auth.py
```

**Linux / macOS (bash):**

```bash
.venv/bin/python scripts/tiger_auth.py
```

This prints an authorization URL. Open it, approve access, and (if the browser is not
on the same machine) paste the redirected `localhost:3000/callback?code=...` URL when
prompted. The resulting tokens are cached in `.tiger_mcp_tokens.json` (git-ignored) and
refreshed automatically thereafter. Re-run with `--reset` to force a fresh authorization.

### 3. Tools exposed to the agents

`src/tools/tiger_mcp_tools.py` defines four read-only CrewAI tools backed by the remote
MCP server:

| Tool | Name | MCP endpoint | Purpose |
|------|------|--------------|---------|
| `TigerMarketDataTool` | `tiger_market_data` | `get_quote` | Latest quote/price for one or more symbols |
| `TigerPositionsTool` | `tiger_positions` | `get_positions` | Current holdings/positions |
| `TigerAccountInfoTool` | `tiger_account_info` | `get_assets` | Account asset snapshot (balance, buying power) |
| `TigerSearchSymbolsTool` | `tiger_search_symbols` | `search_symbols` | Resolve company/product names to symbols |

`src/tools/tiger_trade_tools.py` adds four order-execution tools backed by Tiger's
OpenAPI REST gateway (the `tigeropen` SDK):

| Tool | Name | OpenAPI call | Purpose |
|------|------|--------------|---------|
| `TigerPlaceOrderTool` | `tiger_place_order` | `place_order` | Submit a BUY/SELL market or limit order |
| `TigerPreviewOrderTool` | `tiger_preview_order` | `preview_order` | Preview an order without submitting |
| `TigerCancelOrderTool` | `tiger_cancel_order` | `cancel_order` | Cancel an open order by id |
| `TigerOrderStatusTool` | `tiger_order_status` | `get_order` | Query order status/fills |

The read-only MCP tools are attached to **both** the research agents (via
`get_tiger_tools()` in `src/agents/research_agent.py`) and the Trading Analyst. The
order tools are attached **only** to the Trading Analyst via `get_tiger_trade_tools()`
in `src/agents/trading_agent.py`. Research agents have no order tools and cannot place
orders.

---

## Trading guardrails

Before any order is previewed or placed, hard code-level checks run in
`src/tools/guardrails.py` (enforced in `src/tools/tiger_trade_tools.py`):

- **Max order notional** — an order whose value exceeds `$10,000`
  (`TIGER_MAX_ORDER_NOTIONAL`) is rejected.
- **Mandatory stop loss** — every BUY/SELL order must include a `stop_loss` price on
  the correct side of the entry; on live placement a stop-loss order is submitted
  automatically on the opposite side.
- **No leveraged ETFs** — leveraged/inverse ETF tickers (e.g. `TQQQ`, `SOXL`, `UPRO`)
  and `2x`/`3x`/`4x`/`5x` multipliers are rejected.

These are code-level checks, not prompt suggestions, so a misbehaving agent cannot
exceed them.

---

## Running

The command is the same on both platforms (use `python3` on Linux if `python` is not
aliased):

```bash
# Use the default symbol (AAPL)
python -m src.main

# Specify a symbol
python -m src.main TSLA

# Run only specific research agents (omit --agents to run all)
python -m src.main NVDA --agents risk_analyst,quant_technical

# Research only, skip the trading analyst
python -m src.main NVDA --agents risk_analyst --no-trading

# Research execution: parallel is default (config/agents.yaml `execution:`)
python -m src.main NVDA --sequential   # one researcher after another
python -m src.main NVDA --parallel     # force parallel
```

Precedence: CLI flag > watchlist per-symbol `execution:` >
`config/agents.yaml` top-level `execution:` > parallel default. Sequential
helps with LLM/broker rate limits and debugging; parallel is faster.

Valid `--agents` names are the `research_agents` keys in `config/agents.yaml`:
`equity_screener`, `dcf_valuator`, `risk_analyst`, `earnings_analyst`,
`portfolio_strategist`, `quant_technical`.

The crew runs research first, then trading, and prints the final result.

---

## Model tiering (cost control)

Researchers run on a cheap/fast model, the trading analyst on a strong
model — configured in `config/agents.yaml`:

```yaml
models:
  research: gpt-4o-mini   # default for researchers
  trading: gpt-4o         # trading analyst
research_agents:
  dcf_valuator:
    model: gpt-4o         # per-agent override (maths/judgement-heavy)
```

Precedence: per-agent `model:` > env `RESEARCH_MODEL` / `TRADING_MODEL` >
`models:` tier > CrewAI default. OpenAI prompt caching is automatic for
repeated prompt prefixes; no code needed.

## Scheduled watchlist runs

Run agents frequently for several symbols with one command:

```bash
python scripts/run_watchlist.py           # one-shot, skips US holidays/weekends
python scripts/run_watchlist.py --force   # run anyway
python scripts/run_watchlist.py --interval-hours 4            # loop every 4 hours
python scripts/run_watchlist.py --interval-hours 4 --max-runs 6
```

Symbols, per-symbol agent filters, and trading-analyst opt-in live in
`config/watchlist.yaml` (research-only by default for unattended runs).
Reports are written to `reports/YYYY-MM-DD-HHMM-<SYMBOL>.md` (ET,
git-ignored, timestamped so intraday runs do not overwrite each other);
one symbol failing does not stop the rest, and the exit code is non-zero
if any symbol failed.

Schedule it either with loop mode above (process stays alive; Ctrl+C stops;
dies on reboot/logout) or with the OS scheduler calling the one-shot form.
Cron every 4 hours on macOS/Linux:

```cron
0 */4 * * 1-5 cd ~/trade-research-agents && .venv/bin/python scripts/run_watchlist.py >> watchlist.log 2>&1
```

On Windows use Task Scheduler (daily trigger, repeat every 4 hours, action
`.venv\Scripts\python.exe scripts\run_watchlist.py`). The machine must be
awake; each run costs LLM calls per symbol/agent, so trim per-symbol
`agents` in the watchlist for frequent intraday runs. Keep unattended runs
research-only until approval/audit guardrails are in place.

## Tracing

CrewAI built-in tracing is enabled (`tracing=True` on the `Crew` in `src/main.py`),
which records agent decisions, task timelines, tool calls, and LLM calls for each run.

```powershell
# One-time: opt in to trace collection
.venv\Scripts\crewai.exe traces enable

# Run the crew; a trace link is printed when it finishes
python -m src.main AMD
```

**Linux / macOS (bash):**

```bash
# One-time: opt in to trace collection
.venv/bin/crewai traces enable

# Run the crew; a trace link is printed when it finishes
python -m src.main AMD
```

Open the printed `View traces: <link>` URL to inspect the run in the CrewAI AMP
dashboard (`app.crewai.com`). Once `crewai traces enable` has been run (or you answer
`y` at the first-run prompt), every run uploads its trace automatically. Traces can be
viewed without a full account via the ephemeral link; run `crewai login` to tie traces
to a persistent account.

---

## Configuration Files

- `config/agents.yaml` — roles, goals, and backstories for both agents.
- `config/tasks.yaml` — task templates with `{symbol}` / `{research_context}` placeholders.

> These YAML files are provided as declarative reference. The runtime currently
> constructs agents/tasks in Python (`src/agents/`, `src/tasks/`). If you edit the YAML,
> keep it in sync with the Python factories (or wire the YAML into `src/main.py`).

---

## Tests

```bash
pip install -e ".[test]"
python -m pytest
```

The suite covers agent factories (including the `--agents` filter: default all,
subset, unknown-name error), task factories, tool wiring, trading guardrails, and
CLI parsing (`--agents` / `--no-trading`, crew execution mocked — no LLM or broker
calls).

## Troubleshooting

- **`Error fetching quote for ...` / `Error fetching account info: ...`** — the cached
  token is missing or expired. Re-run `scripts/tiger_auth.py` to re-authorize.
- **`Token refresh failed`** — the cached refresh token was revoked or rotated
  externally; run `scripts/tiger_auth.py --reset`.
- **OpenAI errors** — confirm `OPENAI_API_KEY` is set in `.env`.
- **`mcp` import errors** — run `pip install -e .` to install all declared dependencies.
- **`The 'tigeropen' package is not installed`** — run `pip install tigeropen` (or
  `pip install -e .`) to enable order placement.
- **`TIGER_TIGER_ID is not set`** — order placement requires your Tiger developer app
  id; add it to `.env`.
- **Order tools return `DRY RUN ...`** — `TIGER_DRY_RUN` defaults to `true`. Set it to
  `false` (and `TIGER_ENVIRONMENT=SANDBOX` first) to actually submit orders.
