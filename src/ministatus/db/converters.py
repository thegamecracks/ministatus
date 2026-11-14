# https://docs.python.org/3/library/sqlite3.html#adapter-and-converter-recipes
import sqlite3
from datetime import UTC, date, datetime, timedelta


def adapt_date_iso(val: date) -> str:
    """Adapt date to ISO 8601 date."""
    return val.isoformat()


def adapt_datetime_iso(val: datetime) -> str:
    """Adapt datetime to timezone-naive ISO 8601 date."""
    val = val.astimezone(UTC)
    return val.replace(tzinfo=None).isoformat()


def adapt_datetime_epoch(val: datetime) -> int:
    """Adapt datetime to Unix timestamp."""
    return max(int(val.timestamp() * 1000), 0)


def adapt_timedelta(val: timedelta) -> int:
    """Adapt timedelta to milliseconds."""
    # ISO 8601 duration would be nice, but datetime doesn't support it
    return int(val.total_seconds() * 1000)


# Can't set multiple adapters for one type, so just use timestamp for datetimes
sqlite3.register_adapter(date, adapt_date_iso)
# sqlite3.register_adapter(datetime, adapt_datetime_iso)
sqlite3.register_adapter(datetime, adapt_datetime_epoch)
sqlite3.register_adapter(timedelta, adapt_timedelta)


def convert_date(val: bytes) -> date:
    """Convert ISO 8601 date to date object."""
    return date.fromisoformat(val.decode())


def convert_datetime(val: bytes) -> datetime:
    """Convert ISO 8601 datetime to datetime object."""
    dt = datetime.fromisoformat(val.decode())
    if dt.tzinfo:
        return dt.astimezone(UTC)
    return dt.replace(tzinfo=UTC)


def convert_timestamp(val: bytes) -> datetime:
    """Convert Unix epoch timestamp to datetime object."""
    ts = int(val) / 1000
    dt = datetime.fromtimestamp(ts)  # noqa: DTZ006 # see case below

    if ts < 86400:
        # The unix epoch probably got inserted into the database somehow...
        # Calling .astimezone() on this can cause an OSError for systems
        # with negative timezones, so we're just going to force the UTC
        # timezone on it. This changes the actual time being represented!
        return dt.replace(tzinfo=UTC)

    return dt.astimezone(UTC)


def convert_interval(val: bytes) -> timedelta:
    """Convert milliseconds to timdelta object."""
    return timedelta(seconds=int(val) / 1000)


sqlite3.register_converter("date", convert_date)
sqlite3.register_converter("datetime", convert_datetime)
sqlite3.register_converter("timestamp", convert_timestamp)
sqlite3.register_converter("interval", convert_interval)
