"""Frozen strategy grids shared by the standard and cost-aware research CLIs."""

from dataclasses import dataclass, field

import config
from strategies.research_brackets import (
    OpeningCandleStrategy, PriorRangeBreakoutStrategy, RsiPullbackStrategy,
    TimeSeriesMomentumStrategy, TrendFilteredPriorRangeBreakoutStrategy,
)
from strategies.research_price_levels import (
    FailedChannelBreakStrategy, NarrowRangeBreakoutStrategy,
    RoundNumberCascadeStrategy, RoundNumberReversalStrategy,
)
from strategies.research_session_signals import (
    CashSelloffOvernightStrategy, ClosingMomentumStrategy, DailyShockReversalStrategy, LocalCurrencyHoursStrategy,
    LondonFixReversalStrategy, MonthTurnStrategy, SameDayShockStrategy, TimedBracketStrategy,
    TokyoFixReversalStrategy, WeekendGapReversalStrategy,
)
from strategies.research_squeeze import SqueezeReleaseStrategy
from strategies.research_cfd_ebp import CfdEbpLimitStrategy
from strategies.research_frankfurt_fix import FrankfurtFixStrategy
from strategies.research_hikkake import HikkakeStrategy
from strategies.research_london_momentum import LondonOverlapMomentumStrategy
from strategies.research_adx_pullback import AdxPullbackStrategy

UNIVERSE = (*config.SYMBOLS, 'XAUUSD', 'USA100')
CFDS = ('USA100', 'XAUUSD')


@dataclass(frozen=True)
class CandidateFamily:
    number: str
    strategy_class: type
    tf_entry: str
    tf_fill: str
    symbols: tuple[str, ...]
    grid_key: str
    grid: tuple[float, ...]
    baseline: float
    rr: float
    variant: str = ''
    slippage_multiplier: float = 1.0
    fixed_params: dict = field(default_factory=dict)
    session: str = '261120'

    def params(self, value):
        return {**self.fixed_params, 'tf_entry': self.tf_entry, 'tf_fill': self.tf_fill,
                'rr_ratio': self.rr, self.grid_key: value}

    def strategy(self, value):
        params = self.params(value)
        rr = params.pop('rr_ratio')
        return self.strategy_class(**params), rr

    def candidate_id(self, symbol):
        return f'R{self.session}-{self.number}-{symbol}-{self.tf_entry}{self.variant}'

    def walk_forward_config(self):
        strategy, _ = self.strategy(self.baseline)
        fixed = self.params(self.baseline)
        del fixed[self.grid_key]
        return {'class': self.strategy_class, 'timeframes': strategy.TIMEFRAMES,
                'symbols': list(self.symbols), 'fixed_params': fixed,
                'param_grid': {self.grid_key: list(self.grid)}}


FAMILIES = {
    'research_rsi2_h4': CandidateFamily('01', RsiPullbackStrategy, 'H4', 'H1', UNIVERSE,
                                       'threshold', (5, 10, 20), 10, 1.5),
    'research_rsi2_h1': CandidateFamily('01', RsiPullbackStrategy, 'H1', 'M15', UNIVERSE,
                                       'threshold', (5, 10, 20), 10, 1.5),
    'research_rsi2_d1': CandidateFamily('01', RsiPullbackStrategy, 'D1', 'H1', UNIVERSE,
                                       'threshold', (5, 10, 20), 10, 1.5),
    'research_opening_m5': CandidateFamily('02', OpeningCandleStrategy, 'M5', 'M5', CFDS,
                                          'rr_ratio', (1.5, 2.0, 3.0, 5.0), 2.0, 2.0),
    'research_opening_m15': CandidateFamily('02', OpeningCandleStrategy, 'M15', 'M5', CFDS,
                                           'rr_ratio', (1.5, 2.0, 3.0, 5.0), 2.0, 2.0),
    'research_prior_range_h1': CandidateFamily('03', PriorRangeBreakoutStrategy, 'H1', 'M15', UNIVERSE,
                                               'multiplier', (0.35, 0.5, 0.65), 0.5, 2.0),
    'research_prior_range_h4': CandidateFamily('03', PriorRangeBreakoutStrategy, 'H4', 'H1', UNIVERSE,
                                               'multiplier', (0.35, 0.5, 0.65), 0.5, 2.0),
    'research_momentum_d1': CandidateFamily('04', TimeSeriesMomentumStrategy, 'D1', 'H1', UNIVERSE,
                                            'lookback', (20, 63, 126), 63, 2.0),
    'research_momentum_h4': CandidateFamily('04', TimeSeriesMomentumStrategy, 'H4', 'H1', UNIVERSE,
                                            'lookback', (20, 63, 126), 63, 2.0),
    'research_narrow_range_h4': CandidateFamily('07', NarrowRangeBreakoutStrategy, 'H4', 'H1', UNIVERSE,
                                               'days', (4, 7), 7, 2.0),
    'research_narrow_range_h1': CandidateFamily('07', NarrowRangeBreakoutStrategy, 'H1', 'M15', UNIVERSE,
                                               'days', (4, 7), 7, 2.0),
    'research_round_reversal_h4': CandidateFamily('08', RoundNumberReversalStrategy, 'H4', 'H1', tuple(config.SYMBOLS),
                                                  'spacing_pips', (50, 100), 50, 1.5),
    'research_round_reversal_h1': CandidateFamily('08', RoundNumberReversalStrategy, 'H1', 'M15', tuple(config.SYMBOLS),
                                                  'spacing_pips', (50, 100), 50, 1.5),
    'research_closing_momentum_m15': CandidateFamily('09', ClosingMomentumStrategy, 'M15', 'M5', CFDS,
                                                     'threshold_bps', (0, 15, 30), 15, 1.5),
    'research_local_currency_h1': CandidateFamily('10', LocalCurrencyHoursStrategy, 'H1', 'M15',
                                                  tuple(symbol for symbol in config.SYMBOLS if symbol != 'USDCAD'),
                                                  'stop_atr', (1, 1.5, 2), 1.5, 1.5),
    'research_squeeze_h4': CandidateFamily('11', SqueezeReleaseStrategy, 'H4', 'H1', UNIVERSE,
                                           'channel_multiplier', (1.25, 1.5, 1.75), 1.5, 2.0),
    'research_squeeze_h1': CandidateFamily('11', SqueezeReleaseStrategy, 'H1', 'M15', UNIVERSE,
                                           'channel_multiplier', (1.25, 1.5, 1.75), 1.5, 2.0),
    'research_squeeze_m15': CandidateFamily('11', SqueezeReleaseStrategy, 'M15', 'M5', CFDS,
                                            'channel_multiplier', (1.25, 1.5, 1.75), 1.5, 2.0),
    'research_failed_channel_h4': CandidateFamily('12', FailedChannelBreakStrategy, 'H4', 'H1', UNIVERSE,
                                                 'lookback', (20, 40, 60), 20, 1.5),
    'research_failed_channel_d1': CandidateFamily('12', FailedChannelBreakStrategy, 'D1', 'H1', UNIVERSE,
                                                 'lookback', (20, 40, 60), 20, 1.5),
    'research_month_turn_d1': CandidateFamily('13', MonthTurnStrategy, 'D1', 'H1', CFDS,
                                              'opening_sessions', (2, 3, 5), 3, 1.5),
    'research_prior_range_trend_h4': CandidateFamily('03', TrendFilteredPriorRangeBreakoutStrategy, 'H4', 'H1',
                                                     ('XAUUSD',), 'multiplier', (0.35, 0.5, 0.65), 0.5, 2.0,
                                                     variant='-TREND120'),
    'research_weekend_gap_h1': CandidateFamily('14', WeekendGapReversalStrategy, 'H1', 'M15', tuple(config.SYMBOLS),
                                               'gap_atr', (0.50, 0.75, 1.0), 0.75, 1.5, slippage_multiplier=3),
    'research_weekend_gap_h4': CandidateFamily('14', WeekendGapReversalStrategy, 'H4', 'H1', tuple(config.SYMBOLS),
                                               'gap_atr', (0.50, 0.75, 1.0), 0.75, 1.5, slippage_multiplier=3),
    'research_london_fix_h1': CandidateFamily('15', LondonFixReversalStrategy, 'H1', 'M15', tuple(config.SYMBOLS),
                                              'threshold_bps', (0, 2, 5), 2, 1.5),
    'research_tokyo_fix_m5': CandidateFamily('16', TokyoFixReversalStrategy, 'M5', 'M5',
                                             ('USDJPY', 'AUDUSD', 'NZDUSD'), 'threshold_bps', (0, 2, 5), 2, 1.5),
    'research_cfd_ebp_limit_h4': CandidateFamily('17', CfdEbpLimitStrategy, 'H4', 'H1', CFDS,
                                                'range_bps', (25, 50, 75), 50, 2.0,
                                                fixed_params={
                                                    'pip_sizes': {symbol: config.PIP_SIZE[symbol] for symbol in CFDS},
                                                    'spread_prices': {symbol: config.PIP_SIZE[symbol] * config.BACKTEST_SPREAD_PIPS[symbol]
                                                                      for symbol in CFDS},
                                                }),
    'research_daily_shock_d1': CandidateFamily('18', DailyShockReversalStrategy, 'D1', 'H1',
                                               (*config.SYMBOLS, 'XAUUSD'),
                                               'deviations', (1.25, 1.5, 2.0), 2.0, 1.5),
    'research_nasdaq_overnight_h1': CandidateFamily('19', TimedBracketStrategy, 'H1', 'M15', ('USA100',),
                                                    'entry_minutes', (60, 120, 180), 120, 1.5),
    'research_gold_day_m15': CandidateFamily('20', TimedBracketStrategy, 'M15', 'M5', ('XAUUSD',),
                                             'entry_minutes', (495, 510, 525), 510, 1.5, variant='-AM',
                                             fixed_params={'direction': 'SELL'}),
    'research_gold_overnight_m15': CandidateFamily('20', TimedBracketStrategy, 'M15', 'M5', ('XAUUSD',),
                                                   'entry_minutes', (795, 810, 825), 810, 1.5, variant='-PM'),
    'research_gold_same_day_shock_h1': CandidateFamily('21', SameDayShockStrategy, 'H1', 'M15', ('XAUUSD',),
                                                       'deviations', (1.25, 1.5, 2.0), 2.0, 1.5),
    'research_round_cascade_m15': CandidateFamily('22', RoundNumberCascadeStrategy, 'M15', 'M5',
                                                  tuple(config.SYMBOLS), 'spacing_pips', (50, 100), 100, 1.5),
    'research_nasdaq_selloff_drift_h1': CandidateFamily('23', CashSelloffOvernightStrategy, 'H1', 'M15', ('USA100',),
                                                        'threshold_bps', (0, 15, 30), 15, 1.5),
    'research_hikkake_h4': CandidateFamily('01', HikkakeStrategy, 'H4', 'H1', UNIVERSE,
                                           'confirmation_bars', (1, 2, 3), 3, 1.5, session='261123'),
    'research_hikkake_d1': CandidateFamily('01', HikkakeStrategy, 'D1', 'H1', UNIVERSE,
                                           'confirmation_bars', (1, 2, 3), 3, 1.5, session='261123'),
    'research_hikkake_h1': CandidateFamily('01', HikkakeStrategy, 'H1', 'M15', UNIVERSE,
                                           'confirmation_bars', (1, 2, 3), 3, 1.5, session='261123'),
    'research_hikkake_m15': CandidateFamily('01', HikkakeStrategy, 'M15', 'M5', CFDS,
                                            'confirmation_bars', (1, 2, 3), 3, 1.5, session='261123'),
    'research_hikkake_m5': CandidateFamily('01', HikkakeStrategy, 'M5', 'M5', CFDS,
                                           'confirmation_bars', (1, 2, 3), 3, 1.5, session='261123'),
    'research_frankfurt_fix_m15': CandidateFamily('04', FrankfurtFixStrategy, 'M15', 'M5', tuple(config.SYMBOLS),
                                                  'threshold_bps', (0, 2, 5), 2, 1.5, session='261123'),
    'research_london_momentum_h1': CandidateFamily('01', LondonOverlapMomentumStrategy, 'H1', 'M15', ('EURUSD',),
                                                    'threshold_bps', (3, 5, 8), 5, 1.5, session='261207'),
    'research_adx_pullback_h4': CandidateFamily('02', AdxPullbackStrategy, 'H4', 'H1', UNIVERSE,
                                              'adx_threshold', (25, 30, 35), 30, 1.5, session='261210'),
    'research_adx_pullback_h1': CandidateFamily('02', AdxPullbackStrategy, 'H1', 'M15', UNIVERSE,
                                              'adx_threshold', (25, 30, 35), 30, 1.5, session='261210'),
}
