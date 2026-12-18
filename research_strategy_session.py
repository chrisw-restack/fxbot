"""Run the frozen November CFD study through the repository's backtest engine."""

import argparse
import json
import logging
import math
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import config
from audit_strategy_research import END, MINUTES, OUTPUT, TRAIN_START, file_hash, save_json
from backtest_engine import BacktestEngine
from data.historical_loader import bar_close_time, load_and_merge
from execution.simulated_execution import SimulatedExecution
from research_candidates import FAMILIES, UNIVERSE
from walk_forward import compute_metrics

ROOT = Path(__file__).resolve().parent
LEDGER = ROOT / 'strategy_log/research_ledger.md'
NY = ZoneInfo('America/New_York')
INITIAL_BALANCE = 10_000.0
RISK = 0.005
MIN_TRAIN_TRADES = 50
SLIPPAGE = {'EURUSD': 0.25, 'USDCHF': 0.25, 'GBPUSD': 0.35, 'AUDUSD': 0.35,
            'USDJPY': 0.35, 'USDCAD': 0.35, 'NZDUSD': 0.50, 'XAUUSD': 1.5,
            'USA100': 1.0}
FUNDING = {**dict.fromkeys(config.SYMBOLS, 0.08), 'XAUUSD': 0.09, 'USA100': 0.10}
VERSION_FILES = ('config.py', 'backtest_engine.py', 'engine.py', 'data/historical_loader.py',
                 'execution/simulated_execution.py', 'risk/risk_manager.py', 'risk/validation.py',
                 'portfolio/portfolio_manager.py', 'strategies/research_brackets.py',
                 'research_candidates.py', 'audit_strategy_research.py', 'walk_forward.py', 'strategies/us_cash_calendar.py',
                 'strategies/research_price_levels.py', 'strategies/research_session_signals.py',
                 'strategies/research_squeeze.py', 'strategies/research_cfd_ebp.py', 'strategies/ebp_limit.py',
                 'research_strategy_session.py')


def utc_now():
    return datetime.now(timezone.utc)


def rollovers(start, end, symbol):
    dates = []
    weights = []
    triple_day = 4 if symbol == 'USA100' else 2
    day = (start - timedelta(days=1)).date()
    while day <= end.date():
        if day.weekday() < 5:
            local = datetime(day.year, day.month, day.day, 17, tzinfo=NY)
            dates.append(local.astimezone(timezone.utc).replace(tzinfo=None))
            weights.append(3 if day.weekday() == triple_day else 1)
        day += timedelta(days=1)
    return dates, weights


class CostedExecution(SimulatedExecution):
    """Apply research costs while retaining the engine's order and fill decisions."""

    def __init__(self, balance, symbol, rr, start, end, volume_limits=None):
        super().__init__(balance, spread_pips=config.BACKTEST_SPREAD_PIPS, rr_ratio=rr,
                         volume_limits=volume_limits)
        self.symbol = symbol
        self.slip_price = SLIPPAGE[symbol] * config.PIP_SIZE[symbol]
        self.rollover_times, self.rollover_weights = rollovers(start, end, symbol)
        self.limit_rejections = {'not_a_limit': 0, 'gap_through_stop': 0}

    def _entry_price(self, bid, symbol, direction):
        price = super()._entry_price(bid, symbol, direction)
        return price + self.slip_price if direction == 'BUY' else price - self.slip_price

    def _pending_type(self, symbol, direction, entry):
        bid = self._quotes.get(symbol)
        if bid is None:
            return None
        current = super()._entry_price(bid, symbol, direction)
        stop = entry > current if direction == 'BUY' else entry < current
        return 'STOP' if stop else 'LIMIT'

    def place_order(self, symbol, direction, order_type, entry_price, *args, **kwargs):
        if order_type == 'PENDING' and self._pending_type(symbol, direction, entry_price) != 'LIMIT':
            self.limit_rejections['not_a_limit'] += 1
            return 0
        return super().place_order(symbol, direction, order_type, entry_price, *args, **kwargs)

    def _reject_limits_through_stop(self, bar):
        for ticket, order in list(self._pending.items()):
            available = order['submitted_time']
            if order['order_type'] != 'PENDING' or (available is not None and bar.timestamp < available):
                continue
            opening = self._exit_price(bar.open, bar.symbol, order['direction'])
            through_stop = opening <= order['sl'] if order['direction'] == 'BUY' else opening >= order['sl']
            if through_stop:
                self.limit_rejections['gap_through_stop'] += 1
                order['rejection_reason'] = 'opening_quote_through_limit_stop'
                self._rejected_orders.append(self._pending.pop(ticket))

    def _funding_charge(self, first, stop, notional, position):
        return notional * FUNDING[self.symbol] * sum(self.rollover_weights[first:stop]) / 360

    def _fund_through(self, when):
        if not self._positions:
            return
        stop = bisect_right(self.rollover_times, when)
        for position in self._positions.values():
            first = position.get('funding_index')
            if first is None:
                first = bisect_right(self.rollover_times, position['open_time'])
            if stop <= first:
                continue
            unit_days = sum(self.rollover_weights[first:stop])
            quote = self._quotes[self.symbol]
            notional = position['lot_size'] * self.pip_value(self.symbol, quote) * quote / config.PIP_SIZE[self.symbol]
            charge = self._funding_charge(first, stop, notional, position)
            position['funding_index'] = stop
            position['funding_days'] = position.get('funding_days', 0) + unit_days
            position['funding_usd'] = position.get('funding_usd', 0.0) + charge

    def check_fills(self, bar):
        if bar.timeframe != self._execution_timeframes[bar.symbol]:
            return []
        # Pre-bar covers rollovers during a session pause. Post-bar covers a
        # position still open at the close of a bar that reaches rollover.
        self._fund_through(bar.timestamp)
        if self._pending:
            self._reject_limits_through_stop(bar)
        closed = super().check_fills(bar)
        self._fund_through(bar_close_time(bar))
        return closed

    def _check_sl_tp(self, position, bar, intrabar=False):
        trade = super()._check_sl_tp(position, bar, intrabar)
        if trade is None:
            return None
        side = 1 if trade['direction'] == 'BUY' else -1
        raw_exit = trade['exit_price']
        stop_slip = self.slip_price if trade['exit_reason'] == 'LOSS' else 0.0
        exit_price = raw_exit - side * stop_slip
        lots = trade['lot_size']
        risk = trade['initial_risk']
        pip_size = config.PIP_SIZE[self.symbol]
        gross = side * (exit_price - trade['entry_price']) / pip_size * self.pip_value(self.symbol, exit_price) * lots
        commission = self._commission(self.symbol) * lots
        financing = position.get('funding_usd', 0.0)
        pnl = gross - commission - financing
        trade.update(exit_price=exit_price, exit_price_before_slippage=raw_exit,
                     entry_order_type=position.get('pending_type') or position['order_type'],
                     entry_slippage_price=self.slip_price if position['order_type'] == 'MARKET' else 0.0,
                     stop_slippage_price=stop_slip,
                     commission=commission, funding_usd=financing, funding_days=position.get('funding_days', 0),
                     gross_r=gross / risk, net_r=pnl / risk, r_multiple=pnl / risk, pnl=pnl,
                     result='WIN' if pnl > 0 else 'LOSS' if pnl < 0 else 'BE')
        return trade

    def get_equity(self):
        return super().get_equity() - sum(pos.get('funding_usd', 0.0) for pos in self._positions.values())

    def mark_boundary(self, cutoff):
        # An open position can cross rollover during the pause between the
        # final quote and a fold cutoff. Accrue against the last observed mark.
        self._fund_through(cutoff)
        return self.get_equity()


@dataclass
class MarkedEquity:
    peak: float
    drawdown: float = 0.0
    points: list = field(default_factory=list)

    def mark(self, when, equity):
        if not self.points or equity != self.points[-1][1]:
            self.points.append((str(when), equity))
        self.peak = max(self.peak, equity)
        self.drawdown = max(self.drawdown, (self.peak - equity) / self.peak * 100)


class LoadedBars:
    def __init__(self, coverage, entry, fill):
        self.entry = entry
        self.fill = fill
        self.bars = load_and_merge([description['path'] for description in coverage['prepared'].values()])
        # Native datetime objects are materially faster in the inner replay.
        for bar in self.bars:
            bar.timestamp = bar.timestamp.to_pydatetime()
        self.closes = [bar_close_time(bar) for bar in self.bars]
        exemplar = next(bar for bar in self.bars if bar.timeframe == fill)
        self.execution_stream = [exemplar]
        self.signal_timeframes = {entry} | (set(coverage['prepared']) - {fill})
        self.signal_bars = {timeframe: [] for timeframe in self.signal_timeframes}
        self.signal_closes = {timeframe: [] for timeframe in self.signal_timeframes}
        for bar, close in zip(self.bars, self.closes):
            if bar.timeframe in self.signal_timeframes:
                self.signal_bars[bar.timeframe].append(bar)
                self.signal_closes[bar.timeframe].append(close)

    def window(self, start, end):
        begin = bisect_right(self.closes, start)
        finish = bisect_right(self.closes, end)
        warmup = []
        for timeframe in self.signal_timeframes:
            warm_end = bisect_right(self.signal_closes[timeframe], start)
            warmup.extend(self.signal_bars[timeframe][max(0, warm_end - 400):warm_end])
        if len(self.signal_timeframes) > 1:
            warmup.sort(key=lambda bar: (bar_close_time(bar), MINUTES[bar.timeframe]))
        return warmup, range(begin, finish)


def metrics_for(trades):
    result = compute_metrics(trades)
    # Zero-return trades end both streaks. Repository PF and net-R math stay the same.
    if any(trade['net_r'] == 0 for trade in trades):
        wins = losses = 0
        result['best_win_streak'] = result['worst_loss_streak'] = 0
        for trade in trades:
            wins = wins + 1 if trade['net_r'] > 0 else 0
            losses = losses + 1 if trade['net_r'] < 0 else 0
            result['best_win_streak'] = max(result['best_win_streak'], wins)
            result['worst_loss_streak'] = max(result['worst_loss_streak'], losses)
    if not math.isfinite(result['pf']):
        result['pf'] = 'inf'
    result.update(funding_usd=sum(t['funding_usd'] for t in trades),
                  funding_net_r=sum(t['funding_usd'] / t['initial_risk'] for t in trades),
                  financed_trades=sum(t['funding_days'] > 0 for t in trades),
                  realized_pnl_usd=sum(t['pnl'] for t in trades))
    return result


def replay(data, family, symbol, value, start, end, balance, detail, execution_factory=CostedExecution):
    strategy, rr = family.strategy(value)
    engine = BacktestEngine(initial_balance=balance, rr_ratio=rr,
                            risk_pct_overrides={strategy.NAME: RISK})
    execution = execution_factory(balance, symbol, rr, start, end)
    execution.slip_price *= family.slippage_multiplier
    engine.execution = engine.event_engine.execution = execution
    engine.risk._get_balance = execution.get_account_balance
    engine.risk._loss_per_lot = execution.loss_per_lot
    engine.add_strategy(strategy, [symbol])
    execution.configure_timeframes(data.execution_stream)
    warmup, indexes = data.window(start, end)
    for bar in warmup:
        engine.event_engine.warmup_bar(bar)
    nonlimit_warmup = getattr(strategy, 'nonlimit_proposals', 0)
    curve = MarkedEquity(balance)
    curve.mark(start, balance)
    for index in indexes:
        bar = data.bars[index]
        active = bool(execution._positions or execution._pending)
        if bar.timeframe not in data.signal_timeframes and not active and strategy.ORDER_TYPE == 'MARKET':
            # Flat fill-only bars cannot change equity or a market order.
            continue
        engine.process_bar(bar)
        if bar.timeframe == data.fill and (active or execution._positions):
            curve.mark(data.closes[index], execution.get_equity())
    trades = execution.get_closed_trades()
    ending_equity = execution.mark_boundary(end)
    curve.mark(end, ending_equity)
    metrics = metrics_for(trades)
    result = {'params': family.params(value), 'start_utc': str(start), 'end_utc': str(end),
              'warmup_entry_candles': sum(bar.timeframe == data.entry for bar in warmup),
              'warmup_by_timeframe': {tf: sum(bar.timeframe == tf for bar in warmup) for tf in data.signal_timeframes},
              'start_equity_usd': balance,
              'ending_balance_usd': execution.get_account_balance(), 'ending_equity_usd': ending_equity,
              'max_equity_dd_pct': curve.drawdown, 'metrics': metrics,
              'positions_at_end': list(execution._positions.values()),
              'orders_at_end': list(execution._pending.values()),
              'limit_rejections': {**execution.limit_rejections,
                                   'pre_submission_stop_intent': getattr(strategy, 'nonlimit_proposals', 0) - nonlimit_warmup},
              'last_bid_mark': execution._quotes.get(symbol)}
    if detail:
        result.update(trades=trades, equity=curve.points)
    return result


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def append_ledger(candidate, tag, message):
    marker = f'<!-- {candidate} {tag} -->'
    content = LEDGER.read_text(encoding='utf-8')
    if marker in content:
        return
    with LEDGER.open('a', encoding='utf-8') as handle:
        handle.write(f'\n{marker}\n- {utc_now():%H:%M} UTC, `{candidate}`. {message}\n')


def deadline_check(deadline):
    if deadline is not None and utc_now() >= deadline:
        raise TimeoutError('Reached the time reserved for closeout')


def cached_replay(path, deadline, *args, detail):
    if path.exists():
        return read_json(path)
    deadline_check(deadline)
    result = replay(*args, detail=detail)
    save_json(path, result)
    print(f'{utc_now():%H:%M:%S} UTC {path.parent.name}/{path.name} {format_metrics(result["metrics"], result["max_equity_dd_pct"])}',
          flush=True)
    return result


def summarize(baseline, folds):
    closed = []
    chained = MarkedEquity(INITIAL_BALANCE)
    retention = []
    number = 0
    for fold in folds:
        if 'oos' not in fold:
            continue
        number += 1
        out = fold['oos']
        closed.extend(out['trades'])
        for when, marked in out['equity']:
            chained.mark(when, marked)
        if fold['retention_pct'] is not None:
            retention.append(fold['retention_pct'])
    metrics = metrics_for(closed)
    average = sum(retention) / len(retention) if retention else 0.0
    expectancy = metrics['expectancy']
    rating = ('FAIL' if expectancy <= 0 or average <= 0 else
              'STRONG' if average >= 70 else 'MODERATE' if average >= 40 else 'WEAK')
    gates = {'closed_trades_gt_100': metrics['trades'] > 100,
             'chained_mtm_drawdown_lt_20_pct': chained.drawdown < 20,
             'net_pf_gt_1_10': float(metrics['pf']) > 1.10}
    if number < 5:
        status = 'PROVISIONAL' if len(folds) == 5 else 'UNFINISHED'
    elif all(gates.values()):
        status = 'NUMERIC_PASS_COST_REVIEW'
    else:
        status = 'REJECTED'
    return {'status': status, 'baseline': {k: v for k, v in baseline.items() if k not in ('trades', 'equity')},
            'oos_metrics': metrics, 'gates': gates, 'oos_folds_executed': number, 'oos_years': number * 2,
            'average_retention_pct': average if retention else None, 'retention_rating': rating,
            'chained_max_equity_dd_pct': chained.drawdown,
            'ending_equity_usd': chained.points[-1][1] if chained.points else INITIAL_BALANCE,
            'folds': [{**row, 'oos': {k: v for k, v in row['oos'].items() if k not in ('trades', 'equity')}}
                      if 'oos' in row else row for row in folds]}


def format_metrics(metrics, dd):
    return (f'{metrics["trades"]} trades, {metrics["win_rate"]:.1f}% wins, '
            f'{metrics["total_r"]:+.2f}R, PF {float(metrics["pf"]):.3f}, '
            f'{metrics["expectancy"]:+.3f}R/trade, {dd:.2f}% equity DD, '
            f'win/loss streaks {metrics["best_win_streak"]}/{metrics["worst_loss_streak"]}')


def artifact_link(path, title):
    relative = path.resolve().relative_to(ROOT) if path.resolve().is_relative_to(ROOT) else None
    return f'[{title}](../{relative.as_posix()})' if relative else f'[{title}](<{path.as_posix()}>)'


def run_candidate(key, symbol, output, deadline, versions):
    family = FAMILIES[key]
    candidate = family.candidate_id(symbol)
    revision = '' if output.resolve() == OUTPUT.resolve() else f'-{output.name}'
    audit_path = output / 'coverage' / f'{candidate}.json'
    out_dir = output / 'runs' / candidate
    if not audit_path.exists():
        print(f'{candidate} waiting for data audit', flush=True)
        return
    coverage = read_json(audit_path)
    if not coverage['eligible']:
        print(f'{candidate}: skipped audit, {coverage["reasons"]}', flush=True)
        return
    for item in coverage['prepared'].values():
        if file_hash(Path(item['path'])) != item['sha256']:
            raise ValueError(f'Prepared source has changed: {item["path"]}')
    manifest_path = out_dir / 'manifest.json'
    summary_path = out_dir / 'summary.json'
    if summary_path.exists() and len(read_json(summary_path)['folds']) == 5:
        return  # Preserve finished runs with their original input and code manifest.
    manifest = {'id': candidate, 'family': key, 'symbol': symbol, 'entry': family.tf_entry,
                'fill': family.tf_fill, 'sources': coverage, 'versions': versions, 'workers': 1,
                'previously_seen_oos_experiment': (output.name in ('recovered_fx', 'recovered_nasdaq')
                                                   or family.variant == '-TREND120' or family.number == '23'
                                                   or family.number == '04' and family.tf_entry == 'H4'),
                'risk_pct': RISK, 'baseline': family.params(family.baseline),
                'grid': [family.params(value) for value in family.grid], 'train_years': 4,
                'test_years': 2, 'step_years': 2, 'min_train_trades': MIN_TRAIN_TRADES,
                'select': 'max net-R expectancy, then total R, then lower grid index',
                'slippage_pips_market_entry_and_stop': SLIPPAGE[symbol] * family.slippage_multiplier,
                'slippage_pips_limit_entry': 0.0,
                'annual_funding_rate': FUNDING[symbol],
                'configured_spread_pips': config.BACKTEST_SPREAD_PIPS[symbol],
                'commission_per_round_trip_lot_usd': config.BACKTEST_COMMISSION_PER_LOT.get(symbol, config.COMMISSION_PER_LOT)}
    if manifest_path.exists():
        if read_json(manifest_path) != manifest:
            raise ValueError(f'{candidate}: source, parameters, or code changed since checkpoint')
    else:
        save_json(manifest_path, manifest)

    data = LoadedBars(coverage, family.tf_entry, family.tf_fill)
    train_start = datetime.fromisoformat(coverage.get('train_start_utc', TRAIN_START.isoformat()))
    test_stop = datetime.fromisoformat(coverage.get('oos_end_utc', END.isoformat()))
    baseline_end = train_start.replace(year=train_start.year + 4)
    baseline_path = out_dir / 'baseline.json'
    baseline = cached_replay(baseline_path, deadline, data, family, symbol, family.baseline,
                             train_start, baseline_end, INITIAL_BALANCE, detail=True)
    append_ledger(candidate, 'baseline' + revision,
                  f'First training-window baseline ({family.grid_key}={family.baseline}). '
                  f'{format_metrics(baseline["metrics"], baseline["max_equity_dd_pct"])}. '
                  f'Next, rank the frozen grid in fold 1. {artifact_link(baseline_path, "Baseline and trades")}, '
                  f'{artifact_link(manifest_path, "manifest and costs")}, {artifact_link(audit_path, "coverage")}.')
    folds = []
    balance = INITIAL_BALANCE
    for number in range(1, 6):
        start = train_start.replace(year=train_start.year + 2 * (number - 1))
        boundary = start.replace(year=start.year + 4)
        stop = boundary.replace(year=boundary.year + 2)
        assert stop <= test_stop
        fold_dir = out_dir / f'fold_{number:02d}'
        fold_path = fold_dir / 'fold.json'
        selection = fold_dir / 'selection.json'
        if fold_path.exists():
            fold = read_json(fold_path)
        else:
            if selection.exists():
                chosen = read_json(selection)
            else:
                training = []
                for index, value in enumerate(family.grid):
                    path = fold_dir / f'train_{index}.json'
                    if number == 1 and value == family.baseline and not path.exists():
                        reused = {field: value for field, value in baseline.items() if field not in ('equity', 'trades')}
                        save_json(path, {**reused, 'reused_baseline': str(baseline_path)})
                    run = cached_replay(path, deadline, data, family, symbol, value, start, boundary,
                                        INITIAL_BALANCE, detail=False)
                    training.append(run)
                eligible = [i for i, run in enumerate(training) if run['metrics']['trades'] >= MIN_TRAIN_TRADES]
                best = max(eligible, key=lambda i: (training[i]['metrics']['expectancy'],
                                                    training[i]['metrics']['total_r'], -i), default=None)
                chosen = {'train_start_utc': str(start), 'train_end_utc': str(boundary),
                          'test_start_utc': str(boundary), 'test_end_utc': str(stop), 'selected_index': best,
                          'train': training[best] if best is not None else None}
                save_json(selection, chosen)
            index = chosen['selected_index']
            fold = {'fold': number, **chosen}
            if index is not None:
                oos = cached_replay(fold_dir / 'oos.json', deadline, data, family, symbol,
                                    family.grid[index], boundary, stop, balance, detail=True)
                is_expectancy = chosen['train']['metrics']['expectancy']
                ret = oos['metrics']['expectancy'] / is_expectancy * 100 if is_expectancy > 0 else None
                fold.update(oos=oos, retention_pct=ret)
            save_json(fold_path, fold)

        folds.append(fold)
        if 'oos' in fold:
            oos = fold['oos']
            balance = oos['ending_equity_usd']
            retention = fold['retention_pct']
            ret_text = 'N/A' if retention is None else f'{retention:.1f}%'
            value = family.grid[fold['selected_index']]
            message = (f'Fold {number}, {boundary:%Y-%m-%d} to {stop:%Y-%m-%d} OOS, {family.grid_key}={value}. '
                       f'{format_metrics(oos["metrics"], oos["max_equity_dd_pct"])}. '
                       f'Retention {ret_text}. Boundary exposure {len(oos["positions_at_end"])} open and '
                       f'{len(oos["orders_at_end"])} unfilled. {artifact_link(fold_path, "Fold details")}')
        else:
            message = (f'Fold {number}, {boundary:%Y-%m-%d} to {stop:%Y-%m-%d} OOS skipped. No setting closed '
                       f'{MIN_TRAIN_TRADES} training trades. {artifact_link(selection, "Frozen training selection")}')
        append_ledger(candidate, f'fold-{number}{revision}', message + (f'. Next, fold {number + 1}.' if number < 5 else '. Next, aggregate.'))
        save_json(summary_path, summarize(baseline, folds))

    summary = read_json(summary_path)
    metrics = summary['oos_metrics']
    message = (f'{summary["status"]} across {summary["oos_years"]} OOS calendar years. '
               f'{format_metrics(metrics, summary["chained_max_equity_dd_pct"])}. '
               f'Retention {summary["retention_rating"]}. '
               f'Funding {metrics["funding_net_r"]:.2f}R across {metrics["financed_trades"]} closed trades. '
               f'{artifact_link(summary_path, "Combined and per-fold results")}.')
    append_ledger(candidate, 'summary' + revision, message)
    print(f'{candidate} {message}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--families', nargs='+', choices=FAMILIES, default=list(FAMILIES))
    parser.add_argument('--symbols', nargs='+', choices=UNIVERSE, default=UNIVERSE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--stop-starting-at', type=datetime.fromisoformat,
                        help='UTC deadline for starting another replay, including +00:00')
    args = parser.parse_args()
    if args.stop_starting_at is not None and args.stop_starting_at.tzinfo is None:
        parser.error('--stop-starting-at requires an explicit UTC offset')
    if config.LOT_SIZE_MODE != 'DYNAMIC':
        parser.error('This study requires the repository dynamic lot-size mode')
    logging.getLogger().setLevel(logging.ERROR)
    versions = {name: file_hash(ROOT / name) for name in VERSION_FILES}
    for key in args.families:
        family = FAMILIES[key]
        for symbol in args.symbols:
            if symbol not in family.symbols:
                continue
            candidate = family.candidate_id(symbol)
            try:
                deadline_check(args.stop_starting_at)
                run_candidate(key, symbol, args.output, args.stop_starting_at, versions)
            except TimeoutError as exc:
                append_ledger(candidate, 'deadline', f'{exc}. Resume from the last saved replay.')
                return


if __name__ == '__main__':
    main()
