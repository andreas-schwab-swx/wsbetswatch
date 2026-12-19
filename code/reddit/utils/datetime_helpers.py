# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Datetime utility functions for Reddit scraping.

Provides reusable datetime manipulation functions.
"""
from datetime import datetime, timedelta, timezone as dt_timezone


def get_full_hour(dt):
    """
    Round datetime down to the current full hour.

    Args:
        dt: Datetime to round (timezone-aware)

    Returns:
        Datetime rounded down to full hour (e.g., 12:30 -> 12:00)
    """
    return dt.replace(minute=0, second=0, microsecond=0)


def get_next_full_hour(dt):
    """
    Round datetime up to the next full hour.

    Args:
        dt: Datetime to round (timezone-aware)

    Returns:
        Datetime rounded up to next full hour (e.g., 12:30 -> 13:00)
    """
    return get_full_hour(dt) + timedelta(hours=1)


def timestamp_to_utc_datetime(timestamp):
    """
    Convert Unix timestamp to UTC datetime.

    Args:
        timestamp: Unix timestamp (seconds since epoch)

    Returns:
        Timezone-aware datetime in UTC
    """
    return datetime.fromtimestamp(timestamp, tz=dt_timezone.utc)
