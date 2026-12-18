# EmaFibRetracement

**Status:** EURUSD H4/H1 configured for a DEMO forward test on 2026-12-18. Trading PC activation unconfirmed. Original D1/H1 variant remains retired. No LIVE approval.
**File:** `strategies/ema_fib_retracement.py`
**Timeframes:** H4 trend, H1 entry, D1 ATR
**Order type:** PENDING

---

## Frozen EURUSD holdout and DEMO decision, 2026-12-18

User authorized DEMO after testing the protected period. No retuning. Start flat on 15 July 2026 UTC and end at 10:00 UTC on 20 November, the final complete H4 close in the local IC Markets export. Native H1 and D1 end in September. Rebuilt the remainder from M5 using New York 17:00 sessions, replacing the partial final D1. All 1,136 complete H1 and 46 complete D1 candles in the holdout overlap matched. The period is now used.

| Costs | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L | Return |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Standard | 2 | 0 | -2.05 | 0 | -1.02 | 2.05 | 0/2 | -0.47% |
| Stress | 2 | 0 | -2.17 | 0 | -1.09 | 2.17 | 0/2 | -0.50% |

Seven limits, five cancelled, two October shorts stopped out. No remaining exposure. With broker rounding, the DEMO class using runner warm-up counts reproduced both research order and trade ledgers exactly in both cost scenarios. See research_emafib_holdout.py. Two trades are inconclusive. Normal walk-forward retention was moderate (56.6%), stress weak (30.2%). Keep EMA 10/20, N=2, ordered swings, 62.5% entry, 6R, 50-pip daily ATR minimum, EURUSD only, 0.25% submission risk. Monitor actual fills, cancellations, gaps and net results.

## IC Markets EURUSD quote replay, 2026-12-18

Keep retired from DEMO. The returned archive contained 6,149,046 quotes for 75 server weekdays from April 1 through July 14, 2026. The 85 earlier requests were empty. UTC+3 matched 21,537 M5 candles exactly. There were 25 missing bars, four extra and six OHLC differences, all outside the eight orders' lifetimes. Removing one crossed quote changed no result.

`audit_emafib_ic_quotes.py` replayed the frozen rounded stressed orders using the first qualifying bid or ask and the prior commission, slippage and financing assumptions. Both simulations had five losses, three cancellations, 0% wins, PF 0 and a five-loss streak. M5 total and drawdown were −7.15R and 7.15R (−1.43R/trade). Tick total and drawdown were −7.27R and 7.27R (−1.45R/trade). The April 19 opening bid was 22.5 pips below the stop. These quotes cannot establish actual broker fills or validate the older gaps. This is an execution check on existing orders, not an independent profitability test.

## Fixed configuration and execution audit, 2026-12-17

**Keep retired from DEMO.** EURUSD H4/H1, EMA 10/20, fractal N=2, 62.5% entry, fixed 6R and 0.25% risk stayed frozen throughout. The previous 27.1% result measured rolling parameter selection. This assessment measures one configuration chosen after viewing the same history. No post-14 July 2026 data was used.

| Feed | Costs | Test trades | Win % | Net R | PF | R/trade | DD R | Longest W/L | Retention |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| IC Markets | standard | 105 | 20.00 | +36.12 | 1.40 | +0.344 | 10.69 | 2/9 | 56.6% |
| IC Markets | stress | 103 | 18.45 | +16.32 | 1.17 | +0.158 | 16.57 | 2/13 | 30.2% |
| Dukascopy | standard | 99 | 20.20 | +35.60 | 1.43 | +0.360 | 10.33 | 2/10 | 46.1% |
| Dukascopy | stress | 98 | 19.39 | +21.58 | 1.24 | +0.220 | 12.05 | 2/10 | 18.1% |
| HistData | standard | 102 | 17.65 | +17.55 | 1.20 | +0.172 | 20.77 | 2/19 | 91.6% |
| HistData | stress | 101 | 16.83 | +5.61 | 1.06 | +0.056 | 19.89 | 1/19 | 5.7% |

Each period starts flat at USD 10,000 after 180 days of warm-up. Retention averages the ratios of test expectancy to expectancy over the preceding four calendar years. No retuning. HistData standard retention was inflated by a 239.1% final ratio after a weak reference period. The feeds overlap. All three fell below 40% under variable spreads, 0.4 pip round-trip slippage and 0.5 pip per rollover unit with triple Wednesday.

| IC Markets test | Standard R | Stressed R | Stressed return | Stressed retention |
|---|---:|---:|---:|---:|
| 2021-22 | +18.89 | +16.89 | +3.67% | 43.1% |
| 2023-24 | +5.58 | -3.70 | -0.77% | -10.7% |
| 2025 to 14 July 2026 | +11.65 | +3.13 | +0.72% | 58.3% |

Each feed ended the first test with one open trade and the second with one pending order. Only closed trades count. Counting 2021 onward by close date in the continuous 2017-start IC Markets replay gave +15.22R stressed, 104 trades and 17.67R drawdown.

### Offline execution findings

- A nested strategy object prevented checkpoint serialization. The research adapter now stores H4 EMA and daily true range separately. All training and test ledgers matched after the change. Temporary checkpoints restored flat, pending and filled strategy states with identical continuous trade signatures. Actual broker reconciliation remains untested.
- The stressed IC Markets replay from January 2017 through 14 July 2026 submitted 390 pending orders (370 limits and 20 stops). Of these, 219 cancelled and 171 filled. Signal closure, single-slot ownership, planned 6R, submitted stop risk and eligible M5 touches matched the simulator. Five-decimal prices rounded before sizing, 0.01 lot steps and the next M5 opening bid as a proxy for the submission quote changed +88.19R to +88.14R. No subtype flipped.
- A buy stop gapped on 11 September 2022. Stressed risk to the stop reached 2.24 times budget and fill reward/risk fell to 1.95. On 24 November 2024 a sell limit filled above its stop. The simulator booked an immediate loss despite invalid stop geometry. Both remain in the baseline. R uses actual fill-to-stop distance, which can distort cash risk on gaps.
- Four exits crossed the stop. The largest stressed loss on 19 April 2026 reached 2.76 times the submission budget, about 0.69% of the balance at sizing. Stop 1.17581, modeled exit 1.17356. Costs are additional to the sizing budget.
- A Friday 20:00 UTC cutoff cancelled pending orders and blocked new proposals while leaving filled positions open. Both entry gaps disappeared, but rounded stressed test returns fell from +16.27R to +4.77R. Full-period drawdown rose from 17.69R to 25.43R. Reject this cutoff. Verify broker handling of weekend gaps before deployment.

Run research_emafib_fixed_wf.py then audit_emafib_execution.py sequentially. Evidence is in output/emafib_h4_20261217/fixed_audit. No terminal connection or orders are required.

## Exits, sizing and portfolio overlap, 2026-12-17

**Retain fixed 6R for EURUSD H4/H1 research. Use 0.25% as a forward-test scenario only.** All seven stressed comparisons favored fixed 6R on total R. The selected 62.5% setup has already seen this history. The weak neighbourhood walk-forward result below remains relevant. No DEMO or LIVE changes.

### Exit replay

Applied each exit separately to the same signal rules. Replayed M5 fills and subsequent signals with dynamic risk at 0.50%. Partial exits take half rounded down to 0.01 lot, keep the original stop and close the remainder at stop or 6R. Each trade is counted once at final close, when the combined result determines swing invalidation. The trailing stop follows the most favorable executable price by 2R after activation, starting on the next bar, with the 6R target retained. An ambiguous bar hits the stop first unless its opening quote establishes the earlier exit. Intrabar entries credit favorable moves only through the close. No break-even rule.

IC Markets, 1 January 2017 through 14 July 2026. Stress uses variable spreads plus 0.4 pip per round trip and 0.5 pip per rollover unit weighted by leg duration. Modeled costs are deducted before the next sizing decision. Drawdown uses closed trades.

| Exit | Costs | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed 6R | Standard | 173 | 24.28 | +113.06 | 1.82 | +0.653 | 11.73 | 4/10 |
| Half at 2R | Standard | 173 | 39.31 | +72.79 | 1.68 | +0.421 | 10.68 | 5/8 |
| Half at 3R | Standard | 173 | 32.95 | +82.04 | 1.69 | +0.474 | 15.96 | 5/10 |
| Trail from 3R | Standard | 188 | 34.04 | +66.33 | 1.52 | +0.353 | 21.92 | 5/10 |
| Trail from 4R | Standard | 184 | 28.80 | +79.01 | 1.58 | +0.429 | 18.48 | 4/10 |
| Fixed 6R | Stress | 171 | 23.39 | +88.19 | 1.61 | +0.516 | 17.67 | 4/14 |
| Half at 2R | Stress | 171 | 37.43 | +51.96 | 1.46 | +0.304 | 17.51 | 5/12 |
| Half at 3R | Stress | 171 | 31.58 | +60.91 | 1.49 | +0.356 | 21.82 | 5/14 |
| Trail from 3R | Stress | 185 | 32.43 | +47.14 | 1.35 | +0.255 | 28.69 | 5/14 |
| Trail from 4R | Stress | 181 | 27.07 | +56.88 | 1.40 | +0.314 | 27.49 | 4/14 |

Other stressed net R comparisons. Ticks are reconstructed Dukascopy bids. The hist rows use verified HistData. The 2012-16 runs ended with one unresolved exposure per run. Only closed trades count. Feeds overlap.

| Source and dates | Fixed 6R | Half 2R | Half 3R | Trail 3R | Trail 4R |
|---|---:|---:|---:|---:|---:|
| ticks 2004-07-05 to 2011-12-31 | +55.88 | +27.82 | +31.80 | +30.79 | +40.42 |
| early_hist 2009-07-05 to 2011-12-31 | +31.68 | +19.04 | +13.27 | +4.00 | +20.93 |
| old_duk 2012-07-05 to 2016-12-31 | +34.52 | +12.43 | +20.03 | +26.70 | +23.83 |
| old_hist 2012-07-05 to 2016-12-31 | +34.30 | +11.80 | +18.49 | +17.61 | +15.97 |
| duk 2017-01-01 to 2026-07-14 | +103.88 | +62.05 | +77.20 | +58.38 | +73.54 |
| hist 2017-01-01 to 2026-07-14 | +81.08 | +51.50 | +63.06 | +54.94 | +64.00 |

### Standalone risk

Each replay starts at USD 10,000 and sizes against the current balance at submission. Volume rounding and minimum lot constraints can change which orders qualify and subsequent signal availability. Costs and gaps can push realized losses above the nominal risk. The broker sample uses IC Markets dates above. The tick sample runs from 5 July 2004 through 31 December 2011.

| Sample | Costs | Risk | Trades | Ending USD | Growth | Balance DD |
|---|---|---:|---:|---:|---:|---:|
| broker | Standard | 0.10% | 174 | 10,961.10 | +9.61% | 1.09% |
| broker | Standard | 0.25% | 173 | 12,939.15 | +29.39% | 3.09% |
| broker | Standard | 0.50% | 173 | 16,949.96 | +69.50% | 6.32% |
| broker | Stress | 0.10% | 172 | 10,725.11 | +7.25% | 1.57% |
| broker | Stress | 0.25% | 171 | 12,212.60 | +22.13% | 4.54% |
| broker | Stress | 0.50% | 171 | 15,006.69 | +50.07% | 9.09% |
| ticks | Stress | 0.10% | 261 | 10,393.06 | +3.93% | 1.96% |
| ticks | Stress | 0.25% | 251 | 11,357.78 | +13.58% | 5.88% |
| ticks | Stress | 0.50% | 251 | 12,950.99 | +29.51% | 11.60% |

### Portfolio compatibility

Paired historical replays of current DEMO definitions using standard spreads and commissions, current strategy risk overrides, 2.5R default for unlocked signals, eight slots and a 2% daily loss limit. EmaFib supplies its own 6R pending target. The engine uses the smallest loaded strategy timeframe per symbol. Suite includes all symbols from 1 April 2025 after 90 days of warm-up. Core starts 1 January 2017 after 180 days and omits CADJPY and USDCAD from IMS throughout because their data starts in 2025. Both end 14 July 2026. Equity drawdown uses marked quotes at replay steps. Both portfolios start at USD 10,000. The zero rows exclude EmaFib.

| Portfolio | EmaFib risk | Trades | Ending USD | Balance DD | Equity DD |
|---|---:|---:|---:|---:|---:|
| suite | 0.00% | 174 | 11,398.10 | 5.05% | 5.87% |
| suite | 0.10% | 201 | 11,584.38 | 5.27% | 5.81% |
| suite | 0.25% | 201 | 11,884.49 | 5.80% | 6.10% |
| suite | 0.50% | 201 | 12,407.90 | 7.15% | 7.56% |
| core | 0.00% | 1179 | 19,047.67 | 15.88% | 17.38% |
| core | 0.25% | 1352 | 24,787.31 | 15.44% | 16.82% |

At 0.25%, both lost money in 3 of EmaFib's 7 negative months in the full suite and 24 of 46 in the longer core. Monthly realized dollar P&L correlations were +0.208 and -0.059 respectively, including inactive months and partial July. On loss days the corresponding overlaps were 5 of 20 and 29 of 126. In the core, 85 of 173 EmaFib trades overlapped another position, 35 shared its USD direction, and 16 of those lost alongside at least one such trade. No other closed trade was displaced in either sample. This is a historical compatibility test, not a record of actual account performance.

Run research_emafib_portfolio.py, research_emafib_overlap.py and research_emafib_management.py sequentially after staging the prior datasets. Detailed trades and overlap counts by strategy are in output/emafib_h4_20261217/management.

## EURUSD drawdown and losing streak filters, 2026-12-17

**Keep the 62.5% / 6R research setup unchanged and retired from DEMO.** No filter consistently reduced both drawdown and losing streaks while preserving returns. The baseline already requires 09:00 to 20:00 UTC H1 opening times (end exclusive), H1 EMA separation of 0.10% and completed daily ATR(14) of at least 50 pips. Filters gate new proposals only. Pending orders can still fill outside these hours.

Screened 11 narrower UTC windows, 10 H1 or H4 EMA separation thresholds and 11 daily ATR floors or caps individually. A filter had to retain at least 90% of baseline net R and keep both drawdown and the longest loss streak at or below baseline under each cost model. Ranked qualifiers and the unchanged baseline by stressed drawdown, then losing streak, then net R. Only the 110 and 140 pip caps qualified on IC Markets. Both failed on the long tick sample. Two early HistData comparisons (H4 gaps 0.20% and 0.25%) were excluded because a 27 November 2011 fill landed exactly on the stop, leaving R undefined.

The follow-up added seven new H1 gaps and eight caps relative to the mean of the preceding 60 completed daily ATR readings. At 1.5 times that mean, stressed returns improved in all seven samples. This changed only seven entry timestamps on IC Markets, five removed and two added. It left all seven longest loss streaks unchanged. The follow-up was exploratory and was excluded from rolling selection.

### IC Markets, January 2017 through 14 July 2026

Standard costs

| Setting | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 173 | 24.28 | +113.06 | 1.82 | +0.653 | 11.73 | 4/10 |
| 09-19 UTC | 169 | 24.26 | +110.11 | 1.82 | +0.652 | 12.98 | 4/9 |
| H1 gap 0.11% | 146 | 25.34 | +106.10 | 1.92 | +0.727 | 14.96 | 4/12 |
| ATR cap 110 | 157 | 25.48 | +115.47 | 1.94 | +0.735 | 10.33 | 4/10 |
| ATR cap 140 | 170 | 24.71 | +116.12 | 1.86 | +0.683 | 10.33 | 4/10 |
| Relative ATR 1.5 | 170 | 24.71 | +115.34 | 1.85 | +0.678 | 11.73 | 4/10 |

Variable spread, 0.4 pip slippage per round trip and 0.5 pip per rollover unit

| Setting | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 171 | 23.39 | +88.19 | 1.61 | +0.516 | 17.67 | 4/14 |
| 09-19 UTC | 167 | 23.35 | +85.38 | 1.60 | +0.511 | 19.12 | 4/13 |
| H1 gap 0.11% | 145 | 24.83 | +88.74 | 1.73 | +0.612 | 16.11 | 4/12 |
| ATR cap 110 | 155 | 24.52 | +91.47 | 1.70 | +0.590 | 15.71 | 4/14 |
| ATR cap 140 | 168 | 23.81 | +91.37 | 1.64 | +0.544 | 15.71 | 4/14 |
| Relative ATR 1.5 | 168 | 23.81 | +91.84 | 1.65 | +0.547 | 17.67 | 4/14 |

### Stressed net R / maximum drawdown R / longest loss streak

| Sample | Base | H1 gap 0.11% | ATR cap 110 | Relative ATR 1.5 |
|---|---:|---:|---:|---:|
| IC Markets 2017-26 | +88.19 / 17.67 / 14 | +88.74 / 16.11 / 12 | +91.47 / 15.71 / 14 | +91.84 / 17.67 / 14 |
| Dukascopy 2017-26 | +103.88 / 12.05 / 11 | +101.45 / 11.99 / 9 | +110.84 / 12.05 / 11 | +107.77 / 11.76 / 11 |
| HistData 2017-26 | +81.08 / 20.99 / 20 | +81.32 / 14.30 / 13 | +88.04 / 20.99 / 20 | +84.97 / 20.99 / 20 |
| Dukascopy 2012-16 | +34.52 / 9.65 / 9 | +32.96 / 11.75 / 11 | +32.21 / 11.30 / 10 | +39.72 / 9.65 / 9 |
| HistData 2012-16 | +34.30 / 11.13 / 9 | +27.82 / 12.89 / 12 | +35.90 / 10.24 / 8 | +40.62 / 11.13 / 9 |
| Dukascopy ticks 2004-11 | +55.88 / 25.19 / 19 | +55.44 / 20.36 / 16 | -5.17 / 21.56 / 13 | +61.03 / 25.19 / 19 |
| HistData 2009-11 | +31.68 / 18.04 / 17 | +24.16 / 17.70 / 17 | No trades | +34.73 / 18.04 / 17 |

Feeds and periods overlap. Dates and warm-up match the neighbouring parameter study. Closed trades only. The standard and variable-spread screens matched the full strategy callbacks trade by trade on IC Markets for baseline, 09-19 UTC, H1 0.11%, 110-pip cap and relative ATR 1.5.

### Rolling selection

Four-year training windows picked H1 0.11%, ATR cap 90 and ATR cap 140 respectively. Standard expectancy retention was 14.8%, 9.7% and 98.4%, averaging 40.9% (MODERATE). Selection sacrificed about two thirds of stressed net R for a 1.80R improvement in drawdown. The underlying 6R configuration has already seen these periods. Testing the fixed 110-pip cap after looking at the full sample is descriptive only.

Stressed results across the three flat starts in 2021, 2023 and 2025 through 14 July 2026

| Setting | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 103 | 18.45 | +16.32 | 1.17 | +0.158 | 16.57 | 2/13 |
| Reselect every fold | 94 | 17.02 | +5.61 | 1.06 | +0.060 | 14.77 | 1/10 |
| 110-pip cap, retrospective | 91 | 19.78 | +22.15 | 1.27 | +0.243 | 14.60 | 2/13 |

Run research_emafib_filters.py after the preceding data preparation. Results are under output/emafib_h4_20261217/filters.

## EURUSD neighbouring parameters, 2026-12-17

**Keep retired. Track 62.5% / 6R alongside 61.8% / 5R on fresh data.** Fractal N=2 throughout the comparisons below. No DEMO or LIVE changes. The 6R follow-up beat 5R under stress in all seven full-period comparisons, but it was selected after looking across feeds. The feeds overlap and several may share prices. These comparisons cannot establish out-of-sample performance. Stressed drawdown reached 25.19R in the tick history and the modern HistData replay had 20 consecutive losses.

Ran 231 settings sequentially, varying fractal N (1, 2, 3), entry (58, 60, 61, 61.8, 62.5, 64, 66%) and target (4.5 to 7R in quarter-R steps). Other rules and dates match the H4/H1 study below. On IC Markets every N=1 variant lost money, all 77 N=2 and all 77 N=3 variants gained, and N=3 peaked at +54.52R. The best standard result came at the shallowest entry, 58%. An extra entry-only check from 50% to 61.8% held 4.75R fixed. IC Markets still peaked at 58%, with +112.1R at 57.5% and +104.0R at 58.5%. The extra check was excluded from rolling selection.

### IC Markets, 1 January 2017 through 14 July 2026

Standard costs except the last column, which uses the variable-spread replay plus assumed slippage and rollover as below. Stressed replays can produce different trades. Closed positions only. Only the listed finalists and half-R target steps received full callback and stress replays. All checked standard trade signatures agreed with the fast screen.

| Entry / target | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L | Stressed R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 61.8% / 4.5R | 191 | 27.23 | +85.15 | 1.59 | +0.446 | 17.16 | 4/10 | +63.90 |
| 58% / 4.75R | 193 | 29.02 | +118.69 | 1.83 | +0.615 | 11.68 | 4/11 | +80.93 |
| 61.8% / 5R | 189 | 26.46 | +100.95 | 1.70 | +0.534 | 12.33 | 3/10 | +78.63 |
| 61.8% / 5.5R | 182 | 24.73 | +99.04 | 1.69 | +0.544 | 10.76 | 3/10 | +80.00 |
| 61.8% / 6R | 174 | 22.99 | +98.22 | 1.70 | +0.564 | 11.71 | 3/10 | +77.85 |
| 61.8% / 6.5R | 161 | 19.25 | +64.16 | 1.47 | +0.399 | 12.69 | 3/12 | +42.40 |
| 61.8% / 7R | 164 | 18.29 | +68.57 | 1.49 | +0.418 | 11.40 | 2/11 | +46.56 |
| 62.5% / 6R | 173 | 24.28 | +113.06 | 1.82 | +0.653 | 11.73 | 4/10 | +88.19 |
| Rolling selection, tests only | 107 | 22.43 | +29.64 | 1.34 | +0.277 | 10.78 | 2/10 | +13.68 |

### Rolling selection and sensitivity

Selecting the highest net R over each prior four years retained 27.1% of training expectancy on average (WEAK). The first selection was 62.5% / 5.5R, then 58% / 4.75R twice. Test retention was 53.0%, 9.5% and 18.8%. Stressed returns were +20.12R, -7.16R and +0.72R. These results apply to the selection procedure. The earlier 51% estimate applied to a different grid.

The following table compares fixed settings under stress. Older blocks start 5 July, modern blocks start 1 January. The last three rows restart flat for 2021-22, 2023-24 and 2025 through 14 July 2026. The 6R setup trailed 5R across these three blocks combined. All three fixed settings were examined after seeing historical results.

| Sample | 61.8% / 5R | 58% / 4.75R | 62.5% / 6R |
|---|---:|---:|---:|
| 2004-11 ticks | +53.52 | +27.68 | +55.88 |
| 2009-11 HistData | +26.16 | +6.45 | +31.68 |
| 2012-16 Dukascopy | +19.45 | +12.45 | +34.52 |
| 2012-16 HistData | +17.22 | +19.59 | +34.30 |
| 2017-26 IC Markets | +78.63 | +80.93 | +88.19 |
| 2017-26 Dukascopy | +91.79 | +84.04 | +103.88 |
| 2017-26 HistData | +73.08 | +74.32 | +81.08 |
| 2021 IC Markets test start | +19.00 | +31.63 | +16.89 |
| 2023 IC Markets test start | -8.51 | -7.16 | -3.70 |
| 2025 IC Markets test start | +8.96 | +0.72 | +3.13 |

Run research_emafib_neighbours.py after the archive preparation below. The grids, trade histories, cost scenarios, rolling results and follow-up are in output/emafib_h4_20261217/neighbours.

## EURUSD H4/H1 sweep and earlier clock checks, 2026-12-17

**Keep retired. Prioritize EURUSD 61.8% entry, fractal N=2, fixed 5R for forward observation only.** The previous 70.5%, N=3, 4R candidate struggled before 2012. USDJPY lost 42.37R under stress in 2012–16 and had 24 consecutive losses on IC Markets in 2017–26. No trading settings changed.

Both settings use EMA 10/20 on H4 and H1, ordered swings, a 10-pip minimum swing, 0.1% H1 EMA separation, daily ATR(14) of at least 50 pips, H1 opening hours 09–19 UTC inclusive, invalidation after loss and zero cooldown. M5 handles fills. The 275 combinations cover five retracements (61.8, 66, 70.5, 75 and 78.6%), five targets (2, 3, 3.5, 4 and 5R) and eleven filter choices including the baseline and one change at a time. Highest closed net R wins. The best target was at the top of the range. The screen and strategy callbacks agreed trade by trade for the reported finalists.

### Rolling selection

Each four-year IC Markets training window used only earlier data. Each test began flat after 180 days of indicator warm-up. Retention is test expectancy divided by training expectancy. The rolling winners averaged 51.0% (MODERATE), with just eight trades in the final test. The unchanged 4R comparator averaged 146.6%, but was chosen after seeing this history. Neither result constitutes untouched forward evidence. The full-period 5R leader was selected in the first two folds only.

| Test | Selected entry / N / target | Train R | Test R | Retention | Stressed test R | Stressed 4R comparator |
|---|---|---:|---:|---:|---:|---:|
| 2021–22 | 61.8% / 2 / 5R | +70.63 | +21.56 | 58.8% | +19.00 | +16.82 |
| 2023–24 | 61.8% / 2 / 5R | +64.64 | −1.43 | −4.4% | −8.51 | +2.89 |
| 2025–14 Jul 2026 | 70.5% / 4 / 5R | +35.90 | +9.77 | 98.6% | +9.46 | +15.77 |

### Frozen comparisons

Older tests start 5 July of the first year after warm-up and run through 31 December of the last year. Modern tests cover 1 January 2017 through 14 July 2026. Rolling tests cover 2021 through 14 July 2026. Closed trades only. Positions and pending orders at cutoffs are excluded. Only the last column uses variable spreads, 0.4 pip round-trip slippage and 0.5 pip per rollover unit. These costs are assumptions. Do not add overlapping periods or feeds.

| Pair, period and feed | Setup | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L | Stressed R |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| EURUSD 2004–11 ticks | 5R | 257 | 21.40 | +66.84 | 1.32 | +0.260 | 23.99 | 5/16 | +53.52 |
| EURUSD 2004–11 ticks | 4R | 166 | 16.87 | -30.78 | 0.78 | -0.185 | 35.60 | 3/14 | -35.02 |
| EURUSD 2009–11 ticks | 5R | 107 | 22.43 | +34.63 | 1.41 | +0.324 | 17.48 | 5/15 | +31.19 |
| EURUSD 2009–11 ticks | 4R | 78 | 15.38 | -20.03 | 0.70 | -0.257 | 22.06 | 2/11 | -22.02 |
| EURUSD 2009–11 HistData | 5R | 106 | 21.70 | +29.56 | 1.35 | +0.279 | 18.47 | 6/17 | +26.16 |
| EURUSD 2009–11 HistData | 4R | 73 | 12.33 | -29.89 | 0.54 | -0.409 | 30.81 | 1/12 | -36.99 |
| EURUSD 2012–16 Dukascopy | 5R | 106 | 20.75 | +23.98 | 1.28 | +0.226 | 12.10 | 3/9 | +19.45 |
| EURUSD 2012–16 Dukascopy | 4R | 71 | 25.35 | +17.80 | 1.33 | +0.251 | 7.18 | 3/7 | +15.31 |
| EURUSD 2012–16 HistData | 5R | 110 | 20.91 | +21.93 | 1.24 | +0.199 | 13.16 | 3/9 | +17.22 |
| EURUSD 2012–16 HistData | 4R | 74 | 24.32 | +14.71 | 1.26 | +0.199 | 8.22 | 3/9 | +12.09 |
| EURUSD 2017–26 IC Markets | 5R | 189 | 26.46 | +100.95 | 1.70 | +0.534 | 12.33 | 3/10 | +78.63 |
| EURUSD 2017–26 IC Markets | 4R | 98 | 33.67 | +59.83 | 1.88 | +0.611 | 10.70 | 3/9 | +50.49 |
| EURUSD 2017–26 Dukascopy | 5R | 185 | 27.57 | +110.77 | 1.80 | +0.599 | 11.35 | 4/11 | +91.79 |
| EURUSD 2017–26 Dukascopy | 4R | 99 | 31.31 | +48.77 | 1.69 | +0.493 | 12.41 | 2/12 | +39.56 |
| EURUSD 2017–26 HistData | 5R | 187 | 25.67 | +89.84 | 1.62 | +0.480 | 22.76 | 4/20 | +73.08 |
| EURUSD 2017–26 HistData | 4R | 101 | 30.69 | +45.57 | 1.61 | +0.451 | 16.04 | 2/13 | +34.96 |
| USDJPY 2008–11 HistData | 5R | 136 | 23.53 | +55.25 | 1.52 | +0.406 | 14.19 | 3/12 | +38.68 |
| USDJPY 2008–11 HistData | 4R | 95 | 21.05 | +2.79 | 1.04 | +0.029 | 19.64 | 3/18 | -1.05 |
| USDJPY 2012–16 Dukascopy | 5R | 141 | 14.18 | -25.36 | 0.80 | -0.180 | 45.01 | 3/21 | -42.37 |
| USDJPY 2012–16 Dukascopy | 4R | 82 | 19.51 | -4.95 | 0.93 | -0.060 | 15.98 | 2/11 | -21.83 |
| USDJPY 2017–26 IC Markets | 5R | 228 | 18.42 | +16.33 | 1.08 | +0.072 | 39.99 | 4/24 | +7.69 |
| USDJPY 2017–26 IC Markets | 4R | 128 | 19.53 | -8.95 | 0.92 | -0.070 | 40.66 | 2/16 | -17.48 |
| EURUSD rolling tests | reselect | 85 | 23.53 | +29.90 | 1.45 | +0.352 | 11.30 | 2/9 | +19.95 |
| EURUSD rolling tests | 4R | 56 | 35.71 | +38.54 | 2.03 | +0.688 | 10.70 | 2/7 | +35.47 |

### Clock evidence

Downloaded all 16 earlier UTC tick files via [the archived Dukascopy dataset](https://www.kaggle.com/datasets/mathurinache/dukascopy-forex-tick-data-20082019). The quote labels were reversed. Used the lower quote for five-minute returns. For a separate bid replay, required over 99% exact OHLC agreement with the existing late-2011 export. EURUSD matched 18,720 of 18,720 bars. USDJPY matched 18,347 of 18,719 so its tick replay was excluded. Earlier tick years lack that direct overlap. Tick counts serve as volume and do not affect signals.

HistData passed for EURUSD 2009–11 and USDJPY 2008–11. All seven used New York time. The existing 2012–15 checks still stand. EURUSD 2004–08 and USDJPY 2004–07 each failed at least one window. Excluded those entire archives. The unchanged verifier requires at least 50 consecutive M5 return pairs for both offsets, rank correlation at least 0.80 and a lead of at least 0.30 in every month and daylight saving regime. Similar prices do not establish independence.

Run research_emafib_h4.py, fetch_emafib_ticks.py, audit_emafib_ticks.py, research_emafib_tick_bars.py and research_emafib_older.py in that order using the project Python 3.14 environment. Results, trades, hashes and clock failures are under output/emafib_h4_20261217. Per-archive evidence is under output/emafib_extended/archive_checks.

## Matched archive follow-up, 2026-12-16

All 24 annual HistData M1 ZIPs for EURUSD and USDJPY from 2004 through 2015 passed HTTPS receipt, hash, member and CRC checks after retrying EURUSD 2006, 2010 and 2012. The earlier download failures below are superseded. Only 2012–15 passed the additional UTC clock check against the existing Dukascopy M5 reference. All eight of those archives used New York time. No clock was assumed for 2004–11. New Dukascopy chart requests did not provide usable earlier coverage.

Joined the eight verified annual archives to the previously verified 2016 data. Both feeds start trading flat on 5 July 2012 after 180 days of warm-up and end on 31 December 2016. The later start explains the difference from the April 2012 comparison below. No reoptimization. These overlapping price histories are a feed sensitivity check. All results use closed trades. EURUSD H4/H1 had one open or pending exposure at cutoff on each feed.

| Pair and feed, H4/H1 fixed 4R | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L | Combined cost R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| EURUSD HistData | 74 | 24.32 | +14.71 | 1.26 | +0.199 | 8.22 | 3/9 | +12.09 |
| EURUSD Dukascopy | 71 | 25.35 | +17.80 | 1.33 | +0.251 | 7.18 | 3/7 | +15.31 |
| USDJPY HistData | 86 | 22.09 | +5.80 | 1.08 | +0.067 | 15.35 | 2/10 | −10.23 |
| USDJPY Dukascopy | 82 | 19.51 | −4.95 | 0.93 | −0.060 | 15.98 | 2/11 | −21.83 |

The first seven metrics use standard costs. The final column uses the variable-spread replay and slippage and financing assumptions below. On EURUSD the stressed D1/H1 fixed 4R control returned −1.27R on HistData and +1.90R on Dukascopy. D1/H1 Fib 4 returned +12.48R and +13.56R from only two wins per feed. Keep EURUSD H4/H1 as the research candidate. Keep USDJPY out. No DEMO changes.

Run `.venv/Scripts/python audit_emafib_archives.py` followed by `.venv/Scripts/python research_emafib_matched_archives.py`. The audit stages receipts beside copies of the raw ZIPs. Results and trade histories are in `output/emafib_extended/matched_archives.json`.

## Older data, targets, timeframes and costs, 2026-12-16

**Keep retired. Prioritize EURUSD H4/H1 with 70.5% entry and fixed 4R for forward observation.** This gave a larger sample than the very long Fibonacci targets and stayed profitable across the four broker blocks under cost stress. The choice came after inspecting those blocks. They cannot serve as untouched forward evidence. USDJPY has no comparable case.

### Historical coverage and frozen checks

IC Markets, Dukascopy and verified HistData comparisons use 1 January 2017 through 14 July 2026. For older data, combined existing Dukascopy bid M5/H1/D1 exports from the November research archive and the regular Dukascopy folder. At the January 2016 overlap, 1,751/1,752 EURUSD and 1,752/1,752 USDJPY M5 closes matched within 0.000001. Used the regular export through the overlap. M5 starts 2 October 2011. The older test starts 1 April 2012 after warm-up and ends 31 December 2016. It is a backward historical check. Extending to 2005 needs more verified coverage. Partial chart-service downloads, unverified local clocks and incomplete years were excluded. The two vendors may have similar underlying prices.

The download attempt returned empty or partial early Dukascopy chart years, and the binary service refused a 2005 request. HistData's EURUSD 2005 HTTPS ZIP contained 315,635 cleaned minutes, with no complete UTC reference available for the clock check. A 2006 download was truncated. A separate 2013 HTTPS ZIP passed the clock audit (New York), producing 74,389 M5 candles. Its 5 July through December stand-alone check had no closed trades for the three tested configurations after warm-up. The longer HistData results below use the existing verified modern archive. See the audit outputs for subsequent receipts.

Before the wider sweep, ran the previously selected D1/H1 settings with strictly ordered, confirmed swings. The original strategy callbacks matched the accelerated screen in all eight early replays, including the one-pip test.

| Older Dukascopy | Trades | Win % | R | PF | R/trade | DD R | Longest W/L | 1 pip R | Combined costs R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| EURUSD 80% Fib 4 | 29 | 6.90 | +10.72 | 1.39 | +0.370 | 13.62 | 1/14 | +10.71 | +9.16 |
| EURUSD 70.5% fixed 4R | 42 | 21.43 | +2.83 | 1.09 | +0.067 | 9.40 | 2/8 | +2.81 | +1.38 |
| USDJPY 80% Fib 4 | 41 | 4.88 | −4.50 | 0.89 | −0.110 | 26.23 | 1/25 | −3.48 | −6.41 |
| USDJPY 70.5% fixed 4R | 56 | 12.50 | −23.31 | 0.54 | −0.416 | 29.16 | 2/17 | −31.28 | −34.10 |

### Expanded D1/H1 sweep

Each pair tested 10 entry fractions (0.705, 0.75, 0.786, 0.79, 0.80, 0.81, 0.82, 0.83, 0.85, 0.886) and eight Fib targets from 2.5 to 6 in half steps. Only the previous two settings were frozen. All 80 per pair made money on the modern broker sample. On older Dukascopy 63/80 EURUSD and 26/80 USDJPY did. Results share trades.

| Broker leader | Trades | Win % | R | PF | R/trade | DD R | W/L streaks | Modern Dukascopy R | Modern HistData R | Older Dukascopy R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| EURUSD 80% Fib 5.5 | 32 | 18.75 | +131.11 | 5.76 | +4.097 | 12.64 | 1/12 | +131.14 | +128.23 | −0.77 |
| USDJPY 88.6% Fib 5 | 35 | 8.57 | +93.58 | 3.67 | +2.674 | 20.88 | 1/19 | +50.70 | +42.26 | +15.52 |

EURUSD's longest closed trade lasted 293 days. USDJPY had only three modern broker wins and one older win. Choosing each pair's highest cumulative closed R through 2020, 2022 and 2024, then starting flat, selected EURUSD 80% Fib 6 each time. It earned +21.59R, +22.45R and 0R, with no closes and one outstanding exposure in the last test. USDJPY 88.6% Fib 5 earned +36.44R, −10.11R and −6.45R. All 15 USDJPY closes after 2022 lost. Each pair also had one outstanding exposure at the first cutoff. No synthetic liquidation.

### Timeframe comparison on IC Markets

Used the original fixed settings and ordered swings. The bias EMA uses the indicated higher timeframe. All variants keep the daily ATR(14) floor of 50 pips, 10/20 EMAs, 0.1% separation, N=3, minimum swing 10 pips, 09–19 UTC entry-bar opening labels and M5 fills. Cooldown is 10 entry bars for Fib 4 and zero for fixed 4R. M30 requires two consecutive M15 bars. The H4 test uses native broker candles and UTC Dukascopy candles. Older H4 is aggregated from H1. The limits and stops both remain available.

| Bias / entry | EURUSD Fib 4 R | EURUSD fixed 4R | USDJPY Fib 4 R | USDJPY fixed 4R |
|---|---:|---:|---:|---:|
| D1 / H1 | +84.02 | +43.11 | +35.42 | +22.62 |
| H4 / H1 | +36.43 | +59.83 | −52.16 | −8.95 |
| D1 / M30 | −4.06 | +4.82 | −17.89 | −20.71 |
| D1 / M15 | +10.14 | −3.51 | +12.43 | −10.69 |

### EURUSD H4/H1 fixed 4R

| Source | Trades | Win % | R | PF | R/trade | DD R | W/L streaks | Combined R | Severe R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Older Dukascopy | 79 | 26.58 | +24.52 | 1.42 | +0.310 | 7.18 | 3/7 | +21.74 | +18.28 |
| IC Markets | 98 | 33.67 | +59.83 | 1.88 | +0.611 | 10.70 | 3/9 | +50.49 | +44.11 |
| Dukascopy | 99 | 31.31 | +48.77 | 1.69 | +0.493 | 12.41 | 2/12 | +39.56 | +33.28 |
| Verified HistData | 101 | 30.69 | +45.57 | 1.61 | +0.451 | 16.04 | 2/13 | +34.96 | +28.39 |

Standard metrics through the streak column use configured spreads and commission. Combined and severe scenarios rerun fills with a 0.4 pip spread floor from 07–20 UTC, 1 pip otherwise and 3 pips within 15 minutes of 17:00 New York. Combined deducts 0.4 pip round-trip slippage and 0.5 pip per financing unit, severe 1 pip each. Wednesday rollover counts triple, weekends zero. These are adverse assumptions for both directions. Costs beyond spread are debited from closed R using actual fill-to-stop distance. They do not change trade paths, sizing or order callbacks. No historical swap rates, holiday adjustments, tick spreads or shared account gates. DD is closed R drawdown. The older H4 replay excluded one outstanding exposure.

Flat-start combined-cost broker results were +15.02R (2017–20), +16.82R (2021–22), +2.89R (2023–24) and +15.77R (2025 through 14 July 2026). The extra period starting 15 July produced no broker trades through 16 September and one Dukascopy loss of 1.03R through 18 November. This provides little new evidence.

Run `.venv/Scripts/python research_emafib_extended.py` with one worker. The script uses the archived Dukascopy files listed in `output/emafib_extended/inputs.json`. It writes the frozen checks, grid, selection, scenario trades, H4 checks and post-July tests there. Run `.venv/Scripts/python audit_emafib_archives.py` for additional HistData receipts and clock checks. No production or DEMO changes.

## Symbol selection, 2026-12-16

**Prioritize EURUSD for further testing. Keep retired.** EURUSD alone earned money in every broker block with fresh 70.5% entries and fixed 3R. Ordered swings did better on EURUSD. With the 78.6% entry and Fib 3 target, selecting the highest cumulative net R pair at each cutoff chose EURUSD three times. The same exercise with fresh 70.5% and fixed 3R picked USDCHF (−3.11R), USDJPY (−2.80R), then EURUSD (+15.62R).

The follow-up crossed six pairs with 50 ordered-swing configurations each. For fixed targets, entries were 61.8%, 66%, 70.5%, 75% and 78.6% with zero cooldown. Fib targets used 70.5%, 75%, 76.5%, 78.6% and 80% with 10 bars of cooldown. Both tested 2, 2.5, 3, 3.5 and 4 in their respective units. All other controls match the prior sweep. Ordered swings allow stop and limit orders. The 25 fixed settings also ran with fresh limits on EURUSD. These are exploratory tests selected after reviewing the same history.

### Continuous IC Markets replay, January 2017 through 14 July 2026

| Pair | 70.5% fixed 4R trades | Net R | 80% Fib 4 trades | Net R | Fib 4 since Jan 2025 |
|---|---:|---:|---:|---:|---:|
| EURUSD | 56 | +43.11 | 34 | +84.02 | +14.72 |
| GBPUSD | 96 | −3.90 | 64 | −7.03 | −8.40 |
| AUDUSD | 120 | +13.96 | 82 | −27.53 | −16.31 |
| NZDUSD | 109 | +6.21 | 74 | +1.12 | −8.71 |
| USDJPY | 74 | +22.62 | 61 | +35.42 | −7.31 |
| USDCHF | 60 | +17.43 | 38 | −19.99 | −7.33 |

### EURUSD, ordered swings

| Entry / target | Trades | Win % | Net R | PF | R/trade | DD R | Longest W/L | 1 pip R | Dukascopy R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 70.5% / fixed 3R | 58 | 43.10 | +40.76 | 2.18 | +0.703 | 6.47 | 6/6 | +34.60 | +48.12 |
| 70.5% / fixed 4R | 56 | 35.71 | +43.11 | 2.15 | +0.770 | 6.23 | 4/6 | +34.89 | +46.54 |
| 78.6% / Fib 3 | 36 | 19.44 | +60.06 | 2.96 | +1.668 | 11.64 | 1/11 | +48.20 | +62.24 |
| 80% / Fib 4 | 34 | 17.65 | +84.02 | 3.84 | +2.471 | 11.59 | 1/11 | +66.19 | +85.11 |

Fib 4 at 80% seeks about 19R per win, since the stop is 0.2 swings away and the target is 3.8 swings away. Six wins account for all gross gains. Both parameters are at the grid boundary. Fixed 4R had 20 winners. All 25 EURUSD settings in each family were profitable overall at standard costs, at one pip and on Dukascopy. The variants share trades. In the broker replay 24/25 ordered Fib settings and 15/25 ordered fixed settings made money in every block.

### Choosing pair and parameters together

Ranked all 300 by cumulative closed net R before each cutoff. Replayed each selection flat with 180 warm-up days and original callbacks. AUDUSD 70.5% Fib 3.5 earned +8.30R in 2021–22 (27 closes, one open or pending exposure excluded). EURUSD 80% Fib 4 earned +12.45R in 2023–24 (7 closes) and +14.72R in 2025 through 14 July 2026 (5 closes). Combined +35.48R from 39 closes. The two EURUSD tests each depended on one win. Choosing from fixed targets alone returned −9.46R, −7.70R and +2.55R. Continuous results group by close date and may include pre-cutoff entries. The flat replays avoid inheriting them.

The additional broker history through 17 September 2026 added no closes for either EURUSD leader. Dukascopy through 19 November added one loss each (−1.03R fixed, −1.04R Fib). These samples cannot establish forward performance. Prioritize a frozen EURUSD comparison using new data, with spread, slippage and overnight financing checks. No DEMO change.

Run `.venv/Scripts/python research_emafib_symbols.py` after the entry-rule study. See `symbols.json`, `eurusd_continuous.json` and `joint.json` under `output/emafib_rules_20261216/`. Use `flat_test` for selection results. The prior study's common-period, cost and portfolio limitations apply.

## Entry rules, 2026-12-16

**Keep retired.** On the 70.5% entry with fixed 3R, ordered swings earned the most across the four IC Markets blocks (+81.04R), with 38.52R drawdown versus 21.69R for the control. Fresh limits earned +77.31R with 24.90R drawdown. They led the recent block (+12.94R), but EURUSD contributed +15.62R in 12 trades. The other five pairs lost 2.68R together. On the retired settings none of the changes beat the control across the four blocks.

These are exploratory comparisons on previously examined history, including the recent period. No new holdout or parameter optimization. All four blocks start flat and use the six pairs, costs, warm-up and closed net R accounting described in the sweep below. The blocks cover 2017?20, 2021?22, 2023?24 and 1 January 2025 through 14 July 2026. The last block is shorter. Fixed 3R uses the prior sweep winner with no cooldown. Retired uses the 78.6% entry, Fib 3 target and 10-bar cooldown.

- **Ordered** requires a confirmed low strictly before the confirmed high for buys, reversed for sells. Same-bar anchors fail.
- **Fresh** requires the buy entry strictly below the latest M5 ask and every completed H1 ask low since the swing high strictly above entry, including the confirmation and signal bars. Sells use bid highs and entry above bid. The extreme candle itself is excluded because H1 cannot establish intrabar order. A prior touch disqualifies a setup even if price returned. This tests freshness and limit-only execution together.
- **Break** requires an H1 close above the previous confirmed fractal high by the time of the new high, reversed for sells. A wick or a close after the new extreme does not qualify. This rule is independent of anchor order.
- Apply filters at submission. Keep accepted orders until fill or the existing bias cancellation. Blocking a stale pending order can free the slot for later signals, so trade count can increase.

Run `.venv/Scripts/python research_emafib_rules.py` sequentially. Results in `output/emafib_rules_20261216/` include per-pair blocks, aggregate metrics and 16 recent callback checks. The original controls matched the earlier sweep. Independent per-bar checks matched trade times, direction, prices and net R for all eight combinations on EURUSD (fixed 3R, normal spread) and USDJPY (retired, one pip). All 42 EmaFib tests passed. Production logic and DEMO remain unchanged.

### Fixed 3R across four IC Markets blocks

| Rules | Trades | Win % | Net R | PF | R/trade | Max DD R | Longest W/L | 2017?20 R | 2021?22 R | 2023?24 R | Recent R | Recent 1 pip R | Recent Dukascopy R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| base | 439 | 30.98 | +74.49 | 1.23 | +0.170 | 21.69 | 4/10 | +66.44 | +14.09 | +0.72 | -6.76 | -9.41 | -22.40 |
| ordered | 519 | 29.67 | +81.04 | 1.21 | +0.156 | 38.52 | 4/15 | +69.57 | +19.06 | -18.27 | +10.68 | +7.97 | +0.76 |
| fresh | 422 | 30.09 | +77.31 | 1.25 | +0.183 | 24.90 | 5/15 | +62.97 | +11.19 | -9.78 | +12.94 | +10.22 | +2.74 |
| break | 526 | 28.71 | +56.47 | 1.14 | +0.107 | 33.80 | 4/17 | +60.45 | -7.92 | +9.09 | -5.14 | -6.74 | -5.83 |
| ordered+fresh | 422 | 30.09 | +77.31 | 1.25 | +0.183 | 23.88 | 5/15 | +62.97 | +10.16 | -8.75 | +12.94 | +10.22 | +2.74 |
| ordered+break | 485 | 27.63 | +38.51 | 1.11 | +0.079 | 34.26 | 4/18 | +38.98 | +4.43 | -9.50 | +4.59 | +1.88 | +1.64 |
| fresh+break | 414 | 28.74 | +54.06 | 1.18 | +0.131 | 22.68 | 4/13 | +46.02 | +1.43 | -0.74 | +7.36 | +4.64 | +1.24 |
| ordered+fresh+break | 415 | 28.67 | +53.04 | 1.17 | +0.128 | 22.68 | 4/13 | +46.02 | +0.40 | -0.74 | +7.36 | +4.64 | +1.24 |

### Retired across four IC Markets blocks

| Rules | Trades | Win % | Net R | PF | R/trade | Max DD R | Longest W/L | 2017?20 R | 2021?22 R | 2023?24 R | Recent R | Recent 1 pip R | Recent Dukascopy R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| base | 341 | 9.09 | +67.97 | 1.20 | +0.199 | 84.05 | 3/46 | +100.53 | -29.19 | -16.95 | +13.59 | +16.34 | +40.83 |
| ordered | 375 | 7.20 | -19.57 | 0.95 | -0.052 | 79.27 | 2/48 | +2.35 | +10.70 | -0.40 | -32.22 | -29.45 | -17.77 |
| fresh | 319 | 8.15 | +28.66 | 1.09 | +0.090 | 62.75 | 3/38 | -10.43 | +10.98 | +21.56 | +6.54 | +10.39 | +6.76 |
| break | 377 | 7.43 | -10.83 | 0.97 | -0.029 | 93.63 | 2/56 | +18.60 | -22.26 | +4.02 | -11.19 | -7.30 | +15.20 |
| ordered+fresh | 317 | 8.20 | +30.83 | 1.10 | +0.097 | 61.68 | 3/37 | -8.26 | +9.94 | +22.61 | +6.54 | +10.39 | +6.76 |
| ordered+break | 351 | 6.27 | -63.15 | 0.82 | -0.180 | 100.78 | 2/50 | -30.21 | +0.27 | +2.07 | -35.27 | -33.59 | -21.94 |
| fresh+break | 306 | 7.52 | +0.48 | 1.00 | +0.002 | 73.84 | 3/42 | -18.39 | +12.15 | +20.50 | -13.78 | -11.02 | -0.61 |
| ordered+fresh+break | 305 | 7.54 | +1.60 | 1.01 | +0.005 | 73.82 | 3/42 | -16.23 | +11.11 | +20.50 | -13.78 | -11.02 | -0.61 |

## Fresh sweep, 2026-12-16

**Keep retired.** The best of 264 settings by 2017–24 broker net R earned +81.25R, then lost 6.76R on the same six pairs from January 2025 through 14 July 2026. All three expanding-window selections lost money in the next period. No strategy, risk, symbol or deployment settings changed.

Run `.venv/Scripts/python research_emafib_sweep.py` from the repo root with one worker. The script writes the grids, selections, checks and pair breakdowns to `output/emafib_20261216/`. Negative target keys mean fixed R. Positive targets are multiples of the swing measured from the stop.

### Method

Used the corrected D1/H1 Retracement strategy on EURUSD, GBPUSD, AUDUSD, NZDUSD, USDJPY and USDCHF. USDCAD lacks comparable pre-2025 IC Markets history. Each period starts flat with 180 warm-up days. Each pair runs separately with 0.5% risk, configured spreads, commission and M5 bid/ask execution. Totals sum closed net R in close-time order. Drawdowns use that series. These are not pooled account returns. No swaps, variable spreads, extra slippage, news or shared portfolio gates. The July cutoff reflects common M5 coverage. Previous audits used recent history, so the final period is reserved for this sweep only.

The 72 core settings crossed fractal N of 2/3/4, entries of 50/61.8/70.5/78.6%, and swing targets of 1/1.618/2/3 or fixed 2R/3R. The first period's leaders shared N=3. At N=3, another 192 tests changed one setting at a time across all 24 entry/target pairs. Alternatives were EMAs 8/21 or 12/26, separation 0.05% or 0.15%, minimum swing 30 or 50 pips, or cooldown 0 or 24 bars. All retained D1 ATR minimum 50 pips, loss invalidation and H1 opening hours 09–19 UTC. No break-even or pending-age filter.

The fast screen caches completed indicators and skips to M5 touches. The retired 2020–25 control reproduced 229 trades, −20.82R and 84.05R drawdown. For all four recent configurations across both feeds and the spread check, original strategy and engine callbacks matched the screen trade by trade on times, sides, prices and net R. All 39 EmaFib tests passed.

### Selection and walk-forward

114 settings were profitable in aggregate and 13 in all three development blocks. Each expanding test selected the highest cumulative net R through the prior block. Retention divides test expectancy by training expectancy.

| Train | Selected entry / target / cooldown | Test | Train R/trade | Test R/trade | Test R | Retention |
|---|---|---|---:|---:|---:|---:|
| 2017–20 | 78.6% / Fib 3 / 10 | 2021–22 | +0.779 | −0.360 | −29.19 | −46% |
| 2017–22 | 78.6% / Fib 3 / 24 | 2023–24 | +0.379 | −0.233 | −19.09 | −61% |
| 2017–24 | 70.5% / fixed 3R / 0 | 2025–14 Jul 2026 | +0.216 | −0.107 | −6.76 | −50% |

The winner kept 10/20 EMAs, N=3, 0.1% separation and a 10-pip swing minimum. Its three development blocks earned +66.44R, +14.09R and +0.72R. Its recent loss deepened to −9.41R at one pip and −22.40R on Dukascopy. The two Fib 1.618 alternatives use a 50-pip minimum and 10-bar cooldown. They led on total R among Fib targets and on highest worst-block R respectively. Both were checked after seeing the primary test and are exploratory.

### IC Markets development, 2017–24

| Entry / target | Trades | Win % | Net R | PF | R/trade | Max DD R | Longest W/L |
|---|---:|---:|---:|---:|---:|---:|---:|
| Retired 78.6% / Fib 3 | 290 | 8.97 | +54.38 | 1.19 | +0.188 | 84.05 | 3/46 |
| 70.5% / fixed 3R | 376 | 31.91 | +81.25 | 1.30 | +0.216 | 17.78 | 4/10 |
| 70.5% / Fib 1.618 | 319 | 23.20 | +78.38 | 1.31 | +0.246 | 22.11 | 3/18 |
| 78.6% / Fib 1.618 | 218 | 17.89 | +68.80 | 1.37 | +0.316 | 22.00 | 3/21 |

### IC Markets, 1 January 2025 through 14 July 2026

| Entry / target | Trades | Win % | Net R | PF | R/trade | Max DD R | Longest W/L | 1 pip R | Dukascopy R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Retired 78.6% / Fib 3 | 51 | 9.80 | +13.59 | 1.27 | +0.266 | 20.97 | 1/18 | +16.34 | +40.83 |
| 70.5% / fixed 3R | 63 | 25.40 | −6.76 | 0.88 | −0.107 | 21.69 | 2/9 | −9.41 | −22.40 |
| 70.5% / Fib 1.618 | 49 | 16.33 | −2.14 | 0.95 | −0.044 | 20.40 | 2/15 | −2.22 | −9.99 |
| 78.6% / Fib 1.618 | 35 | 14.29 | +3.35 | 1.10 | +0.096 | 14.27 | 1/12 | +4.96 | −6.61 |

The retired settings earned +21.6R on EURUSD alone in the recent period. The other five pairs together lost roughly 8R. The strongest worst-block alternative retained about 30% of development expectancy, below MODERATE. A wider fixed spread can change which pending orders fill. None of these checks supports restarting DEMO.

## Retirement decision, 2026-09-25

Removed from `live_config.create_live_strategy_specs()` after the corrected six-pair broker backtest returned -20.82R with an 84.05R drawdown. The old apparent edge did not survive the combined tracking corrections and broker validation. EmaFibRunning remains a separate active strategy. Magic number 1001 is retained so existing EmaFibRetracement broker exposure and historical outcomes can still be identified.

This configuration change prevents new strategy signals after an updated bot starts. It does not cancel existing broker pending orders or close positions. Any outstanding EmaFibRetracement pending orders need to be cancelled separately on the trading host; filled positions retain their broker SL/TP. Stop the old process before starting the updated bot.

## Last DEMO settings, retained for research

See [the current logic and repaired-HistData review](ema_fib_retracement_review_20260923.md). Production settings and deployment were not changed by that review. Older validation figures below refer to their original code, datasets, and periods.

The [25 September correction and validation report](ema_fib_tracking_20260925.md) supersedes the earlier implementation findings. Accepted-order tracking now preserves the originating swing, uses execution-confirmed state, and recovers attributed orders through the existing ledger. That study held parameters, membership, and risk fixed; the subsequent retirement decision above removes the strategy from new DEMO runs. Legacy inherited orders without an origin remain explicitly unattributed.

Corrected 2020 through 2025 totals are +20.98R on Dukascopy and +51.34R on verified HistData, with 66.82R and 49.39R drawdowns. Both sources have WEAK first rolling tests and losing second tests. At a 1-pip spread, totals fall to -25.21R and +4.27R. The old MODERATE label is not a current validation verdict. All 150 tests pass. No numerical optimization or deployment was performed.

The additional broker M5 exports have arrived. NZDUSD and USDCHF cover the long-history comparison, but USDCAD M5/H1/D1 all start in January 2025, including on the repeated host export. This is the accepted history limit for the current setup; no further download is requested. See the [broker-history extension](ema_fib_broker_completion_20260925.md) for six matched pairs over 2020 through 2025 and seven pairs over the recent period. A seven-pair long-history broker comparison is unavailable.

The six-pair broker result is **-20.82R**, PF 0.91, with 84.05R closed-trade drawdown, versus +36.50R Dukascopy and +67.26R HistData on the same pairs. Broker USDCHF loses all 23 trades. The seven-pair broker result for January through 14 July 2026 is +1.78R from 23 trades. These results weaken the historical case for the current settings; no promotion or parameter change follows from this comparison.

```python
EmaFibRetracementStrategy(
    fib_entry=0.786,
    fib_tp=3.0,
    fractal_n=3,
    min_swing_pips=10,
    ema_sep_pct=0.001,
    cooldown_bars=10,
    invalidate_swing_on_loss=True,
    blocked_hours=(*range(20, 24), *range(0, 9)),  # H1 opening-hour labels 09:00–19:00 UTC
)
```

Former DEMO risk: global 0.5% per trade, without an override.
Former DEMO symbols: EURUSD, GBPUSD, AUDUSD, NZDUSD, USDJPY, USDCAD, USDCHF (7 pairs).

**Changes from 2026-03-22 config:** `cooldown_bars` 0→10, `invalidate_swing_on_loss` False→True, `fib_tp` 2.5→3.0. All three changes driven by the 2026-03-30 walk-forward (WF chose these in 2/3 or all 3 folds) and confirmed by the full param sweep.

**2026-04-28 strategy revisions (live params unchanged):**
- **#1 Swing snapshot at placement** — `notify_loss` now invalidates the swing that *produced* the trade (snapshotted at pending placement) rather than whichever fractal happens to be current at close time. Fixes a silent bug where new fractals forming during a trade caused the wrong swing to be marked used.
- **#2 D1 bias-flip cancellation** — pendings now cancel if either D1 or H1 EMA bias flips against the pending direction. Previously only H1 flips triggered cancellation.
- **#3 Position-open guard** — *attempted and reverted*. Set a `_position_open` flag on heuristic fill detection to suppress duplicate signal generation. Caused a dead-lock when `risk_manager` rejected signals (SL distance below `MIN_SL_PIPS=5`) — strategy's local pending state diverged from the executor, the heuristic fired on phantom pendings, and the flag never cleared. Reverted; portfolio manager already prevents duplicates. See Bug History.
- **#4 `notify_win` hook** — added to mirror `notify_loss`. The engine already routed WIN closes to it. Clears the snapshot state on wins.
- **#5 Recent-swing alignment filter** (`require_recent_swing_alignment`, default False) — added but **rejected by all 3 WF folds**. Available as a toggleable param.
- **#6 Pending max-age** (`pending_max_age_bars`, default 0 = disabled) — added but **rejected by all 3 WF folds**. Available as a toggleable param.

Net effect on trade count: ~33% fewer trades than pre-fixes (320 → 318 in IS sweep, but ~33% fewer in OOS WF aggregate). Per-trade expectancy *improved* (+0.427R → +0.525R OOS). Verdict remains MODERATE.

---

## Strategy Logic

- **Bias:** D1 and H1 EMA 10/20 directions must agree. Separation `ema_sep_pct` applies to H1. D1 also needs 14-bar simple ATR of at least 50 pips. There is no close-above-both-EMAs condition.
- **Swing:** Fractal-based swing high/low detection on H1 (N bars each side). Must be at least `min_swing_pips` in size.
- **Entry:** PENDING order at `fib_entry` level of the swing. Cancellation if D1 or H1 bias flips before fill, checked during H1 processing. An accepted pending/open order owns its slot until an authoritative terminal outcome; H1 candle touches do not establish fills.
- **SL:** At the opposite swing high/low.
- **TP:** `swing_low + fib_tp × swing_range` (BUY) or `swing_high − fib_tp × swing_range` (SELL). E.g. fib_tp=3.0 means TP at 3× the swing range from the swing origin.
- **Session filter:** Restricts new proposals by H1 opening hour. Indicator updates and pending management still run. Allowed 09:00–19:00 candle labels imply decisions after approximately 10:00–20:00 UTC.
- **Cooldown:** After a loss, entries wait until the H1 counter reaches its saved value plus `cooldown_bars`. This counts observed bars, not elapsed wall-clock hours.
- **Swing invalidation:** A confirmed loss marks the accepted order's originating price pair as used. Rejected proposals cannot overwrite it. A legacy loss without a saved setup identity applies cooldown without guessing an origin.

---

## Full Backtest (2026-03-30, current config)

Symbols: 7 forex pairs + XAUUSD (included by default in run_backtest.py).
Data range: 2016–2026.

| Metric | Value |
|--------|-------|
| Trades | 450 |
| Win rate | 11.3% (51W / 399L) |
| Total R | +250.5R |
| Profit factor | 1.63 |
| Expectancy | +0.56R |
| Max drawdown | 31.1R (22.2%) |
| Best win streak | 3 |
| Worst loss streak | 25 |
| Avg win | +12.73R |
| Avg loss | −1.00R |

Note: XAUUSD is included in run_backtest.py SYMBOLS. For WF and param sweep, XAUUSD is excluded (7 forex pairs only) — see Walk-Forward section.

---

## Walk-Forward History

| Date | Config | Folds | OOS trades | OOS total R | OOS expectancy | Avg retention | Verdict |
|------|--------|-------|------------|-------------|----------------|---------------|---------|
| Pre-2026-03 | fib_entry=0.618, fib_tp=2.0, fractal_n=3, min_swing=10 | 3 | ~551 | +407R | +0.739 | 118% | INFLATED — before D1 fill bug fix |
| 2026-03-20 | fib_entry=0.618 (original post-fix) | 3 | — | ~+2.9R | ~breakeven | — | FAIL — original params barely profitable after fix |
| 2026-03-21 | fib_entry=0.786, fib_tp=2.5, blocked=(20-23,0-8) | 3 | — | +45.1R | positive | ~70% | MODERATE — per-fold detail not recorded; had SPREAD_PIPS bug |
| 2026-03-30 | fib_entry=0.786, fib_tp=3.0, cool=10, inv=True, blocked=(20-23,0-8) | 3 | 260 | +110.9R | +0.427R | 67% | MODERATE (SPREAD_PIPS bug fixed; XAUUSD excluded) |
| 2026-04-28 | same + fixes #1 (swing snapshot), #2 (D1 cancel), #4 (notify_win), #5/#6 added (off by default) | 3 | 173 | +90.9R | +0.525R | 58% | MODERATE — fewer trades, higher per-trade edge |

### Walk-forward 2026-04-28 (post-fixes, current authoritative)

7 forex pairs. Fixes #1 (swing snapshot at placement), #2 (D1 bias-flip cancellation), #4 (`notify_win` cleanup hook) active. Filters #5 (recent-swing alignment) and #6 (pending max age) added but **not selected by any fold**.

| Fold | Train | Test | Best params | IS R | OOS R | IS Exp | OOS Exp | OOS WR | OOS PF | Retain |
|------|-------|------|-------------|------|-------|--------|---------|--------|--------|--------|
| 1 | 2016–2020 | 2020–2022 | fib_tp=3.0, sw=10, ema=0.001, cool=0, inv=Y, align=N, pend_age=0 | +135.2 | +53.7 | +0.979 | +0.977 | 14.5% | 2.14 | **100%** |
| 2 | 2018–2022 | 2022–2024 | fib_tp=3.0, sw=10, ema=0.001, cool=10, inv=Y, align=N, pend_age=0 | +91.1 | +27.3 | +1.059 | +0.333 | 9.8% | 1.37 | 31% |
| 3 | 2020–2024 | 2024–2026 | fib_tp=2.0, sw=10, ema=0.001, cool=10, inv=Y, align=N, pend_age=0 | +92.4 | +9.9 | +0.646 | +0.274 | 13.9% | 1.32 | 42% |
| **Agg** | | | | | **+90.9R** | | **+0.525R** | | | **58%** |

**Verdict: MODERATE** — all 3 folds OOS positive. Slight retention drop vs 2026-03-30 (67% → 58%) reflects the legitimate behaviour change in fixes #1 and #2 (more accurate swing invalidation, additional D1-cancel cancellations) — the strategy now generates ~33% fewer trades but each one carries higher edge (+0.525R vs +0.427R per trade).

**New-filter conclusion (definitive):** All 3 folds chose `align=False, pend_age=0`. The recent-swing alignment filter (#5) and pending max-age (#6) **do not improve OOS performance** for this strategy. They remain available as toggleable params (defaults False / 0) but should not be enabled.

### Live-suite pending expiry tests (2026-05-08)

Question tested: standalone pending-age tests may miss portfolio effects because EmaFib pendings consume global `MAX_OPEN_TRADES` slots in the demo suite. A full suite replay was run with `MAX_OPEN_TRADES=8` and `MAX_DAILY_LOSS_PCT=2%`, varying only EmaFibRetracement pending invalidation.

| Scenario | Trades | Win% | Total R | PF | Exp | Max DD | Max-open blocks |
|----------|--------|------|---------|----|-----|--------|-----------------|
| Baseline (no extra expiry) | 2417 | 27.2 | **+842.6R** | 1.47 | **+0.349R** | 28.2R | 205 |
| Virtual TP reached before fill | 2644 | 25.2 | +777.5R | 1.39 | +0.294R | 35.1R | 229 |
| Price moved 1R away before fill | 2642 | 24.6 | +516.6R | 1.25 | +0.196R | 45.5R | 161 |
| Price moved 1.5R away before fill | 2679 | 24.2 | +477.5R | 1.23 | +0.178R | 48.5R | 167 |
| Price moved 2R away before fill | 2707 | 24.0 | +488.7R | 1.23 | +0.181R | 53.1R | 177 |

Conclusion: extra pending expiry should stay **off**. The move-away rules reduced global max-open blocks, but the freed capacity was redeployed into lower-quality trades and the suite lost substantial total R with larger drawdowns. Virtual-TP expiry also worsened results and increased max-open blocks.

---

### Walk-forward 2026-03-30 (superseded — pre-fixes)

7 forex pairs only. XAUUSD excluded (strategy pip_sizes dict does not include it; results would be misleading).
SPREAD_PIPS bug fixed in walk_forward.py (`SPREAD_PIPS` → `config.BACKTEST_SPREAD_PIPS`).

| Fold | Train | Test | Best params | IS R | OOS R | IS Exp | OOS Exp | OOS WR | OOS PF | Retain |
|------|-------|------|-------------|------|-------|--------|---------|--------|--------|--------|
| 1 | 2016–2020 | 2020–2022 | fib_tp=3.0, min_sw=10, ema_sep=0.001, cool=10, inv=True | +126.1 | +61.4 | +0.712 | +0.682 | 12.2% | 1.78 | 96% |
| 2 | 2018–2022 | 2022–2024 | fib_tp=3.0, min_sw=10, ema_sep=0.001, cool=10, inv=True | +102.0 | +26.8 | +0.703 | +0.244 | 9.1% | 1.27 | 35% |
| 3 | 2020–2024 | 2024–2026 | fib_tp=2.0, min_sw=10, ema_sep=0.001, cool=10, inv=True | +110.3 | +22.7 | +0.528 | +0.378 | 15.0% | 1.44 | 72% |
| **Agg** | | | | | **+110.9R** | | **+0.427R** | | | **67%** |

fib_entry=0.786 was unanimous across all 3 folds (not shown above as it was always the winner).

**Verdict: MODERATE** — all 3 folds OOS positive. Fold 2 (2022–2024) is the weak link (35% retention) — that period had violent trend reversals. Fold 1 is exceptional (96%).

---

## Parameter Sweep History

### Sweep 1 (pre-bug-fix era)
Optimized fib_entry=0.618, fib_tp=2.0 as defaults. Walk-forward showed STRONG but was inflated by D1 fill bug.

### Sweep 2 (2026-03-20 — post entry_timeframe fix)
Grid: fib_entry [0.5, 0.618, 0.786], fib_tp [1.5, 2.0, 2.5, 3.0], fractal_n [2, 3, 5], min_swing_pips [10, 20, 30], ema_sep_pct [0.0, 0.001], cooldown_bars [0, 10], invalidate_swing_on_loss [True, False], swing_max_age [50, 100, 200].
**Bug:** `blocked_hours` not passed to strategy — used wrong default `(16–23)` instead of proven winner `(20-23, 0-8)`. Results were IS-only estimates, not aligned with walk-forward config. Superseded by Sweep 3.

### Sweep 4 (2026-04-28 — post-fixes, with align + pend_age axes)

Grid: 2592 combos. Same axes as Sweep 3 but with `swing_max_age` fixed at 100 (proven irrelevant) and `fractal_n` reduced to {2, 3}. Two new axes added: `require_recent_swing_alignment` ∈ {False, True} and `pending_max_age_bars` ∈ {0, 24, 48}. 7 forex pairs.

**Top by expectancy (min 200 trades):**

| fib_e | fib_tp | frac | sw_pip | ema_s | cool | inv | align | pend_age | trades | WR% | TotalR | PF | Expect | MaxDD | Streak |
|-------|--------|------|--------|-------|------|-----|-------|----------|--------|-----|--------|----|--------|-------|--------|
| 0.786 | 3.0 | 3 | 10 | 0.001 | 10 | Y | N | 0 | 318 | 12.6% | +228.3 | 1.82 | **+0.718** | 22.0 | 22 |
| 0.786 | 3.0 | 3 | 10 | 0.001 | 0 | Y | N | 0 | 320 | 12.5% | +226.3 | 1.81 | +0.707 | 22.0 | 22 |
| 0.786 | 3.0 | 2 | 10 | 0.001 | 10 | Y | N | 0 | 496 | 12.5% | +345.1 | 1.80 | +0.696 | 22.0 | 22 |
| 0.786 | 2.0 | 3 | 10 | 0.001 | 0 | N | N | 0 | 328 | 18.0% | +208.4 | 1.77 | +0.635 | 18.0 | 18 |
| 0.786 | 2.5 | 3 | 10 | 0.001 | 10 | Y | N | 0 | 321 | 14.3% | +201.4 | 1.73 | +0.628 | 22.0 | 22 |

**Demo config baseline = sweep optimum** at +0.718R expectancy / +228.3R / 318 trades / PF 1.82 / MaxDD 22R. No grid combination beats it.

**New-filter ablation on the demo config:**

| align | pend_age | trades | WR% | Total R | PF | Expectancy |
|-------|----------|--------|-----|---------|-----|-----------|
| N | 0 (live) | 318 | 12.6% | +228.3 | 1.82 | **+0.718** |
| N | 24 | 559 | 9.3% | +152.1 | 1.30 | +0.272 |
| N | 48 | 391 | 11.3% | +210.5 | 1.61 | +0.538 |
| Y | 0 | 461 | 8.5% | +73.5 | 1.17 | +0.159 |
| Y | 24 | 579 | 7.6% | +25.0 | 1.05 | +0.043 |
| Y | 48 | 500 | 8.2% | +61.9 | 1.13 | +0.124 |

Both new filters degrade expectancy. Counterintuitively, enabling them *increases* trade count (alignment skips wrong-direction signals so the next correct-direction one fires sooner; pend_age cancels stale pendings, freeing the strategy to retry). The extra trades have lower edge.

**Key findings:**
- `fib_entry=0.786` dominates (every top row).
- `fib_tp=3.0` beats 2.5 and 2.0 by expectancy; 2.0 wins on win-rate (18%) but worse R.
- `fractal_n=3` slightly better on quality; `fractal_n=2` doubles trade count at modest expectancy cost.
- `cooldown_bars=10` ≥ 0; `invalidate_swing_on_loss=True` ≥ False (small diff).
- `require_recent_swing_alignment=False` and `pending_max_age_bars=0` dominate (defaults).
- `ema_sep_pct=0.001` required — ema_sep=0 produces high-trade-count low-edge regime.

---

### Sweep 3 (2026-03-30 — correct session filter)
Grid: same as Sweep 2 (2592 combos). `blocked_hours=(20-23, 0-8)` now correctly passed to every strategy instance. 7 forex pairs only.

**Top by expectancy (min 200 trades):**

| fib_e | fib_tp | frac | sw_pip | ema_s | cool | inv | sw_age | trades | WR% | TotalR | PF | Expect | MaxDD | Streak |
|-------|--------|------|--------|-------|------|-----|--------|--------|-----|--------|----|--------|-------|--------|
| 0.786 | 3.0 | 3 | 10 | 0.001 | 10 | Y | 50/100/200 | 320 | 12.8% | +247.8 | 1.89 | +0.774 | 21.0 | 21 |
| 0.786 | 3.0 | 3 | 10 | 0.001 | 0 | Y | any | 322 | 12.7% | +245.8 | 1.87 | +0.763 | 21.0 | 21 |
| 0.786 | 3.0 | 3 | 10 | 0.001 | 0 | N | any | 324 | 12.7% | +243.8 | 1.86 | +0.752 | 22.0 | 22 |
| 0.786 | 3.0 | 2 | 10 | 0.001 | 0/10 | Y | any | 496 | 12.3% | +349.2 | 1.80 | +0.704 | 22–24 | 22 |
| 0.786 | 2.5 | 3 | 10 | 0.001 | 10 | Y/N | any | 323 | 14.6% | +219.4 | 1.80 | +0.679 | 21.0 | 21 |
| 0.786 | 2.0 | 3 | 10 | 0.001 | 0 | N | any | 330 | 18.2% | +224.1 | 1.83 | +0.679 | 17.0 | 17 |

**Key findings:**
- `fib_entry=0.786` dominates all top rows — confirmed.
- `fib_tp=3.0` beats 2.5 (+0.774R vs +0.679R expectancy) and has higher PF.
- `swing_max_age` makes **zero difference** (50/100/200 produce identical results) — fixed at 100.
- `cooldown_bars=10` gives marginally fewer trades with same or slightly better expectancy.
- `invalidate_swing_on_loss` has minimal IS effect at these settings, but WF chose True in all 3 folds.
- `ema_sep_pct=0.001` is required for top performance.
- `fractal_n=3` slightly better than 2 on quality (expectancy); fractal_n=2 wins on total R.
- Old demo config (fib_entry=0.618, fib_tp=2.0): +0.281R expectancy, far below best.

---

## Bug History

- **D1/H4 fill bug (fixed 2026-03-19):** Simulated execution didn't gate fills by timeframe. D1 bars could trigger SL/TP on positions in the same bar they were opened. After fix, results dropped from ~+407R to ~+2.9R (original 0.618 params). Confirmed original WF was overstated.
- **`blocked_hours` missing from param_sweep.py (fixed 2026-03-30):** Strategy was instantiated in the sweep loop without passing `blocked_hours`, so every combo used the wrong default `(16–23)` instead of the proven winner `(20-23, 0-8)`. Sweep 3 fixes this.
- **`SPREAD_PIPS` NameError in walk_forward.py (fixed 2026-03-30):** `test_oos()` referenced `SPREAD_PIPS` which was never defined. Should be `config.BACKTEST_SPREAD_PIPS`. Walk-forward run on 2026-03-21 crashed after fold 1 optimization but before OOS testing — explains why per-fold numbers were never recorded. Walk-forward 2026-03-30 is the first correctly-completed run.
- **Phantom-pending dead-lock (introduced + reverted 2026-04-28):** A short-lived attempt to add a `_position_open` flag (set on heuristic fill, cleared on `notify_loss`/`notify_win`) silently dead-locked the strategy. With `fib_entry=0.786` and `min_swing_pips=10`, a 10-pip swing produces a 2.14-pip SL distance — below `config.MIN_SL_PIPS=5` — so `risk_manager.process` rejects the signal. The strategy didn't know about the rejection, so it had a phantom `_pending_entry` pointing nowhere. The fill heuristic later fired on the phantom, set `_position_open=True`, and no `notify_loss`/`notify_win` ever cleared it (no real trade existed). One symbol stuck → eventually all 7 stuck. Trade count collapsed from 320 to 37 (all in 2016). Reverted: portfolio manager already prevents duplicate orders, so the noise-reduction benefit wasn't worth the failure mode.

---

## Per-Symbol Breakdown (IS, 2016–2026, current config, 2026-04-28)

| Symbol | Trades | WR% | Total R | PF | Expectancy | MaxDD |
|--------|--------|-----|---------|-----|-----------|-------|
| EURUSD | 30 | 23.3% | +67.2R | 3.92 | +2.240 | 17R |
| USDJPY | 57 | 15.8% | +66.1R | 2.38 | +1.160 | 20R |
| USDCHF | 30 | 16.7% | +39.0R | 2.56 | +1.299 | 11R |
| AUDUSD | 60 | 11.7% | +35.6R | 1.67 | +0.594 | 11R |
| NZDUSD | 55 | 9.1% | +11.0R | 1.22 | +0.200 | 15R |
| USDCAD | 31 | 9.7% | +9.7R | 1.34 | +0.311 | 21R |
| GBPUSD | 55 | 7.3% | -0.2R | 1.00 | -0.003 | 19R |

GBPUSD looks like a drag (breakeven over 10yr IS). GBPUSD removal was tested via walk-forward (2026-03-30) — **do not remove**. See below.

### GBPUSD removal WF test (2026-03-30)

| | 7 pairs | 6 pairs (no GBPUSD) |
|--|---------|---------------------|
| Fold 1 OOS expect | +0.682R (96%) | +1.203R (100%) |
| Fold 2 OOS expect | +0.244R (35%) | +0.538R (42%) |
| Fold 3 OOS expect | **+0.378R (72%)** | **+0.088R (9%)** |
| Agg OOS R | +110.9R, 260 trades | +94.7R, 150 trades |
| Avg retention | **67%** | **50%** |

Folds 1 and 2 improve without GBPUSD, but fold 3 (2024–2026) collapses to near-breakeven. GBPUSD contributed positively in the most recent OOS period despite poor IS stats. Removing based on IS performance is overfitting. Keep 7 pairs.

---

## Notes

- **XAUUSD:** Included in `run_backtest.py` SYMBOLS but excluded from WF/sweep (7 forex pairs only). Strategy's internal `pip_sizes` dict doesn't include XAUUSD — it falls back to 0.0001 default, which means pip-based filters (min_swing_pips, min_d1_atr_pips) don't work correctly for gold. Add `'XAUUSD': 0.10` to the strategy's pip_sizes dict if testing gold seriously.
- **fib_tp=2.0 in fold 3:** The most recent WF fold (2024–2026) chose fib_tp=2.0 not 3.0. This is the only disagreement across the 3 folds. The full IS sweep strongly favours 3.0. Monitoring live performance will clarify.
- **MODERATE, not STRONG:** Fold 2 (2022–2024) shows only 35% retention. That period was unusually volatile (COVID recovery, rapid Fed hikes). The strategy still profited OOS in all 3 folds.

---

## Running alongside EmaFibRunning

Portfolio manager now keys positions by `(symbol, strategy_name)` — both strategies can hold concurrent positions on the same symbol. Blocking analysis (IS, 7 pairs, 2016–2026):

- EmaFibRunning blocking EmaFibRetracement: **17 trades (all losses)** — EmaFibRunning's occupancy filters out bad EmaFibRetracement entries, saving 17R.
- EmaFibRetracement blocking EmaFibRunning: **101 trades (+76.6R net)** — EmaFibRetracement's pending orders were suppressing 45% of EmaFibRunning's signals, especially GBPUSD (35 blocked, +40R).

Combined unblocked IS result: 519 trades, +284.1R, MaxDD 28.5R (~14.3%). Peak simultaneous positions: 5.

## Next Steps

- [ ] Monitor demo performance against backtest expectancy (post-fixes: +0.718R/trade solo IS, +0.525R/trade OOS WF)
- [ ] After 50+ live trades on the post-fix code, compare live expectancy vs backtest to validate the fixes don't show unexpected behaviour
- [ ] `require_recent_swing_alignment` and `pending_max_age_bars` ship as toggleable params but are **off by default** based on WF + sweep evidence
- [ ] Add `'XAUUSD': 0.10` to strategy pip_sizes if running gold seriously
