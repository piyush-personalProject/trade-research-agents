# Architecture

This document describes the system architecture of **Trading & Research Agents**: how the
pieces are composed, how [CrewAI](https://crewai.com) glues them together, and the reasoning
behind each design choice.

---

## Table of Contents

1. [High-level architecture](#high-level-architecture)
2. [Component breakdown](#component-breakdown)
3. [How CrewAI glues the pieces together](#how-crewai-glues-the-pieces-together)
4. [End-to-end flow (sequence)](#end-to-end-flow-sequence)
5. [Tool routing](#tool-routing)
6. [Design decisions and rationale](#design-decisions-and-rationale)
7. [Data flow between agents](#data-flow-between-agents)
8. [Execution safety model](#execution-safety-model)
9. [Extending the system](#extending-the-system)

---

## High-level architecture

```mermaid
flowchart TB
    subgraph Config["Declarative configuration"]
        AY["config/agents.yaml<br/>research_agents + trading_agent"]
        TY["config/tasks.yaml<br/>task templates (fallback)"]
    end

    subgraph Inputs["Inputs"]
        CLI["CLI<br/>python -m src.main AAPL [--agents a,b] [--no-trading]"]
        ENV[".env<br/>secrets + flags"]
    end

    subgraph Factories["Factory layer (src/)"]
        RAF["src/agents/research_agent.py<br/>create_research_agents(only=...)"]
        TAF["src/agents/trading_agent.py<br/>create_trading_agent()"]
        TKF["src/tasks/research_task.py<br/>create_research_tasks() / create_trading_task()"]
    end

    subgraph CrewAI["CrewAI orchestration (src/main.py)"]
        CREW["Crew<br/>Process.sequential · tracing · verbose"]
        RAG["Research Agents<br/>(one per agents.yaml entry)"]
        TAG["Portfolio & Trading Analyst"]
        TASKS["Research Tasks → Trading Task<br/>(trading task gets context = briefs)"]
    end

    subgraph Tools["Tool layer"]
        MCP["tiger_mcp_tools.py<br/>read-only: quote / positions / account / search"]
        OAPI["tiger_trade_tools.py<br/>orders: place / preview / cancel / status"]
    end

    subgraph External["External systems"]
        LLM["LLM provider<br/>(OpenAI)"]
        TMCP["Tiger MCP server<br/>Streamable HTTP + OAuth 2.0 PKCE"]
        TOPI["Tiger OpenAPI REST<br/>tigeropen SDK, RSA-signed"]
    end

    CLI --> CREW
    ENV --> MCP
    ENV --> OAPI

    AY --> RAF
    AY --> TAF
    TY --> TKF

    RAF --> RAG
    TAF --> TAG
    TKF --> TASKS

    CREW --> RAG
    CREW --> TAG
    CREW --> TASKS

    MCP --> TMCP
    OAPI --> TOPI

    RAG -. "tools (read-only)" .-> MCP
    TAG -. "tools (read-only)" .-> MCP
    TAG -. "tools (orders)" .-> OAPI
    RAG -. "llm" .-> LLM
    TAG -. "llm" .-> LLM
```

**Summary of the diagram:** the entry point (`src/main.py`) reads declarative agent/task
config, instantiates agents and tasks through the factory modules, wires them into a single
CrewAI `Crew`, and runs it. The `Crew` is the only orchestration layer — it schedules tasks
and manages the shared LLM and tools. Tools are split across two modules reflecting Tiger's
two distinct API surfaces (read-only MCP vs. order-execution OpenAPI).

---

## Component breakdown

### 0. `scripts/run_watchlist.py` + `src/watchlist.py` — scheduled runs

`config/watchlist.yaml` lists symbols with optional per-symbol `agents`
filters and a `trading` opt-in (research-only by default).
`run_watchlist()` skips NYSE holidays/weekends (ET calendar) unless
`--force`, runs `src.main.run()` per symbol, writes
`reports/YYYY-MM-DD-HHMM-<SYMBOL>.md`, and isolates per-symbol failures.
Runs one-shot under cron / Task Scheduler, or in loop mode
(`--interval-hours 4 [--max-runs N]`) for frequent intraday runs.

### 1. `src/main.py` — orchestration entry point

`run(symbol, only_agents=None, include_trading=True)` does everything: loads environment,
builds agents, builds tasks, assembles a `Crew`, and calls `kickoff()`. The CLI
(`python -m src.main [SYMBOL] [--agents name,...] [--no-trading]`) parses arguments with
`argparse`: with no `--agents` filter all research agents run; `--agents` runs only the
named `research_agents` profiles from `config/agents.yaml` (unknown names exit with the
valid list, before any LLM call); `--no-trading` skips the trading analyst for
research-only runs.

```python
crew = Crew(
    agents=agents,  # selected research agents (+ trading analyst unless --no-trading)
    tasks=tasks,    # their tasks, trading task last with research tasks as context
    process=Process.sequential,
    tracing=True,
    verbose=True,
)
result = crew.kickoff()
```

Key facts:

- **One crew, many agents.** All research agents and the trading analyst live in a single
  `Crew`. There is no manual loop or custom scheduler — CrewAI drives execution.
- **`Process.sequential` + parallel research.** Research tasks carry `async_execution` from the execution mode
  (`config/agents.yaml` `execution: parallel|sequential`, default parallel;
  CLI `--parallel`/`--sequential` and watchlist per-symbol `execution:`
  override), so by default the six manager-strategy researchers (Buffett,
  Graham, Dalio, Lynch, Swensen, Simons — see `config/agents.yaml` roles) run
  concurrently; the trading task runs after all briefs complete and receives
  them via its `context`.

### 2. `src/agents/research_agent.py` — config-driven research agents

`load_research_agent_configs()` reads `config/agents.yaml` under `research_agents`, and
`create_research_agents(only=None)` builds one `Agent` per entry — or only the profiles
named in `only` (the `--agents` filter); unknown names raise `ValueError` listing valid
names. `only=None`/empty builds all profiles.
Each agent gets:

- `role` / `goal` / `backstory` — its system prompt (the "persona").
- `tools=get_tiger_tools()` — the **read-only** Tiger MCP tools.
- `allow_delegation=False` — agents never spawn sub-crews.

Adding a researcher is a YAML-only change: no Python edits are required.

### 3. `src/agents/trading_agent.py` — the decision/execution agent

`create_trading_agent()` returns the single "Portfolio & Trading Analyst" agent
(`src/agents/trading_agent.py:9-29`). It is the **only** agent that receives order-execution
tools:

```python
tools=get_tiger_tools() + get_tiger_trade_tools(),
```

It can read market/account data and place, preview, cancel, or query orders.

### 4. `src/tasks/research_task.py` — task factory

- `create_research_tasks()` builds one `Task` per research agent, pulling each agent's
  `task_description` / `expected_output` from `agents.yaml` (falling back to a generic
  template) (`src/tasks/research_task.py:42-68`). Each task has a `callback` that prints the
  brief as soon as it completes.
- `create_trading_task()` builds the trading task with `context=research_tasks`
  (`src/tasks/research_task.py:71-102`), which is the CrewAI mechanism that feeds all
  research briefs into the trading task's prompt.

### 5. `src/tools/tiger_mcp_tools.py` — read-only MCP bridge

Wraps four remote MCP tools as CrewAI `BaseTool` subclasses, handling OAuth 2.0
(authorization-code + PKCE), token caching, refresh, and the Streamable HTTP calls
(`src/tools/tiger_mcp_tools.py:324-409`).

### 6. `src/tools/tiger_trade_tools.py` — order-execution bridge

Wraps Tiger's OpenAPI REST gateway via the `tigeropen` SDK, exposing four order tools
(`src/tools/tiger_trade_tools.py:276-283`). Placement is **off by default** via
`TIGER_DRY_RUN`.

---

## How CrewAI glues the pieces together

CrewAI's composition model is three primitives — **Agent**, **Task**, **Crew** — plus
`kickoff()`. This project maps onto them as follows.

| CrewAI primitive | What it holds | Where it is set here |
|---|---|---|
| `Agent` | identity (`role`/`goal`/`backstory`), an `llm`, a list of `tools`, and behavior flags (`verbose`, `allow_delegation`) | `src/agents/research_agent.py`, `src/agents/trading_agent.py` |
| `Task` | a `description` (instructions), an `expected_output` contract, the `agent` assigned to run it, an optional `context` (prior tasks whose outputs are injected), and an optional `callback` | `src/tasks/research_task.py` |
| `Crew` | the combined `agents` + `tasks`, a `process` (execution strategy), and observability flags (`tracing`, `verbose`) | `src/main.py:30-36` |

The critical glue points are:

1. **Agent ↔ Task binding.** Every `Task` names exactly one `agent`. CrewAI runs the task by
   prompting that agent with the task `description` and returning the agent's output.

2. **`context` = the hand-off.** The trading task declares `context=research_tasks`, so
   CrewAI serializes every prior research task's output into the trading task's prompt. That
   is the entire "researchers → analyst" data flow; there is no custom message passing.

3. **Tools as a capability surface.** `Agent.tools` is a list of `BaseTool` instances. During
   a task, the LLM decides to invoke a tool by name; CrewAI executes the `_run()` method and
   feeds the result back into the conversation. Because research agents and the trading agent
   receive **different** tool lists, CrewAI also enforces the permission boundary (read-only
   vs. order execution).

4. **`Process.sequential` with `async_execution` research tasks.** Research
   tasks run in parallel; CrewAI awaits all of them before the trading task,
   which therefore always has a complete `context`.

5. **`kickoff()`.** The single entry call that starts execution and returns the final task's
   output (the trade decision).

---

## End-to-end flow (sequence)

```mermaid
sequenceDiagram
    participant U as User (CLI)
    participant M as src/main.py
    participant C as CrewAI Crew
    participant R as Research Agents (xN)
    participant T as Trading Analyst
    participant TM as Tiger MCP (read-only)
    participant TO as Tiger OpenAPI (orders)

    U->>M: python -m src.main AAPL
    M->>M: load_dotenv() + build agents/tasks from config
    M->>C: Crew(...).kickoff()

    par research tasks in parallel (async_execution)
        C->>R: run research task (description from agents.yaml)
        R->>TM: tiger_market_data / tiger_positions / tiger_account_info
        TM-->>R: live market/account data
        R-->>C: research brief (callback prints it)
    end

    C->>T: run trading task (context = all research briefs)
    T->>T: choose the most relevant researcher's brief
    T->>TM: validate quote / positions / account
    TM-->>T: live data

    alt recommendation is BUY or SELL
        T->>TO: tiger_preview_order
        TO-->>T: order preview
        T->>TO: tiger_place_order (submits only if TIGER_DRY_RUN=false)
        TO-->>T: order id
    else recommendation is HOLD
        T->>T: hold, no order placed
    end

    T-->>C: final trade decision summary
    C-->>U: print result
```

---

## Tool routing

```mermaid
flowchart LR
    subgraph Read["Read-only (Tiger MCP)"]
        Q["tiger_market_data → get_quote"]
        P["tiger_positions → get_positions"]
        A["tiger_account_info → get_assets"]
        S["tiger_search_symbols → search_symbols"]
    end

    subgraph Write["Order execution (Tiger OpenAPI)"]
        PL["tiger_place_order"]
        PV["tiger_preview_order"]
        CN["tiger_cancel_order"]
        ST["tiger_order_status"]
    end

    R["Research Agents"] --> Read
    T["Trading Analyst"] --> Read
    T --> Write
```

Only the trading analyst is granted the `Write` set; research agents are read-only.

---

## Design decisions and rationale

| # | Decision | What was chosen | Why / trade-offs |
|---|---|---|---|
| 1 | **Config-driven agents** | Agent personas live in `config/agents.yaml`; a Python factory builds one `Agent` per entry | Prompts are decoupled from code, so researchers can be added/removed/tuned without a redeploy. The single source of truth avoids drift between prompt and wiring. |
| 2 | **One agent per research specialty** | Six narrow specialists (screener, DCF, risk, earnings, portfolio, technical) rather than one generalist | Separation of concerns keeps each brief focused and internally coherent; the downstream analyst gets independently reasoned, comparable briefs instead of one monolith. |
| 3 | **Parallel research, sequential decision** | Research tasks `async_execution=True` under `Process.sequential`; trading task after all briefs | Independent manager-strategy briefs run concurrently (wall-clock ≈ slowest brief); the dependent decision stays deterministic with complete context. |
| 4 | **`context`-based hand-off** | Trading task receives `context=research_tasks` instead of a hand-rolled pipeline | Uses CrewAI's native output-injection rather than custom serialization; the analyst sees every brief verbatim and chooses the best one. |
| 5 | **Least-privilege tools** | Researchers get only read-only MCP tools; order tools attach only to the trading analyst | Enforces a structural segregation between analysis and execution — researchers *cannot* place orders, which limits blast radius and matches the analyst-as-approver design. |
| 6 | **Two API paths (MCP vs. OpenAPI)** | Reads via remote MCP; order writes via `tigeropen` OpenAPI REST | Tiger's MCP server exposes only `:read` OAuth scopes, so execution must go through the RSA-signed OpenAPI gateway. The split mirrors Tiger's actual capability surface instead of fighting it. |
| 7 | **`TIGER_DRY_RUN=true` by default** | `tiger_place_order` previews and refuses to submit until explicitly disabled | Safety-first: no accidental live orders. A user must consciously flip a flag (and typically use `SANDBOX` first) to trade for real. |
| 8 | **`allow_delegation=False`** | No agent can spawn sub-crews or delegate to co-workers | Keeps the topology flat and predictable; avoids an unbounded agent graph and the cost/ambiguity of a hierarchical manager. |
| 9 | **Per-task callbacks** | Each research task prints its brief on completion | Incremental visibility during long runs and a readable transcript of each specialist's output before the final decision. |
| 10 | **`tracing=True` + `verbose=True`** | CrewAI trace upload + verbose logging | Observability: agent decisions, task timelines, tool calls, and LLM calls are recorded for review in the CrewAI AMP dashboard. |
| 11 | **OAuth 2.0 + PKCE, no client secret** | Public-client authorization-code flow with token caching and refresh | Matches Tiger's MCP auth model (`token_endpoint_auth_method: none`); the cache makes the interactive flow one-time, and refresh tokens rotate on use. |
| 12 | **YAML as reference, Python as source of truth** | Runtime builds agents/tasks in Python; YAML mirrors it | The YAML is the readable, declarative contract; Python is what actually executes. This is documented as a constraint to keep the two in sync (see `README.md` → *Configuration Files*). |

---

## Data flow between agents

```mermaid
flowchart LR
    subgraph Research["Research layer (read-only)"]
        R1["equity_screener"]
        R2["dcf_valuator"]
        R3["risk_analyst"]
        R4["earnings_analyst"]
        R5["portfolio_strategist"]
        R6["quant_technical"]
    end

    subgraph Context["CrewAI context injection"]
        B["All research briefs<br/>(bullish / bearish / neutral + rationale)"]
    end

    subgraph Decision["Decision layer"]
        T["Portfolio & Trading Analyst<br/>choose best brief → validate → recommend"]
    end

    R1 --> B
    R2 --> B
    R3 --> B
    R4 --> B
    R5 --> B
    R6 --> B
    B --> T
    T --> OUT["BUY / SELL / HOLD<br/>+ reason + risk note<br/>(+ order id if executed)"]
```

Each brief carries a directional bias and rationale. The trading analyst picks the most
relevant/well-supported brief, validates it against **live** Tiger data (quote, positions,
account), and produces the final decision. The briefs are qualitative hypotheses; the analyst
is the quantitative gate.

---

## Execution safety model

Safety is layered, not a single check:

1. **Structural (tool routing).** Research agents physically lack order tools, so a
   misbehaving researcher cannot trade.
2. **Default-off (`TIGER_DRY_RUN=true`).** `tiger_place_order` returns a preview and does not
   submit unless the flag is flipped to `false`.
3. **Preview-then-place discipline.** The trading task is explicitly instructed to call
   `tiger_preview_order` before `tiger_place_order` (`src/tasks/research_task.py:85-90`).
4. **Credential separation.** Order signing requires `TIGER_TIGER_ID` + an RSA private key;
   without them the OpenAPI client construction fails closed
   (`src/tools/tiger_trade_tools.py:85-98`).
5. **Environment separation.** `TIGER_ENVIRONMENT=SANDBOX` routes order execution to Tiger's
   paper-trading gateway (`src/tools/tiger_trade_tools.py:103-106`).

---

## Extending the system

- **Add a researcher:** add an entry under `research_agents` in `config/agents.yaml`
  (`role`/`goal`/`backstory` + optional `task_description`/`expected_output`). The factory
  builds the agent and task automatically; no Python changes are needed.
- **Change the execution strategy:** switch `Process.sequential` to `Process.hierarchical`
  in `src/main.py` to introduce a manager agent (which would require revisiting the
  `allow_delegation` and tool-routing choices above).
- **Add a tool:** subclass `BaseTool` with a pydantic `args_schema` and a `_run()` method,
  then append it in the relevant `get_*_tools()` function.
- **Parallelize research:** because briefs are independent, the research tasks could be run
  concurrently (e.g., CrewAI's async-execution support) — at the cost of deterministic
  ordering and simple single-LLM scheduling. This is the primary trade-off behind decision #3.
