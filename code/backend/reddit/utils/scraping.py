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
from .synthetic_snapshots import SyntheticSnapshotGenerator

logger = logging.getLogger('reddit')


# Global ticker list cache (lives for duration of process)
_ticker_list_cache = None


def get_ticker_list(min_length=None, blacklist=None, force_reload=False):
    """
    Load and filter ticker list from database with caching.

    The list is loaded once per process and cached for subsequent calls.
    For Management Commands, the process lifecycle is:
    - Command starts → list loaded once → cached during entire scrape run
    - Command ends → process terminates → cache cleared

    Filters out:
    - Tickers shorter than min_length (to avoid single letters like 'A', 'F')
    - Tickers in blacklist (common words that are also ticker symbols)

    Args:
        min_length: Minimum ticker symbol length (default: 2)
        blacklist: Set of ticker symbols to exclude (default: None)
        force_reload: Force reload from database even if cached (default: False)

    Returns:
        List of filtered ticker symbols
    """
    global _ticker_list_cache
    from stocks.models import Stock

    # Load once and cache
    if _ticker_list_cache is None or force_reload:
        # Load all tickers from database
        all_stocks = Stock.objects.all().values_list('symbol', flat=True)

        # Filter tickers: minimum length from MIN_TICKER_LENGTH and not in TICKER_BLACKLIST
        _ticker_list_cache = [
            ticker for ticker in all_stocks
            if len(ticker) > MIN_TICKER_LENGTH and ticker not in TICKER_BLACKLIST
        ]

        filtered_count = len(all_stocks) - len(_ticker_list_cache)
        logger.info(f'Loaded {len(_ticker_list_cache)} tickers from database ({filtered_count} filtered out)')

    return _ticker_list_cache


def find_ticker_mentions(text, ticker):
    """
    Find case-sensitive ticker mentions in text.

    Matches: AAPL, $AAPL
    Does not match: APPLE (if ticker is APPL)
    Uses negative lookbehind/lookahead for precise word boundary detection.

    Args:
        text: Text to search in
        ticker: Ticker symbol to search for

    Returns:
        List of matched mentions
    """
    # Pattern matches: $TICKER or TICKER but not as part of another word
    # (?<!\w) = not preceded by word character
    # (?!\w) = not followed by word character
    pattern = rf'(?<!\w)(\${re.escape(ticker)}|{re.escape(ticker)})(?!\w)'
    return re.findall(pattern, text)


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
    scrape_run.completed_at = timezone.now()
    scrape_run.status = status
    scrape_run.save()
    logger.info(f'Scrape run {scrape_run.run_id} completed with status: {status}')


def save_post(post, scrape_run):
    """
    Save Reddit post to database.

    Args:
        post: Reddit post object from PRAW
        scrape_run: ScrapeRun instance

    Returns:
        RedditPost: Saved post instance
    """

    post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

    reddit_post, created = RedditPost.objects.update_or_create(
        reddit_id=post.id,
        defaults={
            'scrape_run': scrape_run,
            'title': post.title[:500],
            'content': post.selftext,
            'author': str(post.author) if post.author else '[deleted]',
            'created_utc': post_time,
            'url': post.url[:500],
        }
    )

    if created:
        logger.debug(f'Created post: {post.id}')
    else:
        logger.debug(f'Updated post: {post.id}')

    return reddit_post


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


def process_historical_post(post, scrape_run):
    """
    Process a post with synthetic historical snapshots.

    Saves the post to database and generates synthetic snapshots using Beta
    distribution based on comment timestamps. Used for:
    - Late discovery posts (reddit_scrape.py)
    - Historical data collection (reddit_scrape_historical.py)

    Args:
        post: Reddit post object from PRAW
        scrape_run: ScrapeRun instance

    Returns:
        int: Number of snapshots created
    """

    # Save post to database
    reddit_post = save_post(post, scrape_run)

    # Generate synthetic snapshots using utility class
    generator = SyntheticSnapshotGenerator()
    snapshots_created = generator.generate_snapshots_for_post(
        reddit_post,
        post,
        scrape_run
    )

    return snapshots_created


def scrape_comments_for_tickers(post, find_ticker_mentions_func):
    """
    Scrape all comments from a post and count ticker mentions.

    Args:
        post: Reddit post object from PRAW
        find_ticker_mentions_func: Function to find ticker mentions in text

    Returns:
        dict: Dictionary with ticker symbols as keys and mention counts as values
    """
    ticker_mentions = {ticker: 0 for ticker in get_ticker_list()}

    try:
        # Expand all comment trees (replace MoreComments objects)
        # limit=0 means expand all
        post.comments.replace_more(limit=0)

        # Get flattened list of all comments
        all_comments = post.comments.list()

        # Search each comment for ticker mentions
        for comment in all_comments:
            if hasattr(comment, 'body'):
                comment_text = comment.body
                for ticker in get_ticker_list():
                    mentions = find_ticker_mentions_func(comment_text, ticker)
                    if len(mentions) > 0:
                        ticker_mentions[ticker] += len(mentions)

        logger.debug(f'Post {post.id}: scraped {len(all_comments)} comments')

    except Exception as e:
        logger.warning(f'Error scraping comments for post {post.id}: {e}')

    return ticker_mentions


def analyze_ticker_mentions(reddit_post, post, scrape_run, find_ticker_mentions_func, create_ticker_mention_snapshot_func, mention_threshold=2):
    """
    Analyze ticker mentions in post title, content, and comments.

    Args:
        reddit_post: RedditPost model instance
        post: Reddit post object from PRAW
        scrape_run: ScrapeRun instance
        find_ticker_mentions_func: Function to find ticker mentions in text
        create_ticker_mention_snapshot_func: Function to create ticker mention snapshot
        mention_threshold: Minimum total mentions to create snapshot (default: 2)
    """
    # Search in post title and content
    post_text = f"{post.title} {post.selftext}"
    post_mentions = {}
    for ticker in get_ticker_list():
        mentions = find_ticker_mentions_func(post_text, ticker)
        if len(mentions) > 0:
            post_mentions[ticker] = len(mentions)

    # Search in comments
    comment_mentions = scrape_comments_for_tickers(post, find_ticker_mentions_func)

    # Create ticker mention snapshots for all tickers found
    all_tickers = set(post_mentions.keys()) | set(comment_mentions.keys())
    for ticker in all_tickers:
        post_count = post_mentions.get(ticker, 0)
        comment_count = comment_mentions.get(ticker, 0)

        # Only create snapshot if total mentions >= mention_threshold
        total_mentions = post_count + comment_count
        if total_mentions >= mention_threshold:
            create_ticker_mention_snapshot_func(
                reddit_post=reddit_post,
                ticker=ticker,
                post_mention_count=post_count,
                comment_mention_count=comment_count,
                scrape_run=scrape_run
            )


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


def save_comments(reddit_post, comments, scrape_run):
    """
    Save Reddit comments to database.

    Args:
        reddit_post: RedditPost model instance
        comments: List of Reddit comment objects from PRAW
        scrape_run: ScrapeRun instance

    Returns:
        int: Number of comments saved
    """
    saved_count = 0

    for comment in comments:
        try:
            if not hasattr(comment, 'body'):
                continue

            comment_time = datetime.fromtimestamp(comment.created_utc, tz=dt_timezone.utc)

            # Create or update comment
            RedditComment.objects.update_or_create(
                reddit_id=comment.id,
                defaults={
                    'post': reddit_post,
                    'scrape_run': scrape_run,
                    'parent_id': comment.parent_id if hasattr(comment, 'parent_id') else None,
                    'body': comment.body,
                    'author': str(comment.author) if comment.author else '[deleted]',
                    'created_utc': comment_time,
                }
            )
            saved_count += 1

        except Exception as e:
            logger.warning(f'Failed to save comment {comment.id}: {e}')
            continue

    return saved_count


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
        generator = SyntheticSnapshotGenerator()
        snapshots_created = generator.generate_snapshots_for_post(
            reddit_post, post, scrape_run
        )

        return snapshots_created
