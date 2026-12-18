"""Serial sizing screen and cost-aware Hikkake walk-forward with per-run checkpoints."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime, timedelta
import logging
from pathlib import Path
import shlex
import sys

import config
from audit_hikkake_research import HOLDOFF, OUT, audit, schedule
from audit_strategy_research import MINUTES, file_hash, save_json
from backtest_engine import BacktestEngine
from data.historical_loader import bar_close_time
from execution.simulated_execution import SimulatedExecution
from research_candidates import FAMILIES, UNIVERSE
from research_strategy_session import (CostedExecution, FUNDING, INITIAL_BALANCE, LoadedBars, MarkedEquity,
                                       MIN_TRAIN_TRADES, RISK, SLIPPAGE, VERSION_FILES,
                                       artifact_link, deadline_check, metrics_for, read_json, utc_now)
from risk.risk_manager import RiskManager
from risk.validation import floor_volume, valid_levels

KEYS = tuple(key for key in FAMILIES if key.startswith('research_hikkake_'))
SAMPLE = (datetime(2015, 1, 1), datetime(2016, 1, 1))
MIN_EXECUTABLE = 10
STRESS_SPREAD = {'EURUSD': .3, 'GBPUSD': .8, 'AUDUSD': .7, 'NZDUSD': 1.0, 'USDJPY': .5,
                 'USDCAD': .8, 'USDCHF': .7, 'XAUUSD': 3.595, 'USA100': 3.5}
STRESS_OVERNIGHT_SPREAD = {**dict.fromkeys(config.SYMBOLS, 2.0), 'XAUUSD': 5.0, 'USA100': 4.0}
STRESS_FUNDING = {**dict.fromkeys(config.SYMBOLS, .12), 'XAUUSD': .15, 'USA100': .15}
LEDGER = Path('strategy_log/research_ledger.md')
RESEARCH_VERSIONS = (*VERSION_FILES, 'audit_hikkake_research.py', 'research_hikkake_session.py',
                     'strategies/research_hikkake.py')


def volume_spec(symbol):
    minimum = .1 if symbol == 'USA100' else .01
    units = {'USA100': 1, 'XAUUSD': 100}.get(symbol, 100_000)
    return {'contract_units_per_lot': units, 'minimum': minimum, 'step': minimum, 'maximum': 100.0}


def cost_assumptions(family, symbol, stress=False, observed_spread=None):
    spread = config.BACKTEST_SPREAD_PIPS[symbol]
    if stress:
        floor = STRESS_OVERNIGHT_SPREAD[symbol] if family.tf_entry == 'D1' else STRESS_SPREAD[symbol]
        spread = max(spread, floor, observed_spread or 0)
    return {'spread_pips': spread, 'slippage_pips': SLIPPAGE[symbol] * (2 if stress else 1),
            'round_trip_commission_usd_per_lot': config.BACKTEST_COMMISSION_PER_LOT.get(symbol, config.COMMISSION_PER_LOT),
            'annual_funding_rate': (STRESS_FUNDING if stress else FUNDING)[symbol]}


class ResearchExecution(CostedExecution):
    def __init__(self, balance, symbol, rr, start, end, model):
        limits = {key: value for key, value in volume_spec(symbol).items() if key != 'contract_units_per_lot'}
        super().__init__(balance, symbol, rr, start, end, volume_limits={symbol: limits})
        self._spread_pips = model['spread_pips']
        self.slip_price = model['slippage_pips'] * config.PIP_SIZE[symbol]
        self.annual_funding_rate = model['annual_funding_rate']
        self.fill_rejections = Counter()

    def submission_price(self, signal):
        return SimulatedExecution._entry_price(self, signal.entry_price, signal.symbol, signal.direction)

    def _funding_charge(self, first, stop, notional, position):
        return notional * self.annual_funding_rate * sum(self.rollover_weights[first:stop]) / 360

    def take_rejected_orders(self):
        orders = super().take_rejected_orders()
        for order in orders:
            if not order['lot_size']:
                reason = 'minimum_lot'
            else:
                reason = order.get('rejection_reason', 'wrong_side_or_unusable_bracket')
            self.fill_rejections[reason] += 1
        return orders


class SignalAudit:
    def __init__(self, data, execution, end, trace):
        self.data = data
        self.execution = execution
        self.end = end
        self.trace = trace
        self.raw_count = 0
        self.risk_counts = Counter()
        self.independent = Counter()
        self.signals = []
        self.submission_usd = []
        self.fill_usd = []
        self.executable_quote_hours = Counter()
        self.sizing_risk = RiskManager(lambda: INITIAL_BALANCE, rr_ratio=execution._rr_ratio,
                                      entry_price_fn=execution.submission_price, loss_per_lot_fn=execution.loss_per_lot,
                                      volume_limits_fn=execution.volume_limits)

    def generate(self, strategy, bar):
        signal = strategy(bar)
        if signal is not None:
            self.raw_count += 1
            if self.trace:
                self.check_independent(signal, bar_close_time(bar))
        return signal

    def min_stop_risk(self, signal, entry):
        minimum = self.execution.volume_limits(signal.symbol)['minimum']
        return minimum * self.execution.loss_per_lot(signal.symbol, signal.direction, entry, signal.stop_loss)

    def check_submission(self, process, signal):
        priced = self.execution.submission_price(signal)
        budget = self.execution.get_account_balance() * RISK
        over_budget = self.min_stop_risk(signal, priced) > budget + 1e-8
        self.risk_counts['checked'] += 1
        self.risk_counts['signals_with_min_lot_risk_over_budget'] += over_budget
        result = process(signal)
        if result is None:
            self.risk_counts['rejected_min_lot' if over_budget else 'rejected_other'] += 1
        else:
            self.risk_counts['size_accepted'] += 1
        return result

    def check_independent(self, signal, when):
        execution = self.execution
        limits = execution.volume_limits(signal.symbol)
        budget = INITIAL_BALANCE * RISK
        submitted_quote = execution.submission_price(signal)
        stop = signal.stop_loss
        submit_usd = self.min_stop_risk(signal, submitted_quote)
        self.submission_usd.append(submit_usd)
        self.independent['submission_min_lot_risk_gt_budget'] += submit_usd > budget + 1e-8
        enriched = self.sizing_risk.process(signal)
        next_index = bisect_left(self.data.fill_open_times, when)
        following = self.data.fill_bars[next_index] if next_index < len(self.data.fill_bars) else None
        if following is None or bar_close_time(following) > self.end:
            following = None
        fill_quote = execution._entry_price(following.open, signal.symbol, signal.direction) if following else None
        fill_usd = self.min_stop_risk(signal, fill_quote) if following else None
        filled_lots = None
        if enriched is None:
            status = 'submission_min_lot_rejected' if submit_usd > budget + 1e-8 else 'submission_other_rejected'
        elif following is None:
            status = 'no_fill_bar_before_cutoff'
        else:
            self.fill_usd.append(fill_usd)
            self.independent['fill_min_lot_risk_gt_budget'] += fill_usd > budget + 1e-8
            if not valid_levels(signal.direction, fill_quote, stop):
                status = 'fill_wrong_side_or_unusable_bracket'
            else:
                volume = budget / execution.loss_per_lot(signal.symbol, signal.direction, fill_quote, stop)
                filled_lots = floor_volume(min(enriched.lot_size, volume), **limits)
                status = 'executable' if filled_lots else 'fill_min_lot_rejected'
            if status == 'executable':
                self.executable_quote_hours[f'{following.timestamp.hour:02}:00 UTC'] += 1
        self.independent[status] += 1
        self.independent['submittable'] += enriched is not None
        self.signals.append({'decision_utc': when, 'direction': signal.direction, 'signal_bid': signal.entry_price,
                             'stop': stop, 'submission_executable_quote': submitted_quote,
                             'min_lot_stop_usd_at_submission': submit_usd, 'budget_usd': budget,
                             'submission_lots': enriched.lot_size if enriched else None,
                             'fill_bar_open_utc': following.timestamp if following else None,
                             'fill_delay_minutes': (following.timestamp - when).total_seconds() / 60 if following else None,
                             'fill_bid': following.open if following else None, 'fill_with_spread_and_slippage': fill_quote,
                             'min_lot_stop_usd_at_fill': fill_usd, 'fill_lots': filled_lots, 'status': status})


class SessionBars(LoadedBars):
    def __init__(self, coverage):
        super().__init__(coverage, coverage['entry'], coverage['fill'])
        self.fill_bars = [bar for bar in self.bars if bar.timeframe == self.fill]
        self.fill_open_times = [bar.timestamp for bar in self.fill_bars]
        self.fill_gaps = [datetime.fromisoformat(when) for when in coverage['prepared'][self.fill]['missing_open_utc']]


def metric_set(trades):
    metrics = metrics_for(trades)
    if not trades:
        metrics.update(win_rate=None, expectancy=None, pf=None, best_win_streak=None, worst_loss_streak=None)
    elif not any(trade['net_r'] for trade in trades):
        metrics['pf'] = None
    return metrics


def gap_exposure(data, trades, positions, end):
    exposures = []
    for position in (*trades, *positions):
        opened = position['open_time']
        closed = position.get('close_time', end)
        first = bisect_left(data.fill_gaps, opened)
        last = bisect_left(data.fill_gaps, closed)
        if first < last:
            exposures.append({'open_utc': opened, 'close_or_cutoff_utc': closed,
                              'gap_utc': data.fill_gaps[first:last]})
    return exposures


def replay(data, family, symbol, value, start, end, balance, stress=False, trace=False, observed_spread=None):
    if end >= HOLDOFF.to_pydatetime():
        raise ValueError('Protected holdout closed')
    strategy, rr = family.strategy(value)
    costs = cost_assumptions(family, symbol, stress, observed_spread)
    execution = ResearchExecution(balance, symbol, rr, start, end, costs)
    engine = BacktestEngine(initial_balance=balance, rr_ratio=rr, risk_pct_overrides={strategy.NAME: RISK})
    engine.execution = engine.event_engine.execution = execution
    engine.risk._get_balance = execution.get_account_balance
    engine.risk._entry_price = execution.submission_price
    engine.risk._loss_per_lot = execution.loss_per_lot
    engine.risk._volume_limits = execution.volume_limits
    engine.add_strategy(strategy, [symbol])
    execution.configure_timeframes(data.execution_stream)
    sizing = SignalAudit(data, execution, end, trace)
    warm_bars, indexes = data.window(start, end)
    requirement = strategy.warmup_requirements()[data.entry]
    warm_bars = warm_bars[-requirement:]
    if len(warm_bars) != requirement:
        raise ValueError(f'{symbol} {data.entry} lacks {requirement} completed warmup bars at {start}')
    for bar in warm_bars:
        engine.event_engine.warmup_bar(bar)
    generate = strategy.generate_signal
    process = engine.risk.process
    strategy.generate_signal = lambda event: sizing.generate(generate, event)
    engine.risk.process = lambda signal: sizing.check_submission(process, signal)
    curve = MarkedEquity(balance)
    curve.mark(start, balance)
    for index in indexes:
        bar = data.bars[index]
        active = bool(execution._positions or execution._pending)
        if bar.timeframe != data.entry and not active:
            continue
        engine.process_bar(bar)
        if bar.timeframe == data.fill and (active or execution._positions):
            curve.mark(data.closes[index], execution.get_equity())
    trades = execution.get_closed_trades()
    positions = list(execution._positions.values())
    ending_equity = execution.mark_boundary(end)
    curve.mark(end, ending_equity)
    count = execution._next_ticket - 1
    filled = count - sum(execution.fill_rejections.values()) - len(execution._pending)
    result = {'params': family.params(value), 'start_utc': start, 'end_utc': end,
              'warmup_bars': [bar.timestamp for bar in warm_bars], 'costs': costs,
              'start_equity_usd': balance, 'ending_equity_usd': ending_equity,
              'ending_balance_usd': execution.get_account_balance(), 'metrics': metric_set(trades),
              'max_equity_dd_pct': curve.drawdown, 'positions_at_end': positions,
              'orders_at_end': list(execution._pending.values()),
              'orders': {'raw_signals': sizing.raw_count, 'submission_risk': dict(sizing.risk_counts),
                         'could_submit_after_sizing': sizing.risk_counts['size_accepted'], 'submitted': count,
                         'blocked_by_existing_exposure': sizing.risk_counts['size_accepted'] - count,
                         'executed': filled, 'fill_rejections': dict(execution.fill_rejections)},
              'gap_exposure': gap_exposure(data, trades, positions, end), 'trades': trades, 'equity': curve.points}
    if trace:
        result.update(independent={'counts': dict(sizing.independent), 'submission_min_stop_usd': sizing.submission_usd,
                                   'fill_min_stop_usd_where_submittable': sizing.fill_usd, 'signals': sizing.signals,
                                   'executable_quote_hours': dict(sizing.executable_quote_hours)})
    return result


def render_metric(result):
    metrics = result['metrics']
    if metrics['trades'] == 0:
        return '0 closes, PF undefined'
    pf = metrics['pf'] if isinstance(metrics['pf'], str) else f'{metrics["pf"]:.3f}' if metrics['pf'] is not None else 'undefined'
    return (f'{metrics["trades"]} closes, {metrics["win_rate"]:.1f}% wins, {metrics["total_r"]:+.2f} net R, '
            f'PF {pf}, {metrics["expectancy"]:+.3f} R/trade, {result["max_equity_dd_pct"]:.2f}% drawdown, '
            f'win/loss streaks {metrics["best_win_streak"]}/{metrics["worst_loss_streak"]}')


def checkpoint(path, deadline, *args, **kwargs):
    if path.exists():
        return read_json(path)
    deadline_check(deadline)
    if deadline is not None and deadline - utc_now() < timedelta(seconds=15):
        raise TimeoutError('Preserving the closeout boundary')
    result = replay(*args, **kwargs)
    save_json(path, result)
    print(f'{utc_now():%H:%M:%S} UTC {path} {render_metric(result)}', flush=True)
    return read_json(path)


def retention_rating(retention, expectancy):
    if retention is None or expectancy is None:
        return None
    if expectancy <= 0 or retention <= 0:
        return 'FAIL'
    if retention >= 70:
        return 'STRONG'
    return 'MODERATE' if retention >= 40 else 'WEAK'


def combine(outputs):
    trades = [trade for outcome in outputs for trade in outcome['trades']]
    curve = MarkedEquity(INITIAL_BALANCE)
    curve.mark(outputs[0]['start_utc'] if outputs else 'no folds', INITIAL_BALANCE)
    for out in outputs:
        for when, mark in out['equity']:
            curve.mark(when, mark)
    m = metric_set(trades)
    return {'metrics': m, 'max_equity_dd_pct': curve.drawdown if outputs else None,
            'starting_equity_usd': INITIAL_BALANCE, 'ending_equity_usd': curve.points[-1][1] if outputs else None,
            'orders': {'raw_signals': sum(o['orders']['raw_signals'] for o in outputs),
                       'submitted': sum(o['orders']['submitted'] for o in outputs),
                       'fill_sizing_rejections': sum(o['orders']['fill_rejections'].get('minimum_lot', 0) for o in outputs),
                       'submission_sizing_rejections': sum(o['orders']['submission_risk'].get('rejected_min_lot', 0) for o in outputs)},
            'gap_exposed_trades_or_positions': sum(len(o['gap_exposure']) for o in outputs),
            'closed_trade_fraction_in_best_r_fold': (max(outputs, key=lambda o: o['metrics']['total_r'])['metrics']['trades']
                                                    / len(trades)) if trades else None,
            'leave_one_fold_out': [metric_set([trade for i, out in enumerate(outputs) if i != index
                                                for trade in out['trades']]) for index in range(len(outputs))],
            'positive_r_fold_count': sum(out['metrics']['total_r'] > 0 for out in outputs),
            'equity': curve.points if outputs else []}


def numeric_gates(combined):
    m = combined['metrics']
    dd = combined['max_equity_dd_pct']
    return {'closes_gt_100': m['trades'] > 100, 'dd_lt_20pct': dd < 20 if dd is not None else None,
            'net_pf_gt_1_10': (float(m['pf']) > 1.10) if m['pf'] is not None else None}


def coverage_for(family, symbol, cache, output):
    path = output / 'coverage' / f'{family.candidate_id(symbol)}.json'
    if path.exists():
        return read_json(path)
    try:
        return audit(family, symbol, cache, output)
    except ValueError as error:
        result = {'candidate_id': family.candidate_id(symbol), 'symbol': symbol, 'entry': family.tf_entry,
                  'fill': family.tf_fill, 'prepared': {}, 'eligible_for_diagnostic_wf': False,
                  'reasons': [str(error)]}
        save_json(path, result)
        return result


def ledger(candidate, tag, message, output, boundary='<!-- Nov 23 session checkpoints end -->'):
    marker = f'<!-- {candidate} {tag}-{output.name} -->'
    content = LEDGER.read_text(encoding='utf-8')
    if marker in content:
        return
    update = f'{marker}\n- {utc_now():%H:%M} UTC, `{candidate}`. {message}\n\n'
    if boundary not in content:
        raise ValueError('The session checkpoint heading is missing from the research ledger')
    temporary = LEDGER.with_suffix('.md.part')
    temporary.write_text(content.replace(boundary, update + boundary, 1), encoding='utf-8')
    temporary.replace(LEDGER)


def run_candidate(key, symbol, cache, args, versions, prepare_coverage=coverage_for, write_ledger=ledger,
                  always_stress=False):
    family = FAMILIES[key]
    name = family.candidate_id(symbol)
    output = args.output
    out = output / 'runs' / name
    summary_path = out / 'summary.json'
    coverage_path = output / 'coverage' / f'{name}.json'
    coverage = prepare_coverage(family, symbol, cache, output)
    if not coverage['prepared']:
        write_ledger(name, 'coverage', f'Skipped. {". ".join(coverage["reasons"])}. {artifact_link(coverage_path, "Data audit")}.', output)
        save_json(summary_path, {'id': name, 'status': 'SKIPPED_DATA', 'reasons': coverage['reasons']})
        return
    for info in coverage['prepared'].values():
        path = Path(info['path'])
        if path not in cache:
            cache[path] = file_hash(path)
        if cache[path] != info['sha256']:
            raise ValueError(f'Modified prepared study input {path}')
    folds = [tuple(t.to_pydatetime() for t in fold) for fold in schedule(symbol)]
    manifest = {'id': name, 'family': key, 'symbol': symbol, 'entry': family.tf_entry, 'fill': family.tf_fill,
                'coverage': str(coverage_path), 'coverage_sha256': file_hash(coverage_path), 'versions': versions,
                'workers': 1, 'risk_pct': RISK, 'start_balance_usd': INITIAL_BALANCE, 'volume': volume_spec(symbol),
                'baseline': family.params(family.baseline), 'grid': [family.params(value) for value in family.grid],
                'minimum_training_closes': MIN_TRAIN_TRADES, 'scheduled_folds': [[str(t) for t in fold] for fold in folds],
                'sizing_sample': [str(t) for t in SAMPLE], 'sizing_min_opportunities': MIN_EXECUTABLE,
                'selection': 'max net R expectancy, then net R, then earlier grid index',
                'primary_costs': cost_assumptions(family, symbol), 'stress_costs': cost_assumptions(family, symbol, True),
                'cost_gate': 'Session-matched broker evidence and wider stress reviewed before survivor status',
                'protected_start_utc': str(HOLDOFF), 'historical_dates_previously_used_for_other_strategies': True,
                f'{"hikkake" if key in KEYS else "strategy"}_rule_changed_after_seeing_own_oos': False}
    manifest_path = out / 'manifest.json'
    if manifest_path.exists():
        initial = read_json(manifest_path)
        if ({key: value for key, value in initial.items() if key != 'versions'} !=
                {key: value for key, value in manifest.items() if key != 'versions'}):
            raise ValueError(f'{name} sizing inputs changed. Preserve artifacts and use a new output directory.')
        changes = {key for key, value in initial['versions'].items() if versions.get(key) != value}
        if changes - {'research_hikkake_session.py'}:
            raise ValueError(f'{name} sizing code changed in {changes}. Use a fresh output directory.')
    else:
        save_json(manifest_path, manifest)
    data = SessionBars(coverage)
    sample_path = out / 'sizing_sample.json'
    sample = checkpoint(sample_path, args.stop_starting_at, data, family, symbol, family.baseline,
                        *SAMPLE, INITIAL_BALANCE, trace=True)
    independent = sample['independent']['counts']
    executable = independent.get('executable', 0)
    write_ledger(name, 'sizing', (f'2015 sizing sample. {sample["orders"]["raw_signals"]} raw, '
                           f'{independent.get("submission_min_lot_rejected", 0)} minimum-lot submission rejections, '
                           f'{independent.get("submittable", 0)} submittable, '
                           f'{independent.get("fill_min_lot_rejected", 0)} minimum-lot fill rejections, '
                           f'{executable} executable independent opportunities. '
                           f'{artifact_link(sample_path, "Sizing and sample trades")}, '
                           f'{artifact_link(coverage_path, "coverage")}, {artifact_link(manifest_path, "rules and costs")}. '
                           f'Command `{args.command}`.'), output)
    if not coverage['eligible_for_diagnostic_wf'] or executable < MIN_EXECUTABLE:
        status = ('SET_ASIDE_SIZING' if not executable else 'PROVISIONAL_SIZING' if executable < MIN_EXECUTABLE
                  else 'SKIPPED_DATA')
        reasons = [*coverage['reasons']]
        if executable < MIN_EXECUTABLE:
            reasons.append(f'{executable} executable opportunity count below frozen minimum of {MIN_EXECUTABLE}')
        save_json(summary_path, {'id': name, 'status': status, 'reasons': reasons})
        write_ledger(name, 'disposition', f'{status}. {". ".join(reasons)}. {artifact_link(summary_path, "Decision")}.', output)
        return
    if args.screen_only:
        return
    cost_path = output / 'cost_screen.json'
    if not cost_path.is_file():
        raise ValueError('Record the pre-grid cost evidence in cost_screen.json before running folds')
    cost_receipt = read_json(cost_path)['candidates'][name]
    observed_p90 = cost_receipt['spread_pips'].get('p90')
    wf_manifest_path = out / 'walk_forward_manifest.json'
    wf_manifest = {**manifest, 'cost_evidence_path': str(cost_path), 'cost_evidence_sha256': file_hash(cost_path),
                   'cost_evidence_matched': cost_receipt['matched'], 'observed_entry_spread_p90': observed_p90,
                   'stress_costs': cost_assumptions(family, symbol, True, observed_p90), 'command': args.command,
                   'sizing_manifest_sha256': file_hash(manifest_path)}
    if wf_manifest_path.exists():
        prior_wf = read_json(wf_manifest_path)
        if {k: v for k, v in wf_manifest.items() if k != 'command'} != {k: v for k, v in prior_wf.items() if k != 'command'}:
            raise ValueError(f'{name} walk-forward inputs changed. Use a fresh output directory.')
    else:
        save_json(wf_manifest_path, wf_manifest)

    train_start, first_test, _ = folds[0]
    baseline_path = out / 'training_baseline.json'
    baseline = checkpoint(baseline_path, args.stop_starting_at, data, family, symbol, family.baseline,
                          train_start, first_test, INITIAL_BALANCE)
    write_ledger(name, 'baseline', f'First training baseline. {render_metric(baseline)}. '
           f'{artifact_link(baseline_path, "Training baseline")}, {artifact_link(wf_manifest_path, "Walk-forward manifest")}. '
           f'Command `{args.command}`.', output)

    outputs, stress_outputs, retained, summaries = [], [], [], []
    balance = stress_balance = INITIAL_BALANCE
    for number, (train, test, cutoff) in enumerate(folds, 1):
        folder = out / f'fold_{number:02d}'
        selection_path = folder / 'selection.json'
        if selection_path.exists():
            selection = read_json(selection_path)
        else:
            ranked = []
            for ordinal, value in enumerate(family.grid):
                path = folder / f'train_{ordinal}.json'
                if number == 1 and value == family.baseline:
                    run = baseline
                    if not path.exists():
                        save_json(path, {'reused_path': str(baseline_path), 'metrics': run['metrics']})
                else:
                    run = checkpoint(path, args.stop_starting_at, data, family, symbol, value, train, test, INITIAL_BALANCE)
                ranked.append({'grid_order': ordinal, 'value': value, 'path': str(path), 'metrics': run['metrics']})
            subset = [line for line in ranked if line['metrics']['trades'] >= MIN_TRAIN_TRADES]
            choice = max(subset, key=lambda x: (x['metrics']['expectancy'], x['metrics']['total_r'], -x['grid_order']), default=None)
            selection = {'train_start_utc': str(train), 'test_start_utc': str(test), 'test_end_utc': str(cutoff),
                         'chosen': choice, 'training': ranked}
            save_json(selection_path, selection)
        choice = selection['chosen']
        if choice is None:
            summaries.append({'fold': number, **selection, 'status': 'PROVISIONAL_TRAINING_COUNT'})
            write_ledger(name, f'fold-{number}', f'Fold {number} skipped. No setting reached {MIN_TRAIN_TRADES} training closes. '
                   f'{artifact_link(selection_path, "Training grid")}.', output)
        else:
            path = folder / 'test.json'
            oos = checkpoint(path, args.stop_starting_at, data, family, symbol, choice['value'], test, cutoff, balance)
            outputs.append(oos)
            balance = oos['ending_equity_usd']
            texp, oexp = choice['metrics']['expectancy'], oos['metrics']['expectancy']
            ret = 100 * oexp / texp if texp > 0 and oexp is not None else None
            if ret is not None:
                retained.append(ret)
            row = {'fold': number, **selection, 'status': 'REPLAYED', 'path': str(path), 'retention_pct': ret,
                   'retention_rating': retention_rating(ret, oexp),
                   'oos': {k: v for k, v in oos.items() if k not in ('trades', 'equity')}}
            summaries.append(row)
            save_json(folder / 'fold.json', row)
            write_ledger(name, f'fold-{number}', f'Fold {number}, {test:%Y-%m-%d} through {cutoff:%Y-%m-%d} UTC exclusive. '
                   f'{family.grid_key}={choice["value"]}. {render_metric(oos)}. Retention {ret if ret is not None else "undefined"}. '
                   f'{len(oos["positions_at_end"])} open and {len(oos["orders_at_end"])} unfilled at cutoff. '
                   f'{artifact_link(folder / "fold.json", "Fold metrics and sizing")}, {artifact_link(path, "Trades and equity")}.', output)
        save_json(summary_path, {'id': name, 'status': 'UNFINISHED', 'folds': summaries,
                                 'primary': combine(outputs), 'next_fold': number + 1})

    primary = combine(outputs)
    gates = numeric_gates(primary)
    retention = sum(retained) / len(retained) if retained else None
    status = 'PROVISIONAL_TRAINING_COUNT' if len(outputs) != 5 else 'REJECTED'
    if len(outputs) == 5 and all(gates.values()):
        status = 'PROVISIONAL_DATA_COSTS'
    summary = {'id': name, 'status': status, 'folds': summaries, 'primary': primary,
               'numeric_gates': gates, 'oos_calendar_years': len(outputs)*2, 'retention_pct': retention,
               'retention_rating': retention_rating(retention, primary['metrics']['expectancy']),
               'coverage_reasons': coverage['reasons'],
               'unclassified_open_slots_by_timeframe': {tf: len(info['missing_open_utc'])
                                                        for tf, info in coverage['prepared'].items()}}
    save_json(summary_path, summary)
    if len(outputs) == 5 and (always_stress or (gates['closes_gt_100'] and float(primary['metrics']['pf'] or 0) >= 1.0)):
        for row in summaries:
            number, selection = row['fold'], row['chosen']
            path = out / f'fold_{number:02d}' / 'cost_stress.json'
            test, cutoff = (datetime.fromisoformat(row[key]) for key in ('test_start_utc', 'test_end_utc'))
            stress = checkpoint(path, args.stop_starting_at, data, family, symbol, selection['value'],
                                test, cutoff, stress_balance, stress=True, observed_spread=observed_p90)
            stress_outputs.append(stress)
            stress_balance = stress['ending_equity_usd']
            row['cost_stress_path'] = str(path)
            write_ledger(name, f'cost-stress-{number}', f'Frozen-parameter cost sensitivity, fold {number}. '
                   f'{render_metric(stress)}. {artifact_link(path, "Stress trades and marks")}.', output)
        summary['cost_stress'] = combine(stress_outputs)
        summary['cost_stress_gates'] = numeric_gates(summary['cost_stress'])
        save_json(summary_path, summary)
    write_ledger(name, 'decision', f'{status}, {len(outputs)*2} OOS calendar years. '
           f'{render_metric(primary) if outputs else "No OOS folds opened"}. '
           f'Retention {summary["retention_rating"] or "undefined"}. {artifact_link(summary_path, "Combined results")}.', output)


def main(family_keys=KEYS, default_output=OUT, version_paths=RESEARCH_VERSIONS, prepare_coverage=coverage_for,
         write_ledger=ledger, always_stress=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--families', nargs='+', choices=family_keys, default=family_keys)
    parser.add_argument('--symbols', nargs='+', choices=UNIVERSE, default=UNIVERSE)
    parser.add_argument('--output', type=Path, default=default_output)
    parser.add_argument('--screen-only', action='store_true')
    parser.add_argument('--stop-starting-at', type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.stop_starting_at is not None and args.stop_starting_at.tzinfo is None:
        parser.error('An explicit UTC offset is required')
    if config.LOT_SIZE_MODE != 'DYNAMIC' or config.RISK_PCT != RISK:
        parser.error('The frozen screen requires dynamic 0.5% risk')
    args.command = shlex.join([sys.executable, *sys.argv])
    logging.getLogger().setLevel(logging.CRITICAL)
    cache = {}
    versions = {path: file_hash(Path(path)) for path in version_paths}
    for key in args.families:
        family = FAMILIES[key]
        for symbol in args.symbols:
            if symbol not in family.symbols:
                continue
            candidate = family.candidate_id(symbol)
            try:
                deadline_check(args.stop_starting_at)
                run_candidate(key, symbol, cache, args, versions, prepare_coverage, write_ledger, always_stress)
            except TimeoutError as exc:
                write_ledger(candidate, 'deadline', f'{exc}. Resume from the last saved checkpoint. Command `{args.command}`.', args.output)
                return


if __name__ == '__main__':
    main()
