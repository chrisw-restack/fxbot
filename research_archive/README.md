# Historical research scripts and transcripts

Use [the backtest guide](../README_backtest.md) for current research commands.
The scripts here preserve their original hard-coded grids, costs, and output.
They are part of the historical record. Some replay all available CSV history.
Review the data window and use an isolated checkout with the original data and
code revision before reproducing an old run.

| Original script | Study |
|---|---|
| `param_sweep.py` | Original EmaFib Retracement grid |
| `param_sweep_lbs.py` | London Breakout grid |
| `param_sweep_running.py` | EmaFib Running grid |
| `param_sweep_smc_reversal.py` | SMC Reversal grid |
| `param_sweep_three_line_strike.py` | Three Line Strike grid |

From the repo root, the historical invocation is
`python -m research_archive.param_sweep_lbs` or the corresponding module name.
The contents were moved verbatim. The pre-cleanup paths are also available in
revision `5bd3bee`. The five files in `ims_transcripts/` preserve the original
console output, including old data paths and execution assumptions.
