# Strategy research handover · 18 December 2026

## Next objective

Make the research process consistent across strategies while leaving room to investigate unexpected results. The first task is to review the methodology and propose how to pilot it. The user has deferred reassessing the running strategies. Wait for a specific request before running a pilot, changing settings or deploying anything.

## Where to start

1. Read [AGENTS.md](AGENTS.md) and [STRATEGY_RESEARCH.md](STRATEGY_RESEARCH.md). The first directs future research to the second. Check local changes with `git status --short`. At handover the protocol was untracked and the project instructions had local edits. Use this checkout or verify the files are present.
2. Read the latest entries in the [EmaFib log](strategy_log/ema_fib_retracement.md) and [DEMO audit](strategy_log/live_demo_audit.md) as a worked example. Check [live_config.py](live_config.py) and [config.py](config.py) for current settings. Distinguish local configuration from confirmed activity on the trading PC.
3. Identify checks every candidate needs, checks triggered by a specific risk, and reasons to stop. Propose how to handle mixed walk-forward results, sparse trades and previously viewed history before seeing new returns.

## EmaFib lessons to carry forward

The frozen EURUSD H4/H1 variant was historically profitable. Its fixed-parameter walk-forward retention was 56.6% under standard costs and 30.2% under stress. The configuration had already seen that history. The quote replay checked execution assumptions. It provided no new independent profitability evidence.

The 15 July through 20 November 2026 EURUSD holdout is now used for EmaFib. Five orders cancelled and both filled trades lost. The sample was inconclusive. Check data use separately for each future review. The user approved a DEMO forward test at 0.25% risk. Activation on the trading PC was unconfirmed at handover. No LIVE approval.

## Suggested next decision

The current proposal is to try the protocol on two or three different strategies when requested, then decide which repeated steps justify shared Python tools or a Codex skill. No skill has been created. Keep the protocol as the shared reference. Record exceptions and their reasons in each strategy log. Explain findings in plain language, especially what changed the conclusion and what remains unknown.
