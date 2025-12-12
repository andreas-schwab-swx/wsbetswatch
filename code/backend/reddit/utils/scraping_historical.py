# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Historical post collection utilities for Reddit scraping.

Provides functions to collect post IDs from multiple Reddit sources
and keep them in memory for processing.
"""
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from reddit.config import RedditScraperConfig

logger = logging.getLogger('reddit')

# Collection strategies: (mode, time_filter, description)
COLLECTION_STRATEGIES = [
    ('hot', None, 'Currently trending posts'),
    ('rising', None, 'Rising posts'),
    ('top', 'year', 'Top posts of the year'),
    ('top', 'month', 'Top posts of the month'),
    ('top', 'week', 'Top posts of the week'),
    ('top', 'all', 'Top posts of all time'),
    ('controversial', 'year', 'Controversial posts of the year'),
    ('controversial', 'month', 'Controversial posts of the month'),
    ('controversial', 'week', 'Controversial posts of the week'),
    ('controversial', 'all', 'Controversial posts of all time'),
]


def collect_historical_posts(subreddit, post_limit=1000):
    """
    Collect post IDs from all configured sources.

    Posts are kept in memory (not stored in database) for immediate processing.
    Deduplicates across all collection sources.

    Args:
        subreddit: PRAW subreddit instance
        post_limit: Maximum posts to collect per source

    Returns:
        tuple: (posts_list, stats_dict) where:
            - posts_list: List of post dicts with reddit_id, created_utc, score, title
            - stats_dict: Dictionary with collection statistics
    """
    collected_posts = []
    seen_ids = set()
    stats = {
        'total_collected': 0,
        'total_duplicates': 0,
        'total_skipped': 0,
        'total_skipped_old': 0,
    }

    logger.info('Collecting post IDs from all sources...')

    for mode, time_filter, description in COLLECTION_STRATEGIES:
        logger.info(f'\nCollecting: {description}')
        logger.info('-' * 80)

        posts, duplicates, skipped, skipped_old = collect_from_source(
            subreddit, mode, time_filter, post_limit, seen_ids
        )

        collected_posts.extend(posts)
        seen_ids.update(p['reddit_id'] for p in posts)

        stats['total_collected'] += len(posts)
        stats['total_duplicates'] += duplicates
        stats['total_skipped'] += skipped
        stats['total_skipped_old'] += skipped_old

        logger.info(f'  Result: {len(posts)} new, {duplicates} duplicates, {skipped} skipped')

    logger.info('=' * 80)
    logger.info(f'Total collected (unique): {stats["total_collected"]}')
    logger.info(f'Total duplicates: {stats["total_duplicates"]}')
    logger.info(f'Total skipped (low score): {stats["total_skipped"]}')
    logger.info(f'Total skipped (old): {stats["total_skipped_old"]}')

    return collected_posts, stats


def collect_from_source(subreddit, mode, time_filter, limit, seen_ids):
    """
    Collect post IDs from a specific Reddit source.

    Args:
        subreddit: PRAW subreddit instance
        mode: Collection mode (hot, top, controversial, etc.)
        time_filter: Time filter for top/controversial (year, month, etc.)
        limit: Maximum posts to collect
        seen_ids: Set of already collected post IDs to detect duplicates

    Returns:
        tuple: (posts_list, duplicates, skipped, skipped_old)
    """
    posts_list = []
    duplicates = 0
    skipped = 0
    skipped_old = 0

    # Calculate cutoff date (only posts from HISTORICAL_TIME_WINDOW_DAYS)
    now = datetime.now(dt_timezone.utc)
    cutoff_date = now - timedelta(days=RedditScraperConfig.HISTORICAL_TIME_WINDOW_DAYS)

    try:
        # Get posts based on mode
        if mode == 'hot':
            posts = subreddit.hot(limit=limit)
        elif mode == 'rising':
            posts = subreddit.rising(limit=limit)
        elif mode == 'top':
            posts = subreddit.top(time_filter=time_filter, limit=limit)
        elif mode == 'controversial':
            posts = subreddit.controversial(time_filter=time_filter, limit=limit)
        else:
            logger.warning(f'Unknown mode: {mode}')
            return [], 0, 0, 0

        # Collect post IDs
        for post in posts:
            post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

            # Skip posts older than HISTORICAL_TIME_WINDOW_DAYS
            if post_time < cutoff_date:
                skipped_old += 1
                continue

            # Skip posts with low score
            if post.score < RedditScraperConfig.MIN_SCORE:
                skipped += 1
                continue

            # Check for duplicates (already collected in this run)
            if post.id in seen_ids:
                duplicates += 1
                continue

            # Add post to list
            posts_list.append({
                'reddit_id': post.id,
                'created_utc': post_time,
                'score': post.score,
                'title': post.title[:500]
            })

    except Exception as e:
        logger.error(f'Error collecting from {mode} ({time_filter}): {e}')

    if skipped_old > 0:
        logger.info(f'  Skipped {skipped_old} posts older than {RedditScraperConfig.HISTORICAL_TIME_WINDOW_DAYS} days')

    return posts_list, duplicates, skipped, skipped_old
