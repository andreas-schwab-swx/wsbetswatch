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
from reddit.models import ScrapeRun, RedditPost, PostSnapshot, HourlyTickerAggregate
from reddit.config import RedditScraperConfig
from reddit.utils.ticker import get_post_ticker_mentions
from reddit.utils.save_models import save_post, save_comments, save_post_snapshot, save_ticker_mention_snapshot
from reddit.utils.scraping_virtual import create_post_snapshots, create_ticker_mention_snapshots, calculate_comment_distribution, create_post_snapshots_incremental, create_ticker_mention_snapshots_incremental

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
        'smoothing_window_hours': RedditScraperConfig.SMOOTHING_WINDOW_HOURS,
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
    # Check if post already exists (existing posts are handled elsewhere)
    existing_post = RedditPost.objects.filter(reddit_id=praw_post.id).first()
    if existing_post:
        # Existing post - skip here, will be handled by track_existing_posts()
        return False

    post_time = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

    # Calculate post age in hours
    post_age_hours = (now - post_time).total_seconds() / 3600

    # Skip posts with less than MIN_SCORE per hour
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
        f'{post_age_hours:>5.1f}h '
        f'{praw_post.score:>8} '
        f'{praw_post.num_comments:>7} '
        f'{praw_post.num_crossposts:>7} '
        f'{praw_post.upvote_ratio:>7.2f} '
        f'{ticker_count:>8} | {ticker_detail}'
    )

    # Save new post to database
    reddit_post = save_post(praw_post, scrape_run)

    # Save comments to database
    save_comments(comments_data, reddit_post, scrape_run)

    # Create snapshots using virtual snapshot logic
    # This properly distributes metrics based on comment timestamps for completed hours only
    create_post_snapshots(scrape_run, reddit_post, now, praw_post, comments_data)
    create_ticker_mention_snapshots(scrape_run, reddit_post, now, ticker_post_mentions, ticker_comments_mentions, comments_data)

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
    # Current hour (rounded down to full hour)
    current_hour = now.replace(minute=0, second=0, microsecond=0)

    # Check if snapshot for current hour already exists
    existing_snapshot = PostSnapshot.objects.filter(
        post=reddit_post,
        snapshot_datetime=current_hour
    ).first()

    if existing_snapshot:
        # Snapshot already exists for this hour - skip
        return False

    # Get last snapshot to calculate time delta
    last_snapshot = PostSnapshot.objects.filter(
        post=reddit_post
    ).order_by('-snapshot_datetime').first()

    if not last_snapshot:
        # ERROR: Existing post should have at least one snapshot
        logger.error(f'Post {reddit_post.reddit_id} has no snapshots - skipping')
        return False

    # Calculate time delta since last snapshot (in hours)
    snapshot_delta_hours = int((current_hour - last_snapshot.snapshot_datetime).total_seconds() / 3600)

    # Calculate delta values (difference since last snapshot)
    delta_score = int(praw_post.score - last_snapshot.score)
    delta_comments = int(praw_post.num_comments - last_snapshot.comments_count)

    # Check if activity since last snapshot meets threshold
    activity_sufficient = (
        delta_score >= snapshot_delta_hours * RedditScraperConfig.MIN_SCORE and
        delta_comments >= snapshot_delta_hours * RedditScraperConfig.MIN_COMMENTS
    )

    # If not sufficient, try smoothing window as fallback
    if not activity_sufficient:
        # Calculate post age and smoothing window
        post_age_hours = (current_hour - reddit_post.created_utc).total_seconds() / 3600
        smoothing_hours = min(RedditScraperConfig.SMOOTHING_WINDOW_HOURS, post_age_hours)

        # Get snapshot from smoothing window start
        smoothing_start = current_hour - timedelta(hours=smoothing_hours)
        smoothing_snapshot = PostSnapshot.objects.filter(
            post=reddit_post,
            snapshot_datetime__gte=smoothing_start
        ).order_by('snapshot_datetime').first()

        if smoothing_snapshot:
            # Recalculate activity over smoothing window
            smoothing_delta_hours = (current_hour - smoothing_snapshot.snapshot_datetime).total_seconds() / 3600
            smoothing_delta_score = int(praw_post.score - smoothing_snapshot.score)
            smoothing_delta_comments = int(praw_post.num_comments - smoothing_snapshot.comments_count)

            # Check smoothing window threshold
            if (smoothing_delta_score < smoothing_delta_hours * RedditScraperConfig.MIN_SCORE or
                smoothing_delta_comments < smoothing_delta_hours * RedditScraperConfig.MIN_COMMENTS):
                return False
        else:
            # No snapshot in smoothing window - skip post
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

    # Create snapshots using incremental virtual snapshot logic
    # This properly distributes metrics based on comment timestamps for completed hours only
    post_snapshots_count, distribution, ignored_comments = create_post_snapshots_incremental(
        scrape_run,
        reddit_post,
        last_snapshot.snapshot_datetime,
        current_hour,
        praw_post,
        comments_data
    )

    # Create ticker mention snapshots
    ticker_mention_snapshot_count = create_ticker_mention_snapshots_incremental(
        scrape_run,
        reddit_post,
        last_snapshot.snapshot_datetime,
        current_hour,
        ticker_post_mentions,
        ticker_comments_mentions,
        comments_data
    )

    # Skip if no snapshots were created (no activity in completed hours)
    if post_snapshots_count == 0:
        logger.debug(f'Post {reddit_post.reddit_id} has {snapshot_delta_hours}h delta but no snapshots created')
        return False

    # Log post processing
    log_msg = (
        f'{title_short:<50} '
        f'{snapshot_delta_hours:>10}h '
        f'{post_snapshots_count:>3}/{ticker_mention_snapshot_count:<3} '
        f'{praw_post.score:>10}/{delta_score:<10} '
        f'{praw_post.num_comments:>10}/{delta_comments:<10}'
    )

    if distribution is not None:
        distribution_str = ', '.join([f'{d:.1%}' for d in distribution])
        log_msg += f' | Dist: [{distribution_str}] Ignored: {ignored_comments}'

    logger.info(log_msg)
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
    Refresh the materialized view for hourly ticker aggregates.

    This updates the aggregated statistics after scraping is complete.
    The view contains hourly snapshot data for fast querying.
    """

    try:
        HourlyTickerAggregate.refresh()
        logger.info('Refreshed hourly ticker aggregate view')
    except Exception as e:
        logger.error(f'Failed to refresh hourly ticker aggregates: {e}')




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