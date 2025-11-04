"""
Reddit scraper configuration.

This module contains all configuration constants for Reddit scraping
operations, including rate limits, thresholds, and time windows.
"""


class RedditScraperConfig:
    """
    Central configuration for Reddit scraping operations.

    Post Lifecycle:
    ---------------
    1. NEW POSTS (not in DB):
       - Fetch posts from last TIME_WINDOW_HOURS (72h = 3 days)
       - Post must reach activity thresholds within TIME_WINDOW_HOURS (72h)
       - Activity calculated: score/comments since creation
       - Thresholds: MIN_SCORE=5/h, MIN_COMMENTS=3/h, TICKER_THRESHOLD=2 total
       - If thresholds met: Save post + create synthetic hourly snapshots
       - If thresholds not met after 72h: Ignore post

    2. EXISTING POSTS (in DB):
       - Track posts up to TRACKING_WINDOW_HOURS (168h = 7 days) old
       - Create hourly snapshots when activity detected
       - Activity calculated over last SMOOTHING_WINDOW_HOURS (12h)
       - Continue tracking while MIN_SCORE and MIN_COMMENTS thresholds are met

    3. ACTIVITY CALCULATION:
       - New posts: Total score/comments divided by hours since creation
       - Existing posts: Score/comments delta over last SMOOTHING_WINDOW_HOURS
       - SMOOTHING_WINDOW_HOURS reduces short-term fluctuations (day/night cycles)
    """

    # Time windows
    TIME_WINDOW_HOURS = 72      # Fetch posts from last N hours (3 days)
    TRACKING_WINDOW_HOURS = 168 # Maximum age to track existing posts (7 days)
    SMOOTHING_WINDOW_HOURS = 12 # Calculate activity over this period (smoothing)

    # Activity thresholds (per hour)
    MIN_SCORE = 5               # Minimum score per hour
    MIN_COMMENTS = 3            # Minimum comments per hour

    # Ticker filter (total over post lifetime)
    TICKER_THRESHOLD = 2        # Minimum mentions in post + comments (total)

    # Rate limiting
    RATE_LIMIT_PAUSE = 90  # Pause in seconds after batch (90s for 600 req/10min limit)
    BATCH_SIZE = 100  # Process N posts before pause

    # Historical scraping
    HISTORICAL_TIME_WINDOW_DAYS = 365  # Time window for historical data collection