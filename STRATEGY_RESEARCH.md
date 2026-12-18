# How we test a trading strategy

Use this guide for a new idea, a revision or a review of an existing strategy. For a narrow request, do the relevant part and record what remains unknown. Start with the latest strategy log and the source order in [AGENTS.md](AGENTS.md). Reuse earlier evidence when the code, data and assumptions still match.

## Keep the research index current

Open the [local dashboard](output/strategy_dashboard.html) in a browser. On a fresh checkout, run `python generate_dashboard.py` first. The file works offline. Keep it inside `output/` for relative evidence links. The generated file is ignored by Git.

For each decision, including a failed screen or a decision to wait, update the dated log and [research catalogue](strategy_log/research_catalogue.json). Set `as_of` to the review date. Reuse the family ID and add the result to `results`. The first result supplies the overview. Choose the result that explains the current decision and record its limits in `note`. Keep older evidence and label superseded runs. For a new family, copy a similar entry. Include its backtest `presets` or ledger ID. Only set `demo_name` for a matching local DEMO configuration. Record confirmed forward activity separately.

Use repo-relative paths for `log`, `source` and optional `report`. Give each result its own symbol set, timeframe, period, evidence type, variant and run verdict where known. Distinguish sweeps, rolling tests, fixed retrospective checks, broker replays, holdouts and actual DEMO fills. Use numeric percentages in percentage points, positive drawdown magnitudes in R and documented test years for annualisation. Omit unknown metrics. A screen with no test folds has no measured return.

Run `python generate_dashboard.py` after editing and `python generate_dashboard.py --check` to verify the local copy. The generator refreshes the searchable log history and optional original table rows. Reviewed results and decisions require a catalogue edit. Original tables can overlap, include superseded settings or lack symbol and period labels. Check the linked section before comparing them. Missing local study artifacts leave the recorded metrics visible.

## Before looking at returns

Write a dated entry in the strategy log. For early research, use the [research ledger](strategy_log/research_ledger.md) if that is where the idea is tracked.

- State the trading idea, the version being tested, and what evidence would make us keep, revise or drop it. For a running strategy, preserve the deployed settings as the baseline.
- Specify eligible symbols, session and timeframes, parameter ranges, ranking rule and risk limits. Decide how to handle small samples and how much evidence the decision needs. A rare 6R setup and a frequent intraday system warrant different sample sizes.
- Divide the history into development, chronological walk-forward folds and a final untouched period. Record UTC boundaries, warm-up, starting exposure, cost assumptions and which dates have already influenced decisions. Keep protected data out of exploratory runs.
- Record the code revision and local changes, input files and hashes, commands, configuration and output paths. Use one worker by default.

## Core checks

| Stage | What to do | When to stop or go back |
|---|---|---|
| Verify the rules | Trace representative signals from completed bars to orders and exits. Check timing, future data, cancellation, sizing, costs and the minimum 1:1 reward/risk. Compare the bot with the intended trading rules. | Fix logic errors first. Mark affected results obsolete and rerun them. |
| Verify the data | Check provenance, UTC conversion, DST, missing and duplicate bars, candle boundaries and warm-up. Document gaps that overlap exposure. Follow repo rules for each provider. | Resolve material uncertainties or limit the claim to verified dates and symbols. |
| Establish the baseline | Run the unchanged strategy through the full simulator. Report each symbol and the combined result separately. | If a symbol looks unusually good, count choosing it as part of optimisation. |
| Optimise on development data | Record all variants tried, including failed ideas. Change one filter at a time. Check neighbouring values and performance across periods. Confirm shortlisted results with the full engine. | Investigate an isolated peak or dependence on one trade, year or symbol before choosing. Stop if no credible candidate remains. |
| Walk forward | Train only on earlier dates and test on the next block. Report each fold and the combined result. Compare normal and adverse costs on the same dates. | Label a fixed configuration chosen after seeing those dates as retrospective. A rolling optimisation tests the selection procedure. Keep the two results separate. |
| Check execution and portfolio fit | Choose checks from the table below. Compare standalone results with the existing portfolio at proposed risk before recommending addition. | Resolve material simulator discrepancies. Record missing evidence and how it affects the decision. |
| Freeze and test | Lock rules, symbol list, sizing, costs and evaluation criteria before opening the final holdout. Record results even if disappointing or inconclusive. | Once viewed, mark the period used. A revision needs fresh evidence. Replaying the same trades with better quotes checks execution only. |
| Decide and monitor | Record the verdict, uncertainty, approvals and next review trigger. Verify that the runner reproduces the research orders with its actual warm-up and rounding. | Distinguish local configuration, confirmed DEMO activity and LIVE approval. Never infer one from another. |

## Choose extra checks by failure mode

| What could change the result? | Useful check |
|---|---|
| Pending orders, tight stops or multiple levels touched in one candle | Replay bid/ask ticks in order. Check spread, order type, cancellation, rounding and fills. Quotes alone cannot prove broker execution. |
| Positions held overnight or over weekends | Model financing, reopening gaps, stops crossed and cash loss relative to the original risk budget. |
| Session boundaries, news or multiple timeframes | Verify the clock across DST changes, release availability and processing order for simultaneous closes. |
| Unusual results on one feed or short history | Compare overlapping candles, longer history and alternative feeds where available. Identify shared sources and overlapping periods. |
| Few winners or outsized trades | Show the largest winners' contribution, losing streaks and sensitivity to missing a winner. State when the sample is inconclusive. |
| Shared currency exposure or portfolio limits | Compare the suite with and without the candidate. Check correlated losses, rejected orders and daily loss limits. |

Add checks when a new risk appears. Record the observation, the question it raises and what result would change the decision. Stop when the answer cannot affect the decision. If a new finding changes the trading rules, give the revision its own entry and revisit affected stages.

## Reporting and decisions

Show trades, win rate, net R, profit factor, expectancy, maximum drawdown and winning/losing streaks side by side. Include account return, cash risk, open exposure and order counts where relevant. Explain what 1R means for that run. Separate measured costs from assumptions.

For expectancy retention, divide test R per trade by training R per trade for each fold. Show the underlying values and aggregation method. Mark nonpositive training expectancy or missing trades as undefined, show how many folds were excluded and flag tiny denominators. Use the [repo thresholds](AGENTS.md#validation-standards) separately for standard and stressed results. Retention measures how much earlier performance carried forward. It is neither account return nor a probability of success.

Apply the existing DEMO rule of at least MODERATE walk-forward performance and user agreement. Report mixed results explicitly. A small holdout can leave the question open. DEMO follow-up should compare actual signals, fills, spreads, financing, net results and risk limits against expectations. LIVE requires separate explicit approval after satisfactory forward review.

### Copy into the strategy log

    Date, candidate version, decision being made
    Baseline, hypothesis, eligible symbols, ranking and rejection criteria
    Data, UTC splits, previously viewed dates, remaining protected dates
    Code, inputs, commands, assumptions, output paths
    Checks done, skipped or blocked and why
    Results by symbol, fold and cost model, including failed variants
    What changed our view and what remains uncertain
    Verdict, approvals, deployment status, next review trigger

For a worked example, see [EmaFib](strategy_log/ema_fib_retracement.md). The April gap justified a quote replay. The two later holdout losses left profitability unresolved. Neither finding required changing the frozen parameters.
