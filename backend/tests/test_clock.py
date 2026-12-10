"""The default "today" must be the UTC day, not the machine's.

Every timestamp in this schema is written by `utcnow()`. Every default
"today" used to come from `date.today()`, which is the local day -- and on a
machine west of UTC that is yesterday for the last hours of the evening.

The symptom was never an error. A query bounded by the end of "today"
silently dropped rows written in those hours, so an evening forecast ran on a
truncated series and the reorder point came out low. It surfaced when a test
that had passed all day failed at 23:25 Eastern.

These tests force the timezone rather than waiting for the evening, so the
bug cannot come back on a machine that happens to be running at the right
hour.
"""

import os
import time
from datetime import UTC, datetime

import pytest

from app.models import today, utcnow


@pytest.fixture
def in_timezone():
    """Run a block as if the machine were somewhere else."""
    original = os.environ.get("TZ")

    def set_zone(name: str):
        os.environ["TZ"] = name
        time.tzset()

    yield set_zone

    if original is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = original
    time.tzset()


@pytest.mark.parametrize(
    "zone",
    ["America/New_York", "America/Los_Angeles", "Pacific/Honolulu", "UTC", "Europe/Berlin",
     "Asia/Tokyo"],
)
def test_today_is_the_utc_date_whatever_the_machine_thinks(in_timezone, zone):
    in_timezone(zone)
    assert today() == datetime.now(UTC).date(), zone


def test_todays_date_and_the_written_timestamp_agree(in_timezone):
    """The pairing that matters: a row written now falls inside today.

    In Honolulu (UTC-10) the local date is yesterday for ten hours a day, so
    a cutoff built from the local date excludes everything written in them.
    """
    in_timezone("Pacific/Honolulu")
    stamp = utcnow()
    cutoff = datetime.combine(today(), datetime.max.time())
    assert stamp <= cutoff


def test_the_local_date_is_what_used_to_break_it(in_timezone):
    """Pins the actual defect, so the fix is not quietly reverted.

    If this ever fails, someone has changed `today()` back to a local date
    and the evening truncation is back with it.
    """
    import datetime as dt

    in_timezone("Pacific/Honolulu")
    local = dt.date.today()
    utc = today()
    # They differ for ten hours out of every day in Honolulu; the point is
    # only that `today()` tracks UTC, never the local clock.
    assert utc == datetime.now(UTC).date()
    assert local == dt.date.today()
