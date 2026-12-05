"""Decision tests for the time series foundation.

``is_regular`` takes an already-computed ``SeriesCheck`` and ``Period``
validates its own count, so neither needs a test double. Each test names the
``time-series`` spec scenario it protects.
"""

import pytest
from ml_helper.core.time_series import (
    Period,
    SeriesCheck,
    SeriesError,
    TimeUnit,
    is_regular,
)


def test_no_duplicates_and_no_gaps_is_regular():
    """Scenario: No duplicates and no gaps."""
    assert is_regular(SeriesCheck(rows=3, duplicate_timestamps=0, missing_periods=0))


def test_one_duplicate_is_irregular():
    """Scenario: One duplicate."""
    assert not is_regular(SeriesCheck(rows=3, duplicate_timestamps=1, missing_periods=0))


def test_one_gap_is_irregular():
    """Scenario: One gap."""
    assert not is_regular(SeriesCheck(rows=3, duplicate_timestamps=0, missing_periods=1))


def test_period_count_below_one_is_rejected():
    """Scenario: Count below one."""
    with pytest.raises(SeriesError, match="at least one"):
        Period(TimeUnit.HOUR, 0)
