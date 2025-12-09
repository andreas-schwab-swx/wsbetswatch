# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Virtual snapshot utilities for Reddit posts.

Provides functions to calculate hourly distributions and determine whether to create
real or synthetic snapshots based on post age.
"""
import logging
from datetime import timedelta
from reddit.config import RedditScraperConfig
from reddit.utils.save_models import save_post_snapshot, save_ticker_mention_snapshot
from reddit.utils.datetime_helpers import get_full_hour, get_next_full_hour, timestamp_to_utc_datetime


logger = logging.getLogger('reddit')


def calculate_comment_distribution(from_datetime, to_datetime, comments_by_id):
    """
    Calculate comment distribution per hour based on comment timestamps.

    Comments are grouped by the hour they were posted in (rounded down to full hour),
    and distribution is calculated as percentage per hour.

    Args:
        from_datetime: Start datetime (timezone-aware, rounded to hour)
        to_datetime: End datetime (timezone-aware, rounded to hour)
        comments_by_id: Dict of {reddit_id: comment_data} from get_comments_data()

    Returns:
        tuple: (distribution, ignored_comments) where:
            - distribution: List of tuples (hour_timestamp, percentage) for hours with >= MIN_COMMENTS
            - ignored_comments: Number of comments outside the time range
    """
    if not comments_by_id:
        return [], 0

    # Start hour is first hour after from_datetime (rounded up to next full hour)
    start_hour = get_next_full_hour(from_datetime)
    # End hour is to_datetime rounded down to full hour (exclude current incomplete hour)
    end_hour = get_full_hour(to_datetime)

    # Count comments in range
    comments_in_range = 0
    for comment in comments_by_id.values():
        comment_hour = get_full_hour(comment['created_utc'])
        if start_hour <= comment_hour < end_hour:
            comments_in_range += 1

    if comments_in_range == 0:
        return [], len(comments_by_id)

    # Count comments for each hour, keeping track of hours with >= MIN_COMMENTS
    valid_hours = []
    hour_pointer = start_hour

    while hour_pointer < end_hour:
        counter = 0
        for comment in comments_by_id.values():
            comment_hour = get_full_hour(comment['created_utc'])
            if comment_hour == hour_pointer:
                counter += 1

        # Only include hours with at least MIN_COMMENTS
        if counter >= RedditScraperConfig.MIN_COMMENTS:
            valid_hours.append((hour_pointer, counter))

        hour_pointer += timedelta(hours=1)

    # Calculate ignored comments (outside time range + below threshold)
    total_valid_comments = sum(count for _, count in valid_hours)
    ignored_comments = len(comments_by_id) - total_valid_comments

    # No valid hours after filtering
    if not valid_hours:
        return [], ignored_comments

    # Calculate distribution as list of (hour_timestamp, percentage) tuples
    distribution = [(hour, count / total_valid_comments) for hour, count in valid_hours]

    return distribution, ignored_comments


def create_post_snapshots(now, praw_post, comments_by_id, from_datetime=None):
    """
    Calculate synthetic snapshot data for a post (without saving to database).

    This function calculates the snapshot data structure that can be validated
    before committing to the database.

    Args:
        now: Current datetime (timezone-aware)
        praw_post: Reddit post object from PRAW
        comments_by_id: Dict of {reddit_id: comment_data} from get_comments_data()
        from_datetime: Optional starting datetime (defaults to post.created_utc)

    Returns:
        tuple: (snapshot_list, distribution, ignored_comments) where:
            - snapshot_list: List of tuples (snapshot_datetime, score, comments, upvote_ratio)
            - distribution: List of hourly percentages
            - ignored_comments: Number of comments outside time range
    """
    # Round to current full hour for consistent snapshot calculation
    current_hour = get_full_hour(now)

    # Use post creation time if no from_datetime specified
    if from_datetime is None:
        from_datetime = timestamp_to_utc_datetime(praw_post.created_utc)

    # Calculate comment distribution across hours
    distribution, ignored_comments = calculate_comment_distribution(from_datetime, current_hour, comments_by_id)

    if not distribution:
        # No distribution - criteria not met
        return [], [], ignored_comments

    # Build snapshot data list using actual hour timestamps from distribution
    snapshot_list = []
    cumulative_percentage = 0.0

    for hour_timestamp, hourly_percentage in distribution:
        cumulative_percentage += hourly_percentage

        # Distribute metrics proportionally based on cumulative percentage
        estimated_score = int(praw_post.score * cumulative_percentage)
        estimated_comments = int(praw_post.num_comments * cumulative_percentage)

        snapshot_list.append((
            hour_timestamp,
            estimated_score,
            estimated_comments,
            praw_post.upvote_ratio
        ))

    return snapshot_list, distribution, ignored_comments


def save_post_snapshots(scrape_run, reddit_post, snapshot_list, comments_by_id=None):
    """
    Save post snapshots to database from pre-calculated data.

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        snapshot_list: List of tuples (snapshot_datetime, score, comments, upvote_ratio)
        comments_by_id: Optional dict of {reddit_id: comment_data} for performance (avoids DB queries)

    Returns:
        int: Number of snapshots saved
    """
    snapshots_saved = 0

    for snapshot_datetime, score, num_comments, upvote_ratio in snapshot_list:
        # Create a mock object with snapshot values
        class SyntheticPost:
            def __init__(self, score, num_comments, upvote_ratio):
                self.score = score
                self.num_comments = num_comments
                self.upvote_ratio = upvote_ratio

        synthetic_post = SyntheticPost(score, num_comments, upvote_ratio)
        save_post_snapshot(scrape_run, reddit_post, snapshot_datetime, synthetic_post, is_synthetic=True, preloaded_comments=comments_by_id)
        snapshots_saved += 1

    return snapshots_saved


def create_ticker_mention_snapshots(now, praw_post, ticker_post_mentions, ticker_comments_mentions, comments_by_id, from_datetime=None):
    """
    Calculate synthetic ticker mention snapshot data (without saving to database).

    This function calculates the ticker snapshot data structure that can be validated
    before committing to the database.

    Args:
        now: Current datetime (timezone-aware)
        praw_post: Reddit post object from PRAW
        ticker_post_mentions: Dict of {ticker_symbol: count} for post mentions
        ticker_comments_mentions: Dict of {ticker_symbol: count} for comment mentions
        comments_by_id: Dict of {reddit_id: comment_data} from get_comments_data()
        from_datetime: Optional starting datetime (defaults to post.created_utc)

    Returns:
        List of tuples (snapshot_datetime, post_mentions_dict, comment_mentions_dict) or empty list
    """
    # Round to current full hour for consistent snapshot calculation
    current_hour = get_full_hour(now)

    # Use post creation time if no from_datetime specified
    if from_datetime is None:
        from_datetime = timestamp_to_utc_datetime(praw_post.created_utc)

    # Calculate comment distribution across hours
    distribution, ignored_comments = calculate_comment_distribution(from_datetime, current_hour, comments_by_id)

    if not distribution:
        # No comments or no distribution - criteria not met
        return []

    # Build ticker snapshot data list using actual hour timestamps from distribution
    ticker_snapshot_list = []
    cumulative_percentage = 0.0

    for hour_timestamp, hourly_percentage in distribution:
        cumulative_percentage += hourly_percentage

        # Distribute ticker mention counts proportionally based on cumulative percentage
        # Post mentions are constant (appear in post title/content)
        # Comment mentions increase based on comment distribution
        synthetic_ticker_post_mentions = ticker_post_mentions.copy()
        synthetic_ticker_comments_mentions = {
            ticker: int(count * cumulative_percentage)
            for ticker, count in ticker_comments_mentions.items()
        }

        ticker_snapshot_list.append((
            hour_timestamp,
            synthetic_ticker_post_mentions,
            synthetic_ticker_comments_mentions
        ))

    return ticker_snapshot_list


def save_ticker_mention_snapshots(scrape_run, reddit_post, ticker_snapshot_list, comments_by_id=None):
    """
    Save ticker mention snapshots to database from pre-calculated data.

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        ticker_snapshot_list: List of tuples (snapshot_datetime, post_mentions_dict, comment_mentions_dict)
        comments_by_id: Optional dict of {reddit_id: comment_data} for performance (avoids DB queries)

    Returns:
        int: Number of snapshots saved
    """
    snapshots_saved = 0

    for snapshot_datetime, post_mentions, comment_mentions in ticker_snapshot_list:
        save_ticker_mention_snapshot(
            scrape_run,
            reddit_post,
            snapshot_datetime,
            post_mentions,
            comment_mentions,
            is_synthetic=True,
            preloaded_comments=comments_by_id
        )
        snapshots_saved += 1

    return snapshots_saved
