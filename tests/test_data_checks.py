from datetime import UTC, datetime, timedelta

import pytest

from checks.data_checks import DataCheckError, check

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)


def test_zero_rows_fail():
    with pytest.raises(DataCheckError, match="0 rows"):
        check([], NOW)


def test_data_older_than_26_hours_fails():
    with pytest.raises(DataCheckError, match="limit is 1 day, 2:00:00"):
        check([NOW - timedelta(days=9), NOW - timedelta(hours=26, seconds=1)], NOW)


def test_newest_row_decides_and_exactly_26_hours_is_still_fresh():
    assert check([NOW - timedelta(days=9), NOW - timedelta(hours=26)], NOW) == timedelta(hours=26)
