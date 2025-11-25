# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Common utility functions for Reddit scraping commands.

Provides reusable functions for Reddit API initialization, scrape run management,
and post saving that are shared across multiple scraping commands.
"""
import logging
from tarfile import data_filter
import praw
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.conf import settings
from django.utils import timezone
from reddit.models import ScrapeRun, RedditPost, PostSnapshot, HourlyTickerAggregate
from reddit.config import RedditScraperConfig
from reddit.utils.ticker import get_post_ticker_mentions
from reddit.utils.save_models import save_post, save_comments
from reddit.utils.datetime_helpers import get_full_hour, timestamp_to_utc_datetime
from reddit.utils.scraping_virtual import (
    create_post_snapshots, create_ticker_mention_snapshots,
    save_post_snapshots, save_ticker_mention_snapshots
)
from reddit.utils.logging_helpers import log_post_skip, log_post_accept, log_scraping_header, remove_emojis

logger = logging.getLogger('reddit')


def create_scrape_run():
    """
    Create a new scrape run record with current configuration.

    Captures configuration parameters from RedditScraperConfig
    as a snapshot for historical reference.

    Returns:
        ScrapeRun: New scrape run instance
    """
    from reddit.config import RedditScraperConfig

    # Generate run ID: YYMMDD-HHMMSS
    now = timezone.now()
    run_id = now.strftime('%y%m%d-%H%M%S')

    # Capture current configuration
    config = {
        'time_window_hours': RedditScraperConfig.TIME_WINDOW_HOURS,
        'tracking_window_hours': RedditScraperConfig.TRACKING_WINDOW_HOURS,
        'min_score': RedditScraperConfig.MIN_SCORE,
        'min_comments': RedditScraperConfig.MIN_COMMENTS,
        'ticker_threshold': RedditScraperConfig.TICKER_THRESHOLD,
    }

    scrape_run = ScrapeRun.objects.create(
        run_id=run_id,
        config=config,
        status='running'
    )
    logger.info(f'Created scrape run: {run_id}')
    return scrape_run


def complete_scrape_run(scrape_run, posts_scraped, comments_count, status):
    """
    Update scrape run with completion data.

    Args:
        scrape_run: ScrapeRun instance to update
        posts_scraped: Number of posts scraped
        comments_count: Total number of comments on all posts
        status: Final status ('completed' or 'failed')
    """

    scrape_run.posts_scraped = posts_scraped
    scrape_run.comments_count = comments_count
    scrape_run.completed_utc = timezone.now()
    scrape_run.status = status
    scrape_run.save()
    logger.info(f'Scrape run {scrape_run.run_id} completed with status: {status}')


def initialize_reddit():
    """
    Initialize Reddit API connection using Django settings.

    Returns:
        praw.Reddit: Reddit API instance or None if connection failed
    """
    try:
        reddit = praw.Reddit(
            client_id=settings.REDDIT_CLIENT_ID,
            client_secret=settings.REDDIT_CLIENT_SECRET,
            user_agent=settings.REDDIT_USER_AGENT,
        )
        logger.info('Connected to Reddit API')
        return reddit
    except Exception as e:
        logger.error(f'Failed to connect to Reddit: {e}')
        return None


def initialize_subreddit_wallstreetbets():
    """
    Initialize Reddit API and return subreddit instance.

    Returns:
        praw.models.Subreddit: Subreddit instance or None if connection failed
    """
    reddit = initialize_reddit()
    if not reddit:
        return None
    try:
        subreddit = reddit.subreddit('wallstreetbets')
        logger.info('Accessed subreddit: wallstreetbets')
        return subreddit
    except Exception as e:
        logger.error(f'Failed to access subreddit: {e}')
        return None


def process_new_post(praw_post, now, scrape_run):
    """
    Process a Reddit post: filter, analyze, and save to database.

    Args:
        praw_post: PRAW Reddit post object
        now: Current datetime (timezone-aware)
        scrape_run: ScrapeRun instance for this scraping session

    Returns:
        bool: True if post was processed and saved, False if filtered out
    """
    post_time = timestamp_to_utc_datetime(praw_post.created_utc)
    post_age_hours = (now - post_time).total_seconds() / 3600

    # -- 1 -- Check if post already exists (existing posts are handled in process_existing_post)
    existing_post = RedditPost.objects.filter(reddit_id=praw_post.id).first()
    if existing_post:
        log_post_skip(1, praw_post, post_age_hours)
        return False

    # -- 2 -- Only process posts created in the PREVIOUS hour
    # But it can be that the post is very new, if we scrape at 10:05 and the post has been created at 9:55
    current_hour = get_full_hour(now)
    post_created_hour = get_full_hour(post_time)

    if post_created_hour >= current_hour:
        log_post_skip(2, praw_post, post_age_hours)
        return False

    # -- 4 -- Skip posts with less than MIN_COMMENTS per hour
    # min_comments = post_age_hours * RedditScraperConfig.MIN_COMMENTS
    # if praw_post.num_comments < min_comments:
    #     log_post_skip(4, praw_post, post_age_hours, min_required=int(min_comments))
    #     return False

    # Get post text and comments for ticker analysis
    post_text = f"{praw_post.title} {praw_post.selftext}"
    comments_text, comments_data = get_comments_data(praw_post)

    # -- 5 -- Skip posts without comments - they cannot generate snapshots
    # Snapshots require comment timestamps for distribution calculation
    if not comments_data:
        log_post_skip(5, praw_post, post_age_hours, expected=praw_post.num_comments, actual=0)
        return False

    # Analyze ticker mentions
    ticker_count, ticker_mentions, ticker_post_mentions, ticker_comments_mentions = get_post_ticker_mentions(
        post_text, comments_text
    )

    # -- 6 -- Skip posts with less than TICKER_THRESHOLD mentions
    if ticker_count < RedditScraperConfig.TICKER_THRESHOLD:
        log_post_skip(6, praw_post, post_age_hours, ticker_count=ticker_count, min_required=RedditScraperConfig.TICKER_THRESHOLD)
        return False

    # Calculate snapshot data structures (without saving to DB yet)
    snapshot_list, distribution, ignored_comments = create_post_snapshots(
        now, praw_post, comments_data
    )
    ticker_snapshot_list = create_ticker_mention_snapshots(
        now, praw_post, ticker_post_mentions, ticker_comments_mentions, comments_data
    )

    # -- 7 -- Skip if no snapshots could be created (no activity in completed hours)
    if len(snapshot_list) == 0:
        log_post_skip(7, praw_post, post_age_hours)
        return False

    # -- 3 -- Check average score per active hour (hours with >= MIN_COMMENTS)
    avg_score_per_hour = praw_post.score / len(distribution)
    if avg_score_per_hour < RedditScraperConfig.MIN_SCORE:
        log_post_skip(3, praw_post, post_age_hours,
                     avg_score=f'{avg_score_per_hour:.1f}',
                     min_required=RedditScraperConfig.MIN_SCORE,
                     active_hours=len(distribution))
        return False

    # Save post and comments to database
    reddit_post = save_post(praw_post, scrape_run)
    save_comments(comments_data, reddit_post, scrape_run)

    # Save snapshots to database
    save_post_snapshots(scrape_run, reddit_post, snapshot_list)
    save_ticker_mention_snapshots(scrape_run, reddit_post, ticker_snapshot_list)

    # Log accepted post with distribution info
    log_post_accept(praw_post, post_age_hours, ticker_count, ticker_mentions, distribution, ignored_comments)

    return True


def process_existing_post(reddit_post, praw_post, now, scrape_run):
    """
    Process an existing Reddit post: check if snapshot for current hour exists and create if needed.

    Three scenarios:
    1. Had snapshot last hour AND this hour: Create new snapshot (continuous tracking)
    2. Had NO snapshot recently BUT meets criteria now: Create new snapshot (resumed tracking)
    3. Does NOT meet criteria: Skip (no snapshot created)

    Args:
        reddit_post: RedditPost instance from database
        praw_post: PRAW Reddit post object with current data
        now: Current datetime (timezone-aware)
        scrape_run: ScrapeRun instance for this scraping session

    Returns:
        bool: True if snapshot was created, False if skipped
    """
    post_time = timestamp_to_utc_datetime(praw_post.created_utc)
    post_age_hours = (now - post_time).total_seconds() / 3600

    # Current hour (rounded down to full hour)
    current_hour = get_full_hour(now)

    # Check if snapshot for current hour already exists
    existing_snapshot = PostSnapshot.objects.filter(
        post=reddit_post,
        snapshot_datetime=current_hour
    ).first()

    # -- 11 -- Snapshot already exists for this hour - skip
    if existing_snapshot:
        log_post_skip(11, praw_post, post_age_hours)
        return False

    # Get last snapshot to calculate time delta
    last_snapshot = PostSnapshot.objects.filter(
        post=reddit_post
    ).order_by('-snapshot_datetime').first()

    # -- 12 -- No snapshots found for post (database error)
    if not last_snapshot:
        log_post_skip(12, praw_post, post_age_hours)
        return False

    # Calculate time delta since last snapshot (in hours)
    snapshot_delta_hours = int((current_hour - last_snapshot.snapshot_datetime).total_seconds() / 3600)

    # -- 13 -- Validate praw_post data quality
    # Reddit scores can decrease slightly due to vote fuzzing, but massive drops indicate bad data
    # If score dropped by more than 50% or is zero, the API data is likely corrupt
    if praw_post.score == 0 or praw_post.score < (last_snapshot.score * 0.5):
        log_post_skip(13, praw_post, post_age_hours, api_score=praw_post.score, last_score=last_snapshot.score)
        return False

    # Get post text and comments for ticker analysis
    post_text = f"{praw_post.title} {praw_post.selftext}"
    comments_text, comments_data = get_comments_data(praw_post)

    # Analyze ticker mentions
    ticker_count, ticker_mentions, ticker_post_mentions, ticker_comments_mentions = get_post_ticker_mentions(
        post_text, comments_text
    )

    # Calculate snapshot data structures (without saving to DB yet)
    snapshot_list, distribution, ignored_comments = create_post_snapshots(
        current_hour,
        praw_post,
        comments_data,
        from_datetime=last_snapshot.snapshot_datetime
    )
    ticker_snapshot_list = create_ticker_mention_snapshots(
        current_hour,
        praw_post,
        ticker_post_mentions,
        ticker_comments_mentions,
        comments_data,
        from_datetime=last_snapshot.snapshot_datetime
    )

    # -- 15 -- Skip if no snapshots could be created (no activity in completed hours)
    if len(snapshot_list) == 0:
        log_post_skip(15, praw_post, post_age_hours, delta_hours=snapshot_delta_hours)
        return False

    # -- 14 -- Check average score delta per active hour (hours with >= MIN_COMMENTS)
    delta_score = int(praw_post.score - last_snapshot.score)
    avg_score_delta_per_hour = delta_score / len(distribution)
    if avg_score_delta_per_hour < RedditScraperConfig.MIN_SCORE:
        log_post_skip(14, praw_post, post_age_hours,
                     delta_score=delta_score,
                     avg_delta=f'{avg_score_delta_per_hour:.1f}',
                     min_required=RedditScraperConfig.MIN_SCORE,
                     active_hours=len(distribution))
        return False

    # Update post to database
    reddit_post = save_post(praw_post, scrape_run)

    # Save new comments to database (only new ones, duplicates are skipped by reddit_id)
    save_comments(comments_data, reddit_post, scrape_run)

    # Save snapshots to database
    save_post_snapshots(scrape_run, reddit_post, snapshot_list)
    save_ticker_mention_snapshots(scrape_run, reddit_post, ticker_snapshot_list)

    # Log accepted post with distribution info
    log_post_accept(praw_post, post_age_hours, ticker_count, ticker_mentions, distribution, ignored_comments)
    return True


def get_comments_data(praw_post):
    """
    Extract comments from a Reddit post and return structured data.

    Args:
        praw_post: Reddit post object from PRAW

    Returns:
        tuple: (comments_text, comments_data) where:
            - comments_text: Concatenated string of all comment bodies
            - comments_data: List of dicts with comment data for database storage
    """
    comments_text = []
    comments_data = []

    try:
        # Limit to 0 means don't fetch "More Comments" objects (faster)
        praw_post.comments.replace_more(limit=0)

        # Limit to first 1000 comments for performance
        for i, comment in enumerate(praw_post.comments.list()):
            if i >= 1000:
                break
            if hasattr(comment, 'body'):
                comments_text.append(comment.body)

                # Store comment data for later saving
                comment_time = timestamp_to_utc_datetime(comment.created_utc)
                parent_id = comment.parent_id.split('_')[1] if hasattr(comment, 'parent_id') else None

                comments_data.append({
                    'reddit_id': comment.id,
                    'parent_id': parent_id,
                    'body': comment.body,
                    'author': str(comment.author) if comment.author else '[deleted]',
                    'created_utc': comment_time,
                })

        return ' '.join(comments_text), comments_data
    except Exception:
        # Return empty data on any error (timeout, API error, etc.)
        return '', []
    

def refresh_ticker_aggregates():
    """
    Refresh the materialized view for hourly ticker aggregates.

    This updates the aggregated statistics after scraping is complete.
    The view contains hourly snapshot data for fast querying.
    """

    try:
        HourlyTickerAggregate.refresh()
        logger.info('Refreshed hourly ticker aggregate view')
    except Exception as e:
        logger.error(f'Failed to refresh hourly ticker aggregates: {e}')

