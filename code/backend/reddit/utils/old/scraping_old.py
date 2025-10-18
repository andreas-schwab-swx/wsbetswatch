# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Common utility functions for Reddit scraping commands.

Provides reusable functions for Reddit API initialization, scrape run management,
and post saving that are shared across multiple scraping commands.
"""
import logging
import re
import praw
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.conf import settings
from django.utils import timezone
from reddit.models import ScrapeRun, RedditPost, RedditComment, DailyTickerAggregate

logger = logging.getLogger('reddit')


def refresh_ticker_aggregates():
    """
    Refresh the materialized view for daily ticker aggregates.

    This updates the aggregated statistics after scraping is complete.
    """

    try:
        DailyTickerAggregate.refresh()
        logger.info('Refreshed daily ticker aggregate view')
    except Exception as e:
        logger.error(f'Failed to refresh daily ticker aggregates: {e}')







def get_scrape_day(comment_time):
    """
    Calculate the scrape day for a given comment timestamp.

    Scrape day boundary is at 9:00 AM:
    - Comments before 9:00 AM belong to the current calendar day
    - Comments at/after 9:00 AM belong to the next calendar day

    Example:
        - Oct 13 08:00 → Scrape Day = Oct 13
        - Oct 13 09:00 → Scrape Day = Oct 14
        - Oct 13 23:00 → Scrape Day = Oct 14

    Args:
        comment_time: datetime object with timezone

    Returns:
        date: The scrape day this comment belongs to
    """
    if comment_time.hour < 9:
        return comment_time.date()
    else:
        return comment_time.date() + timedelta(days=1)


def group_comments_by_scrape_day(comments):
    """
    Group comments by scrape day (9:00 AM boundary).

    The scrape day is the date when the scrape runs (at 9:00 AM).
    All comments from previous 9:00 AM until current 9:00 AM belong to current scrape day.

    Args:
        comments: List of Reddit comment objects with created_utc

    Returns:
        dict: Mapping of scrape_day (date) -> list of comment objects
    """
    comments_by_date = {}

    for comment in comments:
        try:
            comment_time = datetime.fromtimestamp(comment.created_utc, tz=dt_timezone.utc)
            scrape_day = get_scrape_day(comment_time)

            if scrape_day not in comments_by_date:
                comments_by_date[scrape_day] = []
            comments_by_date[scrape_day].append(comment)
        except (AttributeError, OSError):
            # Skip comments with invalid timestamps
            continue

    return comments_by_date



def process_post(post, scrape_run, synthetic=False,
                find_ticker_mentions_func=None, create_post_snapshot_func=None,
                create_ticker_snapshot_func=None, mention_threshold=2):
    """
    Unified post processing function for both daily and historical scraping.

    This function handles all post processing:
    - Saves post to database
    - Fetches and saves comments
    - Creates post snapshots (real or synthetic)
    - Creates ticker mention snapshots

    Used by:
    - reddit_scrape.py: process_new_post() → synthetic=False
    - reddit_scrape.py: process_late_discovery_post() → synthetic=True
    - reddit_scrape_historical.py: process_historical_post() → synthetic=True

    Args:
        post: Reddit post object from PRAW
        scrape_run: ScrapeRun instance
        synthetic: If True, generates synthetic historical snapshots (default: False)
        find_ticker_mentions_func: Function to find ticker mentions in text
        create_post_snapshot_func: Function to create single-day post snapshot (for synthetic=False)
        create_ticker_snapshot_func: Function to create ticker mention snapshots
        mention_threshold: Minimum total mentions to create snapshot (default: 2)

    Returns:
        int: Number of post snapshots created
    """
    # 1. Save post to database (SAME for all modes)
    reddit_post = save_post(post, scrape_run)

    # 2. Fetch all comments (SAME for all modes)
    logger.debug(f'Fetching comments for post {post.id}...')
    post.comments.replace_more(limit=0)
    all_comments = post.comments.list()
    logger.debug(f'Found {len(all_comments)} comments for post {post.id}')

    # 3. Save comments to database
    saved_comments = save_comments(reddit_post, all_comments, scrape_run)
    logger.debug(f'Saved {saved_comments} comments for post {post.id}')

    if not synthetic:
        # DAILY SCRAPE MODE: Real snapshot for today only

        # Create post snapshot for today
        if create_post_snapshot_func:
            create_post_snapshot_func(reddit_post, post, scrape_run)

        # Analyze ticker mentions in post + all comments
        if find_ticker_mentions_func and create_ticker_snapshot_func:
            analyze_ticker_mentions(
                reddit_post, post, scrape_run,
                find_ticker_mentions_func, create_ticker_snapshot_func,
                mention_threshold
            )

        return 1  # One snapshot created

    else:
        # HISTORICAL/LATE DISCOVERY MODE: Synthetic snapshots for all days
        # Use SyntheticSnapshotGenerator for multi-day snapshots
        # generator = SyntheticSnapshotGenerator()
        # snapshots_created = generator.generate_snapshots_for_post(
        #     reddit_post, post, scrape_run
        #)
        snapshots_created = 0

        return snapshots_created
