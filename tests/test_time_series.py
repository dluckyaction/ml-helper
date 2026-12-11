"""Tests for the polars implementation of the time series foundation.

Each test names the ``time-series`` spec scenario or the knowledge docstring
limitation it protects. Expected timestamps are written out by hand.
"""

from datetime import datetime

import polars as pl
import pytest
from ml_helper.core.time_series import (
    Period,
    SeriesCheck,
    SeriesError,
    TimestampFormat,
    TimeUnit,
)
from ml_helper.infrastructure.shared.time_series import PolarsTimeSeries

SERIES = PolarsTimeSeries()


def prepare(times, values=None, fmt=TimestampFormat.AUTO, **columns):
    """Prepare a table with columns ``when`` and ``units``."""
    values = values if values is not None else [1.0] * len(times)
    table = pl.DataFrame({"when": times, "units": values, **columns})
    return SERIES.prepare(table, "when", "units", fmt)


def timestamps(series: pl.DataFrame) -> list[datetime]:
    return series.get_column("timestamp").to_list()


# --- Series from a table -------------------------------------------------------


def test_series_has_two_ordered_parts():
    """Scenario: Unordered table with an extra column."""
    series = prepare(["2025-01-02", "2025-01-01"], [5, 7], store=["a", "b"])
    assert series.columns == ["timestamp", "value"]
    assert timestamps(series) == [datetime(2025, 1, 1), datetime(2025, 1, 2)]
    assert series.get_column("value").to_list() == [7.0, 5.0]


# --- Timestamps and time zones ---------------------------------------------------


def test_date_without_time_becomes_midnight():
    """Scenario: Date without time of day."""
    assert timestamps(prepare(["2025-01-03"])) == [datetime(2025, 1, 3)]


def test_time_of_day_is_kept():
    """Scenario: Time of day kept."""
    assert timestamps(prepare(["2025-01-03 10:15:30"])) == [datetime(2025, 1, 3, 10, 15, 30)]


def test_utc_offset_keeps_the_local_clock():
    """Scenario: UTC offset in text."""
    series = prepare(["2025-03-30T01:30+01:00"])
    assert timestamps(series) == [datetime(2025, 3, 30, 1, 30)]
    assert series.schema["timestamp"] == pl.Datetime("us")


def test_zone_aware_column_keeps_the_local_clock():
    """Scenario: Zone-aware column."""
    aware = pl.Series([datetime(2025, 2, 1)]).dt.replace_time_zone("Europe/Madrid")
    assert timestamps(prepare(aware)) == [datetime(2025, 2, 1)]


def test_date_ending_in_digits_is_not_taken_for_an_offset():
    """Scenario: Date without time of day, when the date ends like an offset (-12-01)."""
    assert timestamps(prepare(["2025-12-01"])) == [datetime(2025, 12, 1)]


# --- Timestamp formats -----------------------------------------------------------


def test_ambiguous_slash_date_is_read_day_first():
    """Scenario: Ambiguous slash date in automatic mode."""
    assert timestamps(prepare(["03/04/2025"])) == [datetime(2025, 4, 3)]


def test_iso_date_time_in_automatic_mode():
    """Scenario: ISO date-time in automatic mode."""
    assert timestamps(prepare(["2025-01-03T10:00:05"])) == [datetime(2025, 1, 3, 10, 0, 5)]


def test_month_first_with_and_without_time():
    """Scenario: Month-first format with and without time."""
    series = prepare(["04/13/2025", "04/14/2025 10:00"], fmt=TimestampFormat.MONTH_FIRST)
    assert timestamps(series) == [datetime(2025, 4, 13), datetime(2025, 4, 14, 10, 0)]


def test_year_and_month_format():
    """Scenario: Year and month format."""
    series = prepare(["2025-01"], fmt=TimestampFormat.YEAR_MONTH)
    assert timestamps(series) == [datetime(2025, 1, 1)]


# --- Numeric timestamps --------------------------------------------------------


@pytest.mark.parametrize("year", [2025, "2025"])
def test_year_numbers_become_first_of_january(year):
    """Scenario: Year numbers (as a number or as text)."""
    assert timestamps(prepare([year], fmt=TimestampFormat.YEAR)) == [datetime(2025, 1, 1)]


def test_unix_seconds():
    """Scenario: Unix seconds."""
    series = prepare([1735898400], fmt=TimestampFormat.UNIX_SECONDS)
    assert timestamps(series) == [datetime(2025, 1, 3, 10, 0)]


def test_whole_numbers_are_never_guessed():
    """Scenario: Whole numbers in automatic mode."""
    with pytest.raises(SeriesError, match="year or Unix seconds"):
        prepare([2024, 2025])


# --- Unusable input is rejected ------------------------------------------------


def test_missing_column_is_rejected():
    """Scenario: Missing column."""
    table = pl.DataFrame({"when": ["2025-01-01"], "amount": [1]})
    with pytest.raises(SeriesError, match="units"):
        SERIES.prepare(table, "when", "units")


def test_unparseable_timestamp_is_rejected():
    """Scenario: Unparseable timestamp."""
    with pytest.raises(SeriesError, match=r"when.*'soon'"):
        prepare(["2025-01-03", "soon"])


def test_non_numeric_value_is_rejected():
    """Scenario: Non-numeric value."""
    with pytest.raises(SeriesError, match=r"units.*'n/a'"):
        prepare(["2025-01-01", "2025-01-02"], ["12", "n/a"])


def test_empty_value_is_rejected():
    """Scenario: Empty value."""
    with pytest.raises(SeriesError, match="units"):
        prepare(["2025-01-01", "2025-01-02"], [3.0, None])


def test_empty_timestamp_is_rejected():
    """Scenario: Empty timestamp."""
    with pytest.raises(SeriesError, match="when"):
        prepare(["2025-01-01", None])


def test_table_without_rows_is_rejected():
    """Scenario: No rows."""
    table = pl.DataFrame({"when": [], "units": []}, schema={"when": pl.String, "units": pl.Float64})
    with pytest.raises(SeriesError, match="empty"):
        SERIES.prepare(table, "when", "units")


# --- Checking against a period ---------------------------------------------------
# A scenario where two timestamps "fall in the same period" shows up as one
# duplicate timestamp and no missing period.

DAY = "2025-01-01 "


def check(times, unit, every=1):
    return SERIES.check(prepare(times), Period(unit, every))


def counts(times, unit, every=1):
    result = check(times, unit, every)
    return result.duplicate_timestamps, result.missing_periods


def test_weeks_start_on_monday():
    """Scenario: Two timestamps in the same week (Monday and Sunday)."""
    assert counts(["2025-01-06", "2025-01-12"], TimeUnit.WEEK) == (1, 0)
    assert counts(["2025-01-05", "2025-01-06"], TimeUnit.WEEK) == (0, 0)


def test_fifteen_minute_blocks():
    """Scenario: Fifteen-minute blocks."""
    assert counts([DAY + "10:00", DAY + "10:14"], TimeUnit.MINUTE, 15) == (1, 0)
    assert counts([DAY + "10:14", DAY + "10:15"], TimeUnit.MINUTE, 15) == (0, 0)


def test_three_months_are_calendar_quarters():
    """Scenario: Three months are calendar quarters."""
    assert counts(["2025-01-15", "2025-03-31"], TimeUnit.MONTH, 3) == (1, 0)


def test_two_rows_in_one_month():
    """Scenario: Two rows in one month."""
    assert counts(["2025-01-01", "2025-01-15", "2025-02-01"], TimeUnit.MONTH) == (1, 0)


def test_two_rows_in_one_hour():
    """Scenario: Two rows in one hour."""
    assert counts([DAY + "10:00", DAY + "10:30"], TimeUnit.HOUR) == (1, 0)


def test_missing_days():
    """Scenario: Missing days."""
    assert counts(["2025-01-01", "2025-01-02", "2025-01-04", "2025-01-08"], TimeUnit.DAY) == (0, 4)


def test_months_of_different_lengths():
    """Scenario: Months of different lengths (March missing)."""
    assert counts(["2025-01-31", "2025-02-28", "2025-04-01"], TimeUnit.MONTH) == (0, 1)


def test_missing_quarter():
    """Scenario: Missing quarter."""
    assert counts(["2025-01-15", "2025-07-15"], TimeUnit.MONTH, 3) == (0, 1)


def test_missing_fifteen_minute_blocks():
    """Scenario: Missing fifteen-minute blocks."""
    assert counts([DAY + "10:00", DAY + "10:15", DAY + "11:00"], TimeUnit.MINUTE, 15) == (0, 2)


def test_daylight_saving_change_in_local_time():
    """Scenario: Daylight saving change in local time (clocks skip 02:00)."""
    assert counts(["2025-03-30 01:00", "2025-03-30 03:00"], TimeUnit.HOUR) == (0, 1)


def test_complete_check():
    """Scenario: Complete check."""
    result = check(["2025-01-01", "2025-01-01", "2025-01-03"], TimeUnit.DAY)
    assert result == SeriesCheck(rows=3, duplicate_timestamps=1, missing_periods=1)


def test_seconds():
    """Scenario: Periods (second unit): 10:00:00 to 10:00:03 misses two seconds."""
    assert counts([DAY + "10:00:00", DAY + "10:00:03"], TimeUnit.SECOND) == (0, 2)


def test_years():
    """Scenario: Periods (year unit): 2020 to 2023 misses 2021 and 2022."""
    assert counts(["2020-06-01", "2023-01-01"], TimeUnit.YEAR) == (0, 2)
