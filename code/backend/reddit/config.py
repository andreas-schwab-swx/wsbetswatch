"""
Reddit scraper configuration.

This module contains all configuration constants for Reddit scraping
operations, including rate limits, thresholds, and time windows.
"""


class RedditScraperConfig:
    """
    Central configuration for Reddit scraping operations.

    All management commands should import and use these settings
    to ensure consistent behavior across the application.
    """

    # Timerange for a day
    DAY_START_HOUR = 9  # Daily aggregation starts at 9:00 UTC (market pre-opening)

    # New post selection filters
    TIME_WINDOW_DAYS = 3  # Fetch posts from last N days (always tracked, no activity check needed)
    MIN_SCORE = 1  # Minimum upvotes for post/hour to be analyzed
    MIN_COMMENTS = 0.5  # Minimum new comments/day to continue tracking posts >TIME_WINDOW_DAYS old
    TICKER_THRESHOLD = 2  # Minimum mentions required to track ticker

    # Activity-based tracking (for posts older than TIME_WINDOW_DAYS)
    TRACKING_WINDOW_DAYS = 7  # Maximum days to track a post

    # Rate limiting
    RATE_LIMIT_PAUSE = 90  # Pause in seconds after batch (90s for 600 req/10min limit)
    BATCH_SIZE = 100  # Process N posts before pause

    # Historical scraping
    HISTORICAL_TIME_WINDOW_DAYS = 365  # Time window for historical data collection