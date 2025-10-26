# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Common utility functions for Reddit scraping commands.

Provides reusable functions for Reddit API initialization, scrape run management,
and post saving that are shared across multiple scraping commands.
"""
import logging
import praw
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.conf import settings
from django.utils import timezone
from reddit.models import ScrapeRun, RedditPost, PostSnapshot, DailyTickerAggregate
from reddit.config import RedditScraperConfig
from reddit.utils.ticker import get_post_ticker_mentions
from reddit.utils.save_models import save_post, save_comments, save_post_snapshot, save_ticker_mention_snapshot
from reddit.utils.scraping_virtual import create_virtual_post_snapshots, create_virtual_ticker_mention_snapshot, calculate_comment_distribution, create_virtual_post_snapshots_incremental, create_virtual_ticker_mention_snapshot_incremental

logger = logging.getLogger('reddit')


def create_scrape_run(time_window_days, min_score):
    """
    Create a new scrape run record.

    Args:
        time_window_days: Number of days to look back for posts
        min_score: Minimum post score threshold

    Returns:
        ScrapeRun: New scrape run instance
    """

    # Generate run ID: YYMMDD-HHMMSS
    now = timezone.now()
    run_id = now.strftime('%y%m%d-%H%M%S')

    scrape_run = ScrapeRun.objects.create(
        run_id=run_id,
        time_window_days=time_window_days,
        min_score=min_score,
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
    post_time = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

    # Calculate post age in days with decimal precision
    post_age_days = get_post_age(post_time, now)

    # Get age of post in hours
    post_age_hours = (now - post_time).total_seconds() / 3600

    # Skip posts with less than 1 score per hour
    if praw_post.score < post_age_hours * RedditScraperConfig.MIN_SCORE:
        return False

    # Skip posts with less than MIN_COMMENTS per hour
    if praw_post.num_comments < post_age_hours * RedditScraperConfig.MIN_COMMENTS:
        return False

    # Get post text and comments for ticker analysis
    post_text = f"{praw_post.title} {praw_post.selftext}"
    comments_text, comments_data = get_comments_data(praw_post)

    # Analyze ticker mentions
    ticker_count, ticker_mentions, ticker_post_mentions, ticker_comments_mentions = get_post_ticker_mentions(
        post_text, comments_text
    )

    # Skip posts with less than TICKER_THRESHOLD mentions
    if ticker_count < RedditScraperConfig.TICKER_THRESHOLD:
        return False

    # Print post info
    title_clean = remove_emojis(praw_post.title)
    title_short = title_clean[:47] + '...' if len(title_clean) > 50 else title_clean
    distinguished_str = praw_post.distinguished if praw_post.distinguished else '-'

    # Format ticker details
    ticker_detail = ', '.join([f'{t}:{c}' for t, c in sorted(ticker_mentions.items(), key=lambda x: x[1], reverse=True)[:5]])
    if not ticker_detail:
        ticker_detail = '-'

    logger.info(
        f'{title_short:<50} '
        f'{"Y" if praw_post.stickied else "N":>6} '
        f'{"Y" if praw_post.locked else "N":>6} '
        f'{distinguished_str:>11} '
        f'{post_age_days:>5.2f} '
        f'{praw_post.score:>8} '
        f'{praw_post.num_comments:>7} '
        f'{praw_post.num_crossposts:>7} '
        f'{praw_post.upvote_ratio:>7.2f} '
        f'{ticker_count:>8} | {ticker_detail}'
    )

    # Check if post already exists (existing posts are handled elsewhere)
    existing_post = RedditPost.objects.filter(reddit_id=praw_post.id).first()
    if existing_post:
        # Existing post - skip here, will be handled by update logic
        return False

    # Save new post to database
    reddit_post = save_post(praw_post, scrape_run)

    # Save comments to database
    save_comments(comments_data, reddit_post, scrape_run)

    # Create snapshots based on post age
    if post_age_days > 1:
        # Multiple days - create synthetic snapshots
        create_virtual_post_snapshots(praw_post, reddit_post, now, comments_data, scrape_run)
        create_virtual_ticker_mention_snapshot(reddit_post, ticker_post_mentions, ticker_comments_mentions, now, comments_data, scrape_run)
    else:
        # Single day - create one real snapshot
        save_post_snapshot(scrape_run, reddit_post, praw_post, now)
        save_ticker_mention_snapshot(scrape_run, reddit_post, ticker_post_mentions, ticker_comments_mentions, now)

    return True


def process_existing_post(reddit_post, praw_post, now, scrape_run):
    """
    Process an existing Reddit post: check if snapshot for today exists and create if needed.

    Three scenarios:
    1. Had snapshot yesterday AND today: Create new snapshot (continuous tracking)
    2. Had NO snapshot yesterday BUT meets criteria today: Create new snapshot (resumed tracking)
    3. Does NOT meet criteria today: Skip (no snapshot created)

    Args:
        reddit_post: RedditPost instance from database
        praw_post: PRAW Reddit post object with current data
        now: Current datetime (timezone-aware)
        scrape_run: ScrapeRun instance for this scraping session

    Returns:
        bool: True if snapshot was created, False if skipped
    """
    # Calculate scrape day (9:00 AM boundary)
    # Before 9:00 AM → yesterday's scrape day
    # At/after 9:00 AM → today's scrape day
    if now.hour < RedditScraperConfig.DAY_START_HOUR:
        scrape_day = (now - timedelta(days=1)).date()
    else:
        scrape_day = now.date()

    # Check if snapshot for today already exists
    existing_snapshot = PostSnapshot.objects.filter(
        post=reddit_post,
        snapshot_date=scrape_day
    ).first()

    if existing_snapshot:
        # Snapshot already exists for today - skip
        return False

    # Get last snapshot to calculate time delta
    last_snapshot = PostSnapshot.objects.filter(
        post=reddit_post
    ).order_by('-snapshot_date').first()

    if not last_snapshot:
        # ERROR: Existing post should have at least one snapshot
        logger.error(f'Post {reddit_post.reddit_id} has no snapshots - skipping')
        return False

    # Calculate time delta since last snapshot
    snapshot_delta_days = (scrape_day - last_snapshot.snapshot_date).days

    # Calculate hours since last snapshot
    snapshot_delta_hours = snapshot_delta_days * 24

    # Calculate delta values (difference since last snapshot)
    delta_score = int(praw_post.score - last_snapshot.score)
    delta_comments = int(praw_post.num_comments - last_snapshot.comments_count)

    # Skip posts with less than MIN_SCORE per hour since last snapshot
    if delta_score < snapshot_delta_hours * RedditScraperConfig.MIN_SCORE:
        return False

    # Skip posts with less than MIN_COMMENTS per hour since last snapshot
    if delta_comments < snapshot_delta_hours * RedditScraperConfig.MIN_COMMENTS:
        return False

    # Get post text and comments for ticker analysis
    post_text = f"{praw_post.title} {praw_post.selftext}"
    comments_text, comments_data = get_comments_data(praw_post)

    # Analyze ticker mentions
    ticker_count, ticker_mentions, ticker_post_mentions, ticker_comments_mentions = get_post_ticker_mentions(
        post_text, comments_text
    )

    # Prepare post info for logging
    title_clean = remove_emojis(praw_post.title)
    title_short = title_clean[:47] + '...' if len(title_clean) > 50 else title_clean

    # Update post to database
    reddit_post = save_post(praw_post, scrape_run)

    # Save new comments to database (only new ones, duplicates are skipped by reddit_id)
    save_comments(comments_data, reddit_post, scrape_run)

    # Create snapshots based on snapshot_delta_days
    distribution = None
    ignored_comments = 0
    post_snapshots_count = 0
    ticker_mention_snapshot_count = 0

    if snapshot_delta_days > 1:
        # Multiple days - create synthetic snapshots for missing days
        post_snapshots_count, distribution, ignored_comments = create_virtual_post_snapshots_incremental(
            praw_post,
            reddit_post,
            last_snapshot.snapshot_date,
            scrape_day,
            comments_data,
            scrape_run
        )

        # Create ticker mention snapshots
        ticker_mention_snapshot_count = create_virtual_ticker_mention_snapshot_incremental(
            reddit_post,
            ticker_post_mentions,
            ticker_comments_mentions,
            last_snapshot.snapshot_date,
            scrape_day,
            comments_data,
            scrape_run
        )
    else:
        # Single day - create one real snapshot
        save_post_snapshot(scrape_run, reddit_post, praw_post, now)
        save_ticker_mention_snapshot(scrape_run, reddit_post, ticker_post_mentions, ticker_comments_mentions, now)
        post_snapshots_count = 1
        ticker_mention_snapshot_count = 1

    # Log post processing
    log_msg = (
        f'{title_short:<50} '
        f'{snapshot_delta_days:>10} '
        f'{post_snapshots_count:>3}/{ticker_mention_snapshot_count:<3} '
        f'{praw_post.score:>10}/{delta_score:<10} '
        f'{praw_post.num_comments:>10}/{delta_comments:<10}'
    )

    if distribution is not None:
        distribution_str = ', '.join([f'{d:.1%}' for d in distribution])
        log_msg += f' | Dist: [{distribution_str}] Ignored: {ignored_comments}'

    logger.info(log_msg)
    logger.info(f'Created snapshot for existing post {reddit_post.reddit_id} on {scrape_day}')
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
                comment_time = datetime.fromtimestamp(comment.created_utc, tz=dt_timezone.utc)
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
    Refresh the materialized view for daily ticker aggregates.

    This updates the aggregated statistics after scraping is complete.
    """

    try:
        DailyTickerAggregate.refresh()
        logger.info('Refreshed daily ticker aggregate view')
    except Exception as e:
        logger.error(f'Failed to refresh daily ticker aggregates: {e}')


def get_post_age(post_created_utc, reference_time=None):
    """
    Calculate post age in days with decimal precision.

    Args:
        post_created_utc: DateTime when post was created (timezone-aware)
        reference_time: DateTime to compare against (default: now)

    Returns:
        float: Post age in days (rounded to 2 decimals)
    """
    if reference_time is None:
        reference_time = timezone.now()

    # Calculate total hours between post creation and reference time
    total_hours = (reference_time - post_created_utc).total_seconds() / 3600

    # Convert to days with 2 decimal precision
    total_days = total_hours / 24.0

    return round(total_days, 2)


def get_cutoff_datetime(start_utc, time_window):
    """
    Calculate cutoff datetime aligned to DAY_START_HOUR boundary.

    Calculates start_utc + time_window days, aligned to DAY_START_HOUR (9:00 AM).
    Uses shift logic: works for post creation + X days forward.

    Args:
        start_utc: Starting datetime (timezone-aware)
        time_window: Number of days to add (positive)

    Returns:
        DateTime: Cutoff datetime at DAY_START_HOUR (timezone-aware)

    Examples:
        # Post tracking end: post creation + 7 days
        get_cutoff_datetime(post_created_utc, RedditScraperConfig.TRACKING_WINDOW_DAYS)

        # Comment cutoff: post creation + 7 days
        get_cutoff_datetime(post_created_utc, 7)
    """
    shift_hours = 24 - RedditScraperConfig.DAY_START_HOUR
    start_date = (start_utc + timedelta(hours=shift_hours)).date()
    end_date = start_date + timedelta(days=time_window)
    cutoff = timezone.make_aware(
        timezone.datetime(end_date.year, end_date.month, end_date.day, RedditScraperConfig.DAY_START_HOUR)
    )
    return cutoff


def get_scrape_day_start(reference_time, days_back):
    """
    Calculate the start of a scrape day X days back from reference time.

    Returns DAY_START_HOUR (9:00 AM) on the day that is days_back before
    the current scrape day.

    Args:
        reference_time: Current datetime (timezone-aware)
        days_back: Number of days to go back (positive number)

    Returns:
        DateTime: Start of scrape day at DAY_START_HOUR (timezone-aware)

    Examples:
        # If now = 18 Oct 14:30, days_back = 3
        # Current scrape day = 18 Oct (because 14:30 > 9:00)
        # Result = 15 Oct 09:00 (3 days back from 18 Oct)

        # If now = 18 Oct 08:30, days_back = 3
        # Current scrape day = 17 Oct (because 08:30 < 9:00)
        # Result = 14 Oct 09:00 (3 days back from 17 Oct)
    """
    # Determine current scrape day
    if reference_time.hour < RedditScraperConfig.DAY_START_HOUR:
        # Before 9:00 AM - belongs to yesterday's scrape day
        current_scrape_day = reference_time.date() - timedelta(days=1)
    else:
        # At or after 9:00 AM - belongs to today's scrape day
        current_scrape_day = reference_time.date()

    # Go back days_back from current scrape day
    target_date = current_scrape_day - timedelta(days=days_back)

    # Return 9:00 AM on that day
    cutoff = timezone.make_aware(
        timezone.datetime(target_date.year, target_date.month, target_date.day, RedditScraperConfig.DAY_START_HOUR)
    )
    return cutoff


def remove_emojis(text):
    """
    Remove emoji and special unicode characters from text.

    Args:
        text: Input text

    Returns:
        Text with only ASCII and common latin characters
    """
    # Keep only ASCII printable characters (space to ~) and common latin-1 supplement
    # This removes all emojis and special unicode symbols
    return ''.join(char for char in text if (0x20 <= ord(char) <= 0x7E) or (0xA0 <= ord(char) <= 0xFF))