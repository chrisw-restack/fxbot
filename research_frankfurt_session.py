"""Run the Frankfurt FX bracket study with an exact pre-fix coverage check."""

from collections import Counter
from datetime import datetime, timezone

import pandas as pd

from audit_hikkake_research import OUT, schedule
from audit_strategy_research import save_json
from research_hikkake_session import RESEARCH_VERSIONS, coverage_for, main
from strategies.research_frankfurt_fix import FRANKFURT, benchmark_time, target_holidays

OUTPUT = OUT / 'frankfurt'


def fx_fix_coverage(family, symbol, cache, output):
    base = coverage_for(family, symbol, cache, output)
    if not base['prepared'] or 'frankfurt_windows' in base:
        return base
    fills = pd.DatetimeIndex(pd.read_csv(base['prepared']['M5']['path'], usecols=['time'], parse_dates=['time']).time)
    signals = pd.DatetimeIndex(pd.read_csv(base['prepared']['M15']['path'], usecols=['time'], parse_dates=['time']).time)
    windows = schedule(symbol)
    days = pd.bdate_range(windows[0][0], windows[-1][-1], inclusive='left')
    months = Counter()
    scheduled_closed = Counter()
    holes = []
    completed = []
    for stamp in days:
        day = stamp.date()
        if day in target_holidays(day.year):
            scheduled_closed[day.year] += 1
            continue
        clock = benchmark_time(day)
        fix = datetime.combine(day, clock, FRANKFURT).astimezone(timezone.utc).replace(tzinfo=None)
        minutes = pd.date_range(end=fix, periods=46, freq='5min')
        decision = minutes[-1]
        missing_m5 = minutes.difference(fills)
        missing_m15 = minutes[:-1:3].difference(signals)
        months[clock.isoformat()] += 1
        completed.append((decision, len(missing_m5) == len(missing_m15) == 0))
        if len(missing_m5) or len(missing_m15):
            holes.append({'decision_utc': decision, 'clock_frankfurt': clock.isoformat(),
                          'missing_m5': missing_m5.astype(str).tolist(), 'missing_m15': missing_m15.astype(str).tolist(),
                          'exact_next_fill': decision in fills})

    def count(first, end):
        selected = [complete for decision, complete in completed if first <= decision < end]
        return {'eligible_days': len(selected), 'complete': sum(selected), 'missing': len(selected) - sum(selected)}

    yearly = {year: count(pd.Timestamp(year=year, month=1, day=1), pd.Timestamp(year=year+1, month=1, day=1))
              for year in range(windows[0][0].year, windows[-1][-1].year)}
    reasons = [f'Frankfurt windows missing on {values["missing"]}/{values["eligible_days"]} sessions in {year}'
               for year, values in yearly.items() if values['missing'] / values['eligible_days'] > .01]
    base['reasons'].extend(reasons)
    base['eligible_for_diagnostic_wf'] = not base['reasons']
    base['frankfurt_windows'] = {'by_year': yearly, 'decision_time_count': dict(months),
                                 'scheduled_target_closures_by_year': dict(scheduled_closed),
                                 'incomplete_candidates': holes,
                                 'by_fold': [{'fold': i, 'train': count(train, test), 'oos': count(test, cutoff)}
                                             for i, (train, test, cutoff) in enumerate(windows, 1)]}
    save_json(output / 'coverage' / f'{family.candidate_id(symbol)}.json', base)
    return base


if __name__ == '__main__':
    paths = (*RESEARCH_VERSIONS, 'research_frankfurt_session.py', 'strategies/research_frankfurt_fix.py')
    main(('research_frankfurt_fix_m15',), OUTPUT, paths, fx_fix_coverage)
