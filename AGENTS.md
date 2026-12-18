# AGENTS.md

Codex-facing project guide for this repo. Treat this file as authoritative for agent work.

Terminology in current-status documentation is strict:

- `DEMO` means the strategy runs on the IC Markets demo account.
- `LIVE` means real-money trading. No strategy is live as of 2026-08-31.
- Historical log entries may use older wording such as `live/demo`. Read the current status block at the top of the file first.

## Project Snapshot

Python FX/CFD trading bot for CSV backtesting and MT5 demo execution, with real-money live capability reserved for future approval. The system is synchronous and event driven: bars feed strategies, strategies emit signals, risk sizes trades and sets TP when needed, portfolio applies limits, execution places or simulates orders, and logging records results.

Primary work is strategy development, data gathering, backtesting, parameter sweeps, walk-forward validation, demo deployment, and eventual real-money promotion after forward validation.

## Runtime And Platform

- Backtesting is cross-platform and requires Python 3.10+.
- MT5 demo execution, and any future real-money execution, requires Windows with MetaTrader 5 and the `MetaTrader5` Python package.
- Credentials live in a gitignored root `.env`: `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
- All code and strategy logic should use UTC timestamps.
- Keep sweep/walk-forward worker count at `1` by default; higher parallelism has previously hung the user's PC.

## Source Of Truth

- `config.py` - global symbols, risk, pip sizes/values, spreads, commission, magic numbers.
- `live_config.py` - current demo strategy suite, symbols, params, and risk overrides. The filename is historical.
- `main_live.py` - Windows/MT5 demo runner and potential future live entry point. The filename is historical.
- `run_backtest.py` - single backtest entry point and strategy registry.
- `walk_forward.py` - rolling train/test validation configs.
- `backtest_engine.py` - CSV bar replay through the full pipeline.
- `data/historical_loader.py` - CSV discovery/loading/timezone handling.
- `execution/simulated_execution.py` - backtest fills, spread, commission, closed trades.
- `execution/mt5_execution.py` - MT5 live orders and open-position/order inspection.
- `risk/risk_manager.py` - SL validation, lot sizing, TP calculation.
- `portfolio/portfolio_manager.py` - per `(symbol, strategy_name)` position tracking and limits.
- `strategies/*.py` - pure signal generators.
- `strategy_log/*.md` - current strategy status followed by sweep results, WF history, and dated decisions.

Use this source order when documents disagree:

1. Executable configuration in `config.py` and `live_config.py`.
2. The latest dated decision in `strategy_log/live_demo_audit.md`.
3. The current status block and latest dated entry in the relevant strategy log.
4. General guidance in this file.

Before changing demo membership, parameters, symbols, or risk, check all four sources above and recent git diff. Never promote a strategy to real-money live trading without explicit user approval after a satisfactory forward-demo review.

## Core Design Rules

- No asyncio. Keep the event flow synchronous unless the user explicitly agrees to an architecture change.
- Strategies are pure signal generators. They should import `Signal`/`BarEvent` from `models` and must not import execution, risk, portfolio, data, or config modules.
- Every non-`CANCEL` signal must set `stop_loss`; the risk manager rejects missing SL.
- Never submit a signal with R:R below `1.0`; `1:1` is the minimum acceptable reward/risk. The risk manager checks this against the signal price. For market orders with a strategy-locked TP, also review realized fill R:R because gaps or slippage can change it after submission.
- Strategies may set `take_profit`; otherwise the risk manager sets TP from configured R:R.
- Pending-order strategies may emit `direction='CANCEL'` to cancel unfilled orders. There is no `CLOSE` signal; filled trades run to SL or TP.
- One open position per `(symbol, strategy_name)` is allowed. Multiple strategies may hold concurrent positions on the same symbol.
- In backtests, MARKET orders fill at the next matching-timeframe bar open. PENDING orders fill on a later matching-timeframe bar when their level is touched. Strategies may use the current completed bar when the setup calls for it, but must never use an incomplete bar or future data.
- Backtest OHLC is treated as bid prices: BUY enters at ask and exits at bid; SELL enters at bid and exits/triggers SL/TP at ask.
- Do not hardcode credentials or broker secrets.

## New Strategy Workflow

1. Create `strategies/<name>.py` using existing strategies such as `strategies/ims.py` or `strategies/three_line_strike.py` as patterns.
2. Required strategy elements: `TIMEFRAMES`, `ORDER_TYPE`, `NAME`, constructor args for tuneable params, `reset(self)`, and `generate_signal(self, event)`.
3. Use per-symbol dictionaries for state because one strategy instance handles all symbols.
4. Register the strategy in `run_backtest.py` `STRATEGIES`.
5. Backtest with `python run_backtest.py <strategy>`.
6. Add or update sweep and walk-forward configs before treating params as validated.
7. Update `strategy_log/<name>.md` with results and verdict.
8. Register in `live_config.py` for demo only after walk-forward is at least MODERATE and the user agrees.
9. Treat real-money live promotion as a separate decision after forward-demo evidence and explicit user approval.

## Validation Standards

- For every research decision, update the dated log and [research catalogue](strategy_log/research_catalogue.json) together, then run `python generate_dashboard.py`. Follow the catalogue instructions in [STRATEGY_RESEARCH.md](STRATEGY_RESEARCH.md). Use the catalogue to find past work and check the original evidence before reusing it.

- Follow [the strategy research protocol](STRATEGY_RESEARCH.md) for optimisation, validation, reassessment and promotion reviews. Resume from the relevant strategy log. Record which checks apply, deviations and the next decision. A narrow task does not authorize a full review or deployment.
- Walk-forward validation is the primary defence against curve-fitting.
- Default interpretation: `>=70%` OOS retention is STRONG, `40-70%` is MODERATE, `<40%` is WEAK/FAIL.
- Any new demo candidate or material parameter change should pass walk-forward before demo promotion.
- When reporting strategy comparisons, include side-by-side metrics: trades, win rate, total R, profit factor, expectancy, max drawdown, and relevant streaks.
- The user values total R/account growth over per-trade expectancy when both choices are profitable, but risk should remain conservative.
- Test filters iteratively, one at a time, so the effect of each change is visible.

## Research Guardrails

- Break-even stops hurt EmaFib strategies and should not be reintroduced without new validation.
- Pending order age was not useful as a quality filter for EmaFibRetracement.
- IMS Reversal drawdown-reduction attempts via ADX, efficiency ratio, circuit breaker, and tiered sizing were rejected. See `strategy_log/ims_reversal.md`. Manage its drawdown through conservative account sizing unless new validation supports a change.

## Data Notes

- Historical data is stored under `data/historical/` with names like `<SYMBOL>_<TF>_<YYYYMMDD>-<YYYYMMDD>.csv`.
- Dukascopy data is preferred for long backtests and is natively UTC.
- HistData is available via `fetch_data_histdata.py`. Raw M1 ZIPs live under `data/raw/histdata/`. Do not assume a universal source timezone: verified archive years can use different DST conventions despite the provider FAQ. Downloads need HTTPS receipts and hash-bound clock evidence from `audit_histdata_provenance.py` before conversion to UTC. Converted CSVs under `data/historical/histdata/` need matching `.meta.json` provenance; the loader rejects unverified or changed files. Use `--data-source histdata` in `run_backtest.py` and `walk_forward.py`. Similarity to Dukascopy means HistData must not automatically be described as an independent price feed.
- MT5 data requires Windows/VPS and is converted from broker server time to UTC before strategies see it.
- Backtest outputs and charts are written to `output/`.
- Live logs are under `logs/`.

## User Preferences

- Prefer concise, plain-language explanations and practical trade-offs.
- Show comparison tables for parameter choices instead of a single opaque recommendation.
- Consult before broad architecture changes, live deployment changes, or destructive cleanup.
- Keep risk defaults conservative: `RISK_PCT = 0.005` unless a per-strategy override is deliberately chosen.
- The user is comfortable with Python but is not a professional developer; explain quant ideas with concrete examples when needed.

## Reusing tools and keeping research files tidy

- Before writing a script, look for an existing CLI, preset, engine or helper that can do the job. Start with `run_backtest.py`, `walk_forward.py`, the provider data tools and `utils/research_reporting.py`. Prefer a focused option or preset when a recurring workflow needs one.
- Use an inline command for a small one-time check. If a disposable script or fixture needs a file, put it in `output/adhoc/<date>-<task>/` with its temporary outputs. This directory is Git-ignored. Keep scratch work out of the repo root and production imports.
- Keep the code or preset behind a recorded research decision in version control. Record its command, revision, data provenance and output location in the strategy log. Preserve unique evidence and its sidecars in the study's artifact location. A scratch directory is for material that can be discarded.
- Before retiring a tool, check Python imports, tests, docs and known operational callers. Preserve the old command or a reproducible recipe when a current workflow or historical decision depends on it.

## Working Notes For Codex

- Use `rg`/`rg --files` for search.
- Do not revert user changes in a dirty worktree.
- Use focused edits and follow existing local patterns.
- If inspecting MT5 demo logs, check for max-open-trade rejections, correlated USD drawdowns, IMS pending fill rate, daily loss limit events, and per-strategy trade counts versus expectation.
