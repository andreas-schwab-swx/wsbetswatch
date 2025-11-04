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


logger = logging.getLogger('reddit')


def calculate_comment_distribution(comments_data, now, post_created_utc):
    """
    Calculate comment distribution per hour based on comment timestamps.

    Comments are grouped by the hour they were posted in (rounded down to full hour),
    and distribution is calculated as percentage per hour.

    Comments from the current incomplete hour are excluded from distribution.

    Args:
        comments_data: List of comment dictionaries from get_comments_data()
        now: Current datetime (timezone-aware)
        post_created_utc: Post creation datetime (timezone-aware)

    Returns:
        tuple: (distribution, ignored_comments) where:
            - distribution: List of percentages per hour (e.g., [0.4, 0.4, 0.2])
            - ignored_comments: Number of comments from current incomplete hour
    """
    if not comments_data:
        return [], 0

    # Round post creation UP to next full hour
    # Example: Post at 02:07 -> start_hour = 03:00 (first complete hour after post creation)
    # Example: Post at 02:00 -> start_hour = 03:00 (first complete hour after post creation)
    start_hour = post_created_utc.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

    # Current hour (rounded down)
    current_hour = now.replace(minute=0, second=0, microsecond=0)

    # End hour is the earlier of:
    # 1. Current hour (exclude incomplete hour)
    # 2. start_hour + TRACKING_WINDOW_HOURS
    window_end_hour = start_hour + timedelta(hours=RedditScraperConfig.TRACKING_WINDOW_HOURS)
    end_hour = min(current_hour, window_end_hour)

    # Calculate total comments (all comments including ignored ones)
    total_comments = len(comments_data)

    # Count comments for each hour
    comments_per_hour = []
    ignored_comments = 0
    hour_pointer = start_hour

    while hour_pointer <= end_hour:
        counter = 0
        for comment in comments_data:
            # Round comment time to full hour
            comment_hour = comment['created_utc'].replace(minute=0, second=0, microsecond=0)
            if comment_hour == hour_pointer:
                counter += 1

        # Add all hours to distribution (no minimum threshold)
        comments_per_hour.append(counter)

        hour_pointer += timedelta(hours=1)

    # Add remaining comments (beyond end_hour) to ignored
    counted_comments = sum(comments_per_hour) + ignored_comments
    ignored_comments += total_comments - counted_comments

    if total_comments == 0:
        return [], ignored_comments

    # Calculate distribution as percentages based on ALL comments
    distribution = [count / total_comments for count in comments_per_hour]

    # Remove trailing zeros (hours at the end with no activity)
    while distribution and distribution[-1] == 0.0:
        distribution.pop()

    return distribution, ignored_comments


def calculate_comment_distribution_incremental(last_snapshot_datetime, current_hour, comments_data):
    """
    Calculate comment distribution for missing hours between last snapshot and current scrape.

    Similar to calculate_comment_distribution, but only for the time period between
    last_snapshot_datetime and current_hour. Leading hours that don't meet criteria are included,
    trailing zeros are removed.

    Args:
        last_snapshot_datetime: Datetime of last snapshot (datetime object, rounded to hour)
        current_hour: Current scrape hour (datetime object, rounded to hour)
        comments_data: List of comment dictionaries from get_comments_data()

    Returns:
        tuple: (distribution, ignored_comments) where:
            - distribution: List of percentages per hour for missing period
            - ignored_comments: Number of comments that don't meet criteria
    """
    if not comments_data:
        return [], 0

    # Start hour is hour after last snapshot
    start_hour = last_snapshot_datetime + timedelta(hours=1)

    # Calculate total comments in this period
    counted_comments = 0
    total_comments = 0

    for comment in comments_data:
        comment_hour = comment['created_utc'].replace(minute=0, second=0, microsecond=0)
        if start_hour <= comment_hour <= current_hour:
            counted_comments += 1
        if start_hour <= comment_hour:
            total_comments += 1

    if counted_comments == 0:
        return [], 0

    # Count comments for each hour
    comments_per_hour = []
    hour_pointer = start_hour

    while hour_pointer <= current_hour:
        counter = 0
        for comment in comments_data:
            comment_hour = comment['created_utc'].replace(minute=0, second=0, microsecond=0)
            if comment_hour == hour_pointer:
                counter += 1

        # Add all hours to distribution (no minimum threshold)
        comments_per_hour.append(counter)

        hour_pointer += timedelta(hours=1)

    # Calculate ignored comments (all comments not in distribution)
    ignored_comments = total_comments - sum(comments_per_hour)

    # Calculate distribution as percentages based on total comments
    distribution = [count / total_comments for count in comments_per_hour]

    # Remove trailing zeros (hours at the end with no activity)
    while distribution and distribution[-1] == 0.0:
        distribution.pop()

    return distribution, ignored_comments


def create_post_snapshots(scrape_run, reddit_post, now, praw_post, comments_data):
    """
    Create synthetic snapshots for a post that spans multiple hours.

    This function distributes metrics across the hours between post creation
    and current scrape time, creating intermediate snapshots based on comment
    distribution patterns.

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        now: Current datetime (timezone-aware)
        praw_post: Reddit post object from PRAW
        comments_data: List of comment dictionaries from get_comments_data()

    Returns:
        int: Number of snapshots created
    """
    # Calculate comment distribution across hours
    distribution, _ = calculate_comment_distribution(comments_data, now, reddit_post.created_utc)

    if not distribution:
        # No distribution - criteria not met
        return 0

    # Start hour is post creation rounded UP to next full hour
    # Example: Post at 02:07 -> start_hour = 03:00 (first complete hour after post creation)
    start_hour = reddit_post.created_utc.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

    # Create snapshots for each hour based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for hour_index, hourly_percentage in enumerate(distribution):
        # Add hourly percentage to cumulative
        cumulative_percentage += hourly_percentage

        # Calculate snapshot datetime (each full hour)
        snapshot_datetime = start_hour + timedelta(hours=hour_index)

        # Distribute metrics proportionally based on cumulative percentage
        estimated_score = int(praw_post.score * cumulative_percentage)
        estimated_comments = int(praw_post.num_comments * cumulative_percentage)
        estimated_crossposts = int(praw_post.num_crossposts * cumulative_percentage)

        # Create a mock object with estimated values for this snapshot
        class SyntheticPost:
            def __init__(self, score, num_comments, num_crossposts, upvote_ratio):
                self.score = score
                self.num_comments = num_comments
                self.num_crossposts = num_crossposts
                self.upvote_ratio = upvote_ratio

        synthetic_post = SyntheticPost(
            estimated_score,
            estimated_comments,
            estimated_crossposts,
            praw_post.upvote_ratio
        )

        save_post_snapshot(scrape_run, reddit_post, snapshot_datetime, synthetic_post, is_synthetic=True)
        snapshots_created += 1

    return snapshots_created


def create_post_snapshots_incremental(scrape_run, reddit_post, last_snapshot_datetime, current_hour, praw_post, comments_data):
    """
    Create synthetic snapshots for missing hours between last snapshot and current scrape.

    This function distributes metrics across the hours between the last snapshot
    and current scrape time, creating intermediate snapshots based on comment
    distribution patterns for the incremental period.

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        last_snapshot_datetime: Datetime of last snapshot (datetime object, rounded to hour)
        current_hour: Current scrape hour (datetime object, rounded to hour)
        praw_post: Reddit post object from PRAW
        comments_data: List of comment dictionaries from get_comments_data()

    Returns:
        tuple: (snapshots_created, distribution, ignored_comments) where:
            - snapshots_created: Number of snapshots created
            - distribution: List of percentages per hour
            - ignored_comments: Number of comments that don't meet criteria
    """
    # Calculate comment distribution for incremental period
    distribution, ignored_comments = calculate_comment_distribution_incremental(last_snapshot_datetime, current_hour, comments_data)

    if not distribution:
        # No distribution - criteria not met
        return 0, [], ignored_comments

    # Start hour is hour after last snapshot
    start_hour = last_snapshot_datetime + timedelta(hours=1)

    # Create snapshots for each hour based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for hour_index, hourly_percentage in enumerate(distribution):
        # Add hourly percentage to cumulative
        cumulative_percentage += hourly_percentage

        # Calculate snapshot datetime (each full hour)
        snapshot_datetime = start_hour + timedelta(hours=hour_index)

        # Distribute metrics proportionally based on cumulative percentage
        estimated_score = int(praw_post.score * cumulative_percentage)
        estimated_comments = int(praw_post.num_comments * cumulative_percentage)
        estimated_crossposts = int(praw_post.num_crossposts * cumulative_percentage)

        # Create a mock object with estimated values for this snapshot
        class SyntheticPost:
            def __init__(self, score, num_comments, num_crossposts, upvote_ratio):
                self.score = score
                self.num_comments = num_comments
                self.num_crossposts = num_crossposts
                self.upvote_ratio = upvote_ratio

        synthetic_post = SyntheticPost(
            estimated_score,
            estimated_comments,
            estimated_crossposts,
            praw_post.upvote_ratio
        )

        save_post_snapshot(scrape_run, reddit_post, snapshot_datetime, synthetic_post, is_synthetic=True)
        snapshots_created += 1

    return snapshots_created, distribution, ignored_comments


def create_ticker_mention_snapshots(scrape_run, reddit_post, now, ticker_post_mentions, ticker_comments_mentions, comments_data):
    """
    Create synthetic ticker mention snapshots for a post that spans multiple hours.

    This function distributes ticker mention metrics across the hours between post creation
    and current scrape time, creating intermediate snapshots based on comment distribution.

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        now: Current datetime (timezone-aware)
        ticker_post_mentions: Dict of {ticker_symbol: count} for post mentions
        ticker_comments_mentions: Dict of {ticker_symbol: count} for comment mentions
        comments_data: List of comment dictionaries from get_comments_data()

    Returns:
        int: Number of snapshots created
    """
    # Calculate comment distribution across hours
    distribution, _ = calculate_comment_distribution(comments_data, now, reddit_post.created_utc)

    if not distribution:
        # No comments or no distribution - criteria not met
        return 0

    # Start hour is post creation rounded UP to next full hour
    # Example: Post at 02:07 -> start_hour = 03:00 (first complete hour after post creation)
    start_hour = reddit_post.created_utc.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

    # Create snapshots for each hour based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for hour_index, hourly_percentage in enumerate(distribution):
        # Add hourly percentage to cumulative
        cumulative_percentage += hourly_percentage

        # Calculate snapshot datetime (each full hour)
        snapshot_datetime = start_hour + timedelta(hours=hour_index)

        # Distribute ticker mention counts proportionally based on cumulative percentage
        # Post mentions are constant (appear in post title/content)
        # Comment mentions increase based on comment distribution
        synthetic_ticker_post_mentions = ticker_post_mentions.copy()
        synthetic_ticker_comments_mentions = {
            ticker: int(count * cumulative_percentage)
            for ticker, count in ticker_comments_mentions.items()
        }

        save_ticker_mention_snapshot(
            scrape_run,
            reddit_post,
            snapshot_datetime,
            synthetic_ticker_post_mentions,
            synthetic_ticker_comments_mentions,
            is_synthetic=True
        )
        snapshots_created += 1

    return snapshots_created


def create_ticker_mention_snapshots_incremental(scrape_run, reddit_post, last_snapshot_datetime, current_hour, ticker_post_mentions, ticker_comments_mentions, comments_data):
    """
    Create synthetic ticker mention snapshots for missing hours between last snapshot and current scrape.

    This function distributes ticker mention metrics across the hours between the last snapshot
    and current scrape time, creating intermediate snapshots based on comment distribution
    patterns for the incremental period.

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        last_snapshot_datetime: Datetime of last snapshot (datetime object, rounded to hour)
        current_hour: Current scrape hour (datetime object, rounded to hour)
        ticker_post_mentions: Dict of {ticker_symbol: count} for post mentions
        ticker_comments_mentions: Dict of {ticker_symbol: count} for comment mentions
        comments_data: List of comment dictionaries from get_comments_data()

    Returns:
        int: Number of snapshots created
    """
    # Calculate comment distribution for incremental period
    distribution, ignored_comments = calculate_comment_distribution_incremental(last_snapshot_datetime, current_hour, comments_data)

    if not distribution:
        # No distribution - criteria not met
        return 0

    # Start hour is hour after last snapshot
    start_hour = last_snapshot_datetime + timedelta(hours=1)

    # Create snapshots for each hour based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for hour_index, hourly_percentage in enumerate(distribution):
        # Add hourly percentage to cumulative
        cumulative_percentage += hourly_percentage

        # Calculate snapshot datetime (each full hour)
        snapshot_datetime = start_hour + timedelta(hours=hour_index)

        # Distribute ticker mention counts proportionally based on cumulative percentage
        # Post mentions are constant (appear in post title/content)
        # Comment mentions increase based on comment distribution
        synthetic_ticker_post_mentions = ticker_post_mentions.copy()
        synthetic_ticker_comments_mentions = {
            ticker: int(count * cumulative_percentage)
            for ticker, count in ticker_comments_mentions.items()
        }

        save_ticker_mention_snapshot(
            scrape_run,
            reddit_post,
            snapshot_datetime,
            synthetic_ticker_post_mentions,
            synthetic_ticker_comments_mentions,
            is_synthetic=True
        )
        snapshots_created += 1

    return snapshots_created
