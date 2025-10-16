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

    # Post selection filters
    MIN_SCORE = 10  # Minimum upvotes for post to be analyzed per day
    TIME_WINDOW_DAYS = 3  # Fetch posts from last N days (always tracked, no activity check needed)

    # Ticker recognition filters
    TICKER_THRESHOLD = 2  # Minimum mentions required to track ticker

    # Activity-based tracking (for posts older than TIME_WINDOW_DAYS)
    TRACKING_WINDOW_DAYS = 7  # Maximum days to track a post
    MIN_DAILY_COMMENTS = 10  # Minimum new comments/day to continue tracking posts >TIME_WINDOW_DAYS old

    # Rate limiting
    RATE_LIMIT_PAUSE = 90  # Pause in seconds after batch (90s for 600 req/10min limit)
    BATCH_SIZE = 100  # Process N posts before pause

    # Historical scraping
    HISTORICAL_TIME_WINDOW_DAYS = 365  # Time window for historical data collection

    # Ticker filtering configuration
    MIN_TICKER_LENGTH = 2
    TICKER_BLACKLIST = {
        'BE', 'GO', 'IT', 'OR', 'SO', 'NO', 'UP', 'FOR', 'BY', 'AS', 'HE', 'AM', 'AN', 'DD', 'OP', 'ALL', 'YOU', 'TV', 'PM', 'HAS',
        'ARE', 'PUMP', 'EOD', 'DAY', 'WTF', 'HIT'
    }