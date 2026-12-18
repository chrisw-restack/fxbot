"""Reprice saved folds at historical policy-rate proxies with parameters frozen."""

import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd

from audit_strategy_research import OUTPUT, file_hash, save_json
from research_candidates import FAMILIES
from research_strategy_session import (
    INITIAL_BALANCE, LoadedBars, CostedExecution, append_ledger, artifact_link,
    deadline_check, format_metrics, read_json, replay, summarize,
)

BIS_URL = 'https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip'
USD_URL = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFF&cosd=2011-01-01&coed=2025-12-31'
AREAS = {'AU': 'AUD', 'CA': 'CAD', 'CH': 'CHF', 'GB': 'GBP', 'JP': 'JPY', 'NZ': 'NZD', 'US': 'USD', 'XM': 'EUR'}
SCENARIOS = {'policy_3pct': (0.03, 1), 'policy_5pct': (0.05, 1), 'policy_3pct_double_slip': (0.03, 2)}


def load_rates(directory):
    bis = directory / 'bis_policy_rates.zip'
    usd = directory / 'effective_fed_funds.csv'
    data = pd.read_csv(bis, usecols=[3, 4, 5, 6])
    data.columns = ['frequency', 'area', 'date', 'rate']
    data = data[data.frequency.str.startswith('D:')].assign(area=data.area.str[:2])
    data = data[data.area.isin(AREAS)].copy()
    data['date'] = pd.to_datetime(data.date)
    panel = data.pivot(index='date', columns='area', values='rate').rename(columns=AREAS)
    period = pd.date_range('2011-01-01', '2026-07-13')
    panel = panel.reindex(panel.index.union(period)).sort_index().ffill().loc[period]
    effective = pd.read_csv(usd, parse_dates=['observation_date']).set_index('observation_date').DFF
    effective = pd.to_numeric(effective, errors='coerce')
    panel.loc[effective.index, 'USD'] = effective.ffill()
    # Use the prior day's known benchmark. 2026 dates use the BIS policy series
    # where the downloaded effective-rate extract ends.
    panel = panel.shift(1).iloc[1:] / 100
    if panel.isna().any().any() or set(panel.columns) != set(AREAS.values()):
        raise ValueError('Benchmark rate panel is incomplete')
    provenance = {'bis_policy_rates': {'url': BIS_URL, 'file': str(bis), 'sha256': file_hash(bis)},
                  'fed_effective_rate': {'url': USD_URL, 'file': str(usd), 'sha256': file_hash(usd)},
                  'first_date': panel.index[0], 'last_date': panel.index[-1]}
    return panel, provenance


def cost_factory(panel, premium, slip_multiple):
    class BenchmarkedExecution(CostedExecution):
        def __init__(self, balance, symbol, rr, start, end):
            super().__init__(balance, symbol, rr, start, end)
            self.slip_price *= slip_multiple
            local_rates = panel.loc[[time.date() for time in self.rollover_times]]
            if symbol in ('XAUUSD', 'USA100'):
                annual = local_rates.USD + premium + (0.015 if symbol == 'USA100' else 0.0)
                self.long_rates = self.short_rates = annual.clip(lower=0).to_list()
            else:
                difference = local_rates[symbol[3:]] - local_rates[symbol[:3]]
                self.long_rates = (premium + difference).clip(lower=0).to_list()
                self.short_rates = (premium - difference).clip(lower=0).to_list()

        def _funding_charge(self, first, stop, notional, position):
            rates = self.long_rates if position['direction'] == 'BUY' else self.short_rates
            rate_days = sum(self.rollover_weights[i] * rates[i] for i in range(first, stop))
            return notional * rate_days / 360

    return BenchmarkedExecution


def scenario_run(candidate, manifest, sources, baseline, saved_folds, name, factory, output, deadline):
    out = output / 'cost_sensitivity' / candidate / name
    family = FAMILIES[manifest['family']]
    symbol = manifest['symbol']
    out.mkdir(parents=True, exist_ok=True)
    frozen = {'candidate': candidate, 'scenario': name, 'params': [f['selected_index'] for f in saved_folds],
              'rates': sources, 'scenario_parameters': list(SCENARIOS[name]),
              'created_from_manifest': manifest['versions'], 'previously_seen_oos': True}
    lock = out / 'manifest.json'
    if lock.exists() and read_json(lock)['scenario_parameters'] != frozen['scenario_parameters']:
        raise ValueError(f'Repricing assumptions changed for {candidate}/{name}')
    save_json(lock, frozen)
    mark = INITIAL_BALANCE
    repriced = []
    data = LoadedBars(manifest['sources'], family.tf_entry, family.tf_fill)
    for fold in saved_folds:
        deadline_check(deadline)
        path = out / f'fold_{fold["fold"]:02d}.json'
        if path.exists():
            item = read_json(path)
        elif 'oos' not in fold:
            item = fold
            save_json(path, item)
        else:
            value = family.grid[fold['selected_index']]
            start, boundary, stop = (datetime.fromisoformat(fold[key])
                                     for key in ('train_start_utc', 'test_start_utc', 'test_end_utc'))
            ins = replay(data, family, symbol, value, start, boundary, INITIAL_BALANCE,
                         detail=False, execution_factory=factory)
            oos = replay(data, family, symbol, value, boundary, stop, mark,
                         detail=True, execution_factory=factory)
            expectancy = ins['metrics']['expectancy']
            item = {**fold, 'train': ins, 'oos': oos,
                    'retention_pct': oos['metrics']['expectancy'] / expectancy * 100 if expectancy > 0 else None}
            save_json(path, item)
        if 'oos' in item:
            mark = item['oos']['ending_equity_usd']
        repriced.append(item)
        append_ledger(candidate, f'{name}-fold-{fold["fold"]}',
                      f'Previously seen OOS, {name}, fixed parameters, fold {fold["fold"]} saved. '
                      f'{artifact_link(path, "Repriced fold")}.')
    summary = summarize(baseline, repriced)
    summary_path = out / 'summary.json'
    save_json(summary_path, summary)
    line = (f'Previously seen OOS, {name}, fixed parameters. '
            f'{format_metrics(summary["oos_metrics"], summary["chained_max_equity_dd_pct"])}. '
            f'{artifact_link(summary_path, "Cost sensitivity")}.')
    append_ledger(candidate, name, line)
    print(candidate, line, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--ids', nargs='+')
    parser.add_argument('--stop-starting-at', type=datetime.fromisoformat)
    args = parser.parse_args()
    panel, sources = load_rates(args.output / 'cost_inputs')
    for summary_path in sorted((args.output / 'runs').glob('*/summary.json')):
        original = read_json(summary_path)
        candidate = summary_path.parent.name
        if args.ids is not None and candidate not in args.ids:
            continue
        if args.ids is None and (original['oos_folds_executed'] != 5 or original['oos_metrics']['trades'] <= 100
                                 or original['chained_max_equity_dd_pct'] >= 20
                                 or float(original['oos_metrics']['pf']) < 1.0):
            continue
        manifest = read_json(summary_path.with_name('manifest.json'))
        for item in manifest['sources']['prepared'].values():
            if file_hash(Path(item['path'])) != item['sha256']:
                raise ValueError(f'Replay source changed for {candidate}: {item["path"]}')
        for name, (premium, slip_multiple) in SCENARIOS.items():
            scenario_run(candidate, manifest, sources, original['baseline'], original['folds'], name,
                         cost_factory(panel, premium, slip_multiple), args.output, args.stop_starting_at)


if __name__ == '__main__':
    main()
