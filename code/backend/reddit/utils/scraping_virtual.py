# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Virtual snapshot utilities for Reddit posts.

Provides functions to calculate trading days and determine whether to create
real or synthetic snapshots based on post age.
"""
import logging
from datetime import timedelta
from django.utils import timezone
from reddit.config import RedditScraperConfig
from reddit.utils.save_models import save_post_snapshot, save_ticker_mention_snapshot


logger = logging.getLogger('reddit')

# Trading day configuration
DAY_START_HOUR = RedditScraperConfig.DAY_START_HOUR


def calculate_comment_distribution(comments_data, now):
    """
    Calculate comment distribution per trading day based on comment timestamps.

    A trading day starts at DAY_START_HOUR (UTC). Comments are grouped by the trading
    day they were posted in, and distribution is calculated as percentage per day.

    Comments from the current incomplete trading day are excluded from distribution
    but counted separately.

    Args:
        comments_data: List of comment dictionaries from get_comments_data()
        now: Current datetime (timezone-aware)

    Returns:
        tuple: (distribution, ignored_comments) where:
            - distribution: List of percentages per day (e.g., [0.4, 0.4, 0.2])
            - ignored_comments: Number of comments from current incomplete trading day
    """
    if not comments_data:
        return [], 0

    # Calculate shift hours and dates
    shift_hours = 24 - DAY_START_HOUR

    # Find earliest comment date (shifted)
    start_date = min((comment['created_utc'] + timedelta(hours=shift_hours)).date()
                     for comment in comments_data)

    # End date is the earlier of:
    # 1. Tomorrow (today + 1)
    # 2. start_date + TRACKING_WINDOW_DAYS
    max_end_date = now.date() + timedelta(days=1)
    window_end_date = start_date + timedelta(days=RedditScraperConfig.TRACKING_WINDOW_DAYS)
    end_date = min(max_end_date, window_end_date)

    # Calculate minimum comments per day threshold
    min_comments_per_day = int(RedditScraperConfig.MIN_COMMENTS * 24)  # 0.5 * 24 = 12

    # Calculate total comments (all comments including ignored ones)
    total_comments = len(comments_data)

    # Count comments for each day
    comments_per_day = []
    ignored_comments = 0
    current_date = start_date

    while current_date < end_date:
        counter = 0
        for comment in comments_data:
            shifted_date = (comment['created_utc'] + timedelta(hours=shift_hours)).date()
            if shifted_date == current_date:
                counter += 1

        # Days with insufficient activity get 0 in distribution
        if counter >= min_comments_per_day:
            comments_per_day.append(counter)
        else:
            # Day stays in distribution with 0, but comments are ignored
            comments_per_day.append(0)
            ignored_comments += counter

        current_date += timedelta(days=1)

    # Add remaining comments (beyond end_date) to ignored
    counted_comments = sum(comments_per_day) + ignored_comments
    ignored_comments += total_comments - counted_comments

    if total_comments == 0:
        return [], ignored_comments

    # Calculate distribution as percentages based on ALL comments
    distribution = [count / total_comments for count in comments_per_day]

    # Remove trailing zeros (days at the end with no activity)
    while distribution and distribution[-1] == 0.0:
        distribution.pop()

    # Log the distribution for debugging
    #logger.info(f'Comment distribution over {len(distribution)} days: {[f"{d:.2%}" for d in distribution]} (total: {total_comments} comments, ignored: {ignored_comments})')

    return distribution, ignored_comments


def calculate_comment_distribution_incremental(last_snapshot_date, scrape_day, comments_data):
    """
    Calculate comment distribution for missing days between last snapshot and current scrape.

    Similar to calculate_comment_distribution, but only for the time period between
    last_snapshot_date and scrape_day. Leading days that don't meet criteria are included,
    trailing zeros are removed.

    Args:
        last_snapshot_date: Date of last snapshot (date object)
        scrape_day: Current scrape day (date object)
        comments_data: List of comment dictionaries from get_comments_data()

    Returns:
        tuple: (distribution, ignored_comments) where:
            - distribution: List of percentages per day for missing period
            - ignored_comments: Number of comments that don't meet criteria
    """
    if not comments_data:
        return [], 0

    # Calculate shift hours
    shift_hours = 24 - DAY_START_HOUR

    # Start date is day after last snapshot
    start_date = last_snapshot_date + timedelta(days=1)

    # Calculate minimum comments per day threshold
    min_comments_per_day = int(RedditScraperConfig.MIN_COMMENTS * 24)  # 0.5 * 24 = 12

    # Calculate total comments in this period
    counted_comments = 0
    total_comments = 0

    for comment in comments_data:
        shifted_date = (comment['created_utc'] + timedelta(hours=shift_hours)).date()
        if start_date <= shifted_date <= scrape_day:
            counted_comments += 1
        if start_date <= shifted_date:
            total_comments += 1

    if counted_comments == 0:
        return [], 0

    # Count comments for each day
    comments_per_day = []
    current_date = start_date

    while current_date <= scrape_day:
        counter = 0
        for comment in comments_data:
            shifted_date = (comment['created_utc'] + timedelta(hours=shift_hours)).date()
            if shifted_date == current_date:
                counter += 1

        # Days with insufficient activity get 0 in distribution
        if counter >= min_comments_per_day:
            comments_per_day.append(counter)
        else:
            # Leading days with low activity are kept, but comments ignored
            comments_per_day.append(0)

        current_date += timedelta(days=1)

    # Calculate ignored comments (all comments not in distribution)
    ignored_comments = total_comments - sum(comments_per_day)

    # Calculate distribution as percentages based on total comments
    distribution = [count / total_comments for count in comments_per_day]

    # Remove trailing zeros (days at the end with no activity)
    while distribution and distribution[-1] == 0.0:
        distribution.pop()

    return distribution, ignored_comments


def create_virtual_post_snapshots(praw_post, reddit_post, now, comments_data, scrape_run):
    """
    Create synthetic snapshots for a post that spans multiple days.

    This function distributes metrics across the days between post creation
    and current scrape time, creating intermediate snapshots based on comment
    distribution patterns.

    Args:
        praw_post: Reddit post object from PRAW
        reddit_post: RedditPost model instance
        now: Current datetime (timezone-aware)
        comments_data: List of comment dictionaries from get_comments_data()
        scrape_run: ScrapeRun instance

    Returns:
        int: Number of snapshots created
    """
    # Calculate comment distribution across trading days
    distribution, _ = calculate_comment_distribution(comments_data, now)

    if not distribution:
        # No distribution - criteria not met
        return 0

    # Determine start date by shifting posting time
    shift_hours = 24 - DAY_START_HOUR
    start_date = (reddit_post.created_utc + timedelta(hours=shift_hours)).date()

    # Create snapshots for each day based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for day_index, daily_percentage in enumerate(distribution):
        # Add daily percentage to cumulative
        cumulative_percentage += daily_percentage

        # Calculate snapshot datetime (at DAY_START_HOUR)
        snapshot_date = start_date + timedelta(days=day_index)
        snapshot_datetime = timezone.make_aware(
            timezone.datetime(snapshot_date.year, snapshot_date.month, snapshot_date.day, DAY_START_HOUR)
        )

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

        save_post_snapshot(scrape_run, reddit_post, synthetic_post, snapshot_datetime, is_synthetic=True)
        snapshots_created += 1

    #logger.info(f'Created {snapshots_created} synthetic snapshots for post {reddit_post.reddit_id}')
    
    return snapshots_created


def create_virtual_post_snapshots_incremental(praw_post, reddit_post, last_snapshot_date, scrape_day, comments_data, scrape_run):
    """
    Create synthetic snapshots for missing days between last snapshot and current scrape.

    This function distributes metrics across the days between the last snapshot
    and current scrape time, creating intermediate snapshots based on comment
    distribution patterns for the incremental period.

    Args:
        praw_post: Reddit post object from PRAW
        reddit_post: RedditPost model instance
        last_snapshot_date: Date of last snapshot (date object)
        scrape_day: Current scrape day (date object)
        comments_data: List of comment dictionaries from get_comments_data()
        scrape_run: ScrapeRun instance

    Returns:
        tuple: (snapshots_created, distribution, ignored_comments) where:
            - snapshots_created: Number of snapshots created
            - distribution: List of percentages per day
            - ignored_comments: Number of comments that don't meet criteria
    """
    # Calculate comment distribution for incremental period
    distribution, ignored_comments = calculate_comment_distribution_incremental(last_snapshot_date, scrape_day, comments_data)

    if not distribution:
        # No distribution - criteria not met
        return 0, [], ignored_comments

    # Determine start date (day after last snapshot)
    start_date = last_snapshot_date + timedelta(days=1)

    # Create snapshots for each day based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for day_index, daily_percentage in enumerate(distribution):
        # Add daily percentage to cumulative
        cumulative_percentage += daily_percentage

        # Calculate snapshot datetime (at DAY_START_HOUR)
        snapshot_date = start_date + timedelta(days=day_index)
        snapshot_datetime = timezone.make_aware(
            timezone.datetime(snapshot_date.year, snapshot_date.month, snapshot_date.day, DAY_START_HOUR)
        )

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

        save_post_snapshot(scrape_run, reddit_post, synthetic_post, snapshot_datetime, is_synthetic=True)
        snapshots_created += 1

    return snapshots_created, distribution, ignored_comments


def create_virtual_ticker_mention_snapshot(reddit_post, ticker_post_mentions, ticker_comments_mentions, now, comments_data, scrape_run):
    """
    Create synthetic ticker mention snapshots for a post that spans multiple days.

    This function distributes ticker mention metrics across the days between post creation
    and current scrape time, creating intermediate snapshots based on comment distribution.

    Args:
        reddit_post: RedditPost model instance
        ticker_post_mentions: Dict of {ticker_symbol: count} for post mentions
        ticker_comments_mentions: Dict of {ticker_symbol: count} for comment mentions
        now: Current datetime (timezone-aware)
        comments_data: List of comment dictionaries from get_comments_data()
        scrape_run: ScrapeRun instance

    Returns:
        int: Number of snapshots created
    """
    # Calculate comment distribution across trading days
    distribution, _ = calculate_comment_distribution(comments_data, now)

    if not distribution:
        # No comments or no distribution - criteria not met
        return 0

    # Determine start date by shifting posting time
    shift_hours = 24 - DAY_START_HOUR
    start_date = (reddit_post.created_utc + timedelta(hours=shift_hours)).date()

    # Create snapshots for each day based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for day_index, daily_percentage in enumerate(distribution):
        # Add daily percentage to cumulative
        cumulative_percentage += daily_percentage

        # Calculate snapshot datetime (at DAY_START_HOUR)
        snapshot_date = start_date + timedelta(days=day_index)
        snapshot_datetime = timezone.make_aware(
            timezone.datetime(snapshot_date.year, snapshot_date.month, snapshot_date.day, DAY_START_HOUR)
        )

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
            synthetic_ticker_post_mentions,
            synthetic_ticker_comments_mentions,
            snapshot_datetime,
            is_synthetic=True
        )
        snapshots_created += 1

    return snapshots_created


def create_virtual_ticker_mention_snapshot_incremental(reddit_post, ticker_post_mentions, ticker_comments_mentions, last_snapshot_date, scrape_day, comments_data, scrape_run):
    """
    Create synthetic ticker mention snapshots for missing days between last snapshot and current scrape.

    This function distributes ticker mention metrics across the days between the last snapshot
    and current scrape time, creating intermediate snapshots based on comment distribution
    patterns for the incremental period.

    Args:
        reddit_post: RedditPost model instance
        ticker_post_mentions: Dict of {ticker_symbol: count} for post mentions
        ticker_comments_mentions: Dict of {ticker_symbol: count} for comment mentions
        last_snapshot_date: Date of last snapshot (date object)
        scrape_day: Current scrape day (date object)
        comments_data: List of comment dictionaries from get_comments_data()
        scrape_run: ScrapeRun instance

    Returns:
        int: Number of snapshots created
    """
    # Calculate comment distribution for incremental period
    distribution, ignored_comments = calculate_comment_distribution_incremental(last_snapshot_date, scrape_day, comments_data)

    if not distribution:
        # No distribution - criteria not met
        return 0

    # Determine start date (day after last snapshot)
    start_date = last_snapshot_date + timedelta(days=1)

    # Create snapshots for each day based on distribution
    snapshots_created = 0
    cumulative_percentage = 0.0

    for day_index, daily_percentage in enumerate(distribution):
        # Add daily percentage to cumulative
        cumulative_percentage += daily_percentage

        # Calculate snapshot datetime (at DAY_START_HOUR)
        snapshot_date = start_date + timedelta(days=day_index)
        snapshot_datetime = timezone.make_aware(
            timezone.datetime(snapshot_date.year, snapshot_date.month, snapshot_date.day, DAY_START_HOUR)
        )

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
            synthetic_ticker_post_mentions,
            synthetic_ticker_comments_mentions,
            snapshot_datetime,
            is_synthetic=True
        )
        snapshots_created += 1

    return snapshots_created
