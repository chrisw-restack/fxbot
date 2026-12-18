"""US equity cash-session holidays used by historical opening strategies."""

from datetime import date, timedelta
from functools import lru_cache

from dateutil.easter import easter


def _observed(day):
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def _nth_weekday(year, month, weekday, number):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (number - 1))


@lru_cache(maxsize=40)
def cash_holidays(year):
    first = date(year, 1, 1)
    # For a Saturday New Year's Day the prior year-end remains a trading day.
    new_year = first + timedelta(days=1) if first.weekday() == 6 else first
    may_end = date(year, 5, 31)
    holidays = {new_year, _nth_weekday(year, 1, 0, 3), _nth_weekday(year, 2, 0, 3),
                easter(year) - timedelta(days=2), may_end - timedelta(days=may_end.weekday()),
                _observed(date(year, 7, 4)), _nth_weekday(year, 9, 0, 1),
                _nth_weekday(year, 11, 3, 4), _observed(date(year, 12, 25))}
    if year >= 2022:
        holidays.add(_observed(date(year, 6, 19)))
    holidays.update(day for day in (date(2007, 1, 2), date(2012, 10, 29), date(2012, 10, 30),
                                    date(2018, 12, 5), date(2025, 1, 9)) if day.year == year)
    return frozenset(holidays)
