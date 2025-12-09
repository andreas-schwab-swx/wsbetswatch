# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Database persistence functions for Reddit models.

Provides functions to save Reddit posts, comments, and snapshots to the database.
"""
import logging
from datetime import timedelta
from reddit.models import RedditPost, RedditComment, PostSnapshot, TickerMentionSnapshot
from reddit.utils.datetime_helpers import get_full_hour, timestamp_to_utc_datetime

logger = logging.getLogger('reddit')


def save_post(praw_post, scrape_run):
    """
    Save Reddit post to database.

    Args:
        praw_post: Reddit post object from PRAW
        scrape_run: ScrapeRun instance

    Returns:
        RedditPost: Saved post instance
    """
    post_time = timestamp_to_utc_datetime(praw_post.created_utc)

    reddit_post, created = RedditPost.objects.update_or_create(
        reddit_id=praw_post.id,
        defaults={
            'scrape_run': scrape_run,
            'title': praw_post.title[:500],
            'content': praw_post.selftext,
            'author': str(praw_post.author) if praw_post.author else '[deleted]',
            'stickied': praw_post.stickied,
            'crosspost_count': praw_post.num_crossposts,
            'locked': praw_post.locked,
            'distinguished': praw_post.distinguished,
            'created_utc': post_time,
            'url': praw_post.url[:500],
        }
    )

    # if created:
    #     logger.debug(f'Created post: {praw_post.id}')
    # else:
    #     logger.debug(f'Updated post: {praw_post.id}')

    return reddit_post


def save_comments(comments_by_id, reddit_post, scrape_run):
    """
    Save comments to database (only within TRACKING_WINDOW_HOURS from post creation).

    Args:
        comments_by_id: Dict of {reddit_id: comment_data} from get_comments_data()
        reddit_post: RedditPost model instance
        scrape_run: ScrapeRun instance

    Returns:
        int: Number of comments saved
    """
    from reddit.config import RedditScraperConfig

    # Calculate cutoff: TRACKING_WINDOW_HOURS after post creation
    cutoff = reddit_post.created_utc + timedelta(hours=RedditScraperConfig.TRACKING_WINDOW_HOURS)

    comments_saved = 0
    for comment_data in comments_by_id.values():
        # Skip comments after tracking window
        if comment_data['created_utc'] > cutoff:
            continue

        RedditComment.objects.update_or_create(
            reddit_id=comment_data['reddit_id'],
            defaults={
                'post': reddit_post,
                'scrape_run': scrape_run,
                'parent_id': comment_data['parent_id'],
                'body': comment_data['body'],
                'author': comment_data['author'],
                'created_utc': comment_data['created_utc'],
            }
        )
        comments_saved += 1

    #logger.debug(f'Saved {comments_saved} comments for post {reddit_post.reddit_id}')
    return comments_saved


def save_post_snapshot(scrape_run, reddit_post, now, praw_post, is_synthetic=False, preloaded_comments=None):
    """
    Save a single PostSnapshot to database.

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        now: DateTime for this snapshot (will be rounded to full hour)
        praw_post: Reddit post object from PRAW
        is_synthetic: Whether this is a synthetic snapshot (default: False)
        preloaded_comments: Optional dict of {reddit_id: comment_data} for performance

    Returns:
        PostSnapshot: Saved snapshot instance
    """
    # Round to full hour
    snapshot_datetime = get_full_hour(now)

    # Get previous snapshot for delta calculation
    previous_snapshot = PostSnapshot.objects.filter(
        post=reddit_post,
        snapshot_datetime__lt=snapshot_datetime
    ).order_by('-snapshot_datetime').first()

    # Count comments stored in DB for this post
    if preloaded_comments is not None:
        # Use preloaded comments (already fetched from DB)
        if is_synthetic:
            # For synthetic snapshots, count comments created before snapshot hour
            comments_loaded = sum(
                1 for c in preloaded_comments.values()
                if c['created_utc'] < snapshot_datetime
            )
        else:
            # For real snapshots, count all comments
            comments_loaded = len(preloaded_comments)
    else:
        # Fallback: query DB directly
        if is_synthetic:
            # For synthetic snapshots, count comments created before snapshot hour
            # Snapshot at 14:00 includes comments from 13:00-13:59:59 and earlier
            comments_loaded = RedditComment.objects.filter(
                post=reddit_post,
                created_utc__lt=snapshot_datetime
            ).count()
        else:
            # For real snapshots, count all comments currently in DB
            comments_loaded = RedditComment.objects.filter(post=reddit_post).count()

    # Calculate deltas
    if previous_snapshot:
        score_delta = praw_post.score - previous_snapshot.score
        comments_delta = praw_post.num_comments - previous_snapshot.comments_count
        upvote_ratio_delta = praw_post.upvote_ratio - previous_snapshot.upvote_ratio
        comments_loaded_delta = comments_loaded - previous_snapshot.comments_loaded
    else:
        # First snapshot - all values are deltas from 0
        score_delta = praw_post.score
        comments_delta = praw_post.num_comments
        upvote_ratio_delta = praw_post.upvote_ratio
        comments_loaded_delta = comments_loaded

    snapshot, created = PostSnapshot.objects.update_or_create(
        post=reddit_post,
        snapshot_datetime=snapshot_datetime,
        defaults={
            'scrape_run': scrape_run,
            'score': praw_post.score,
            'comments_count': praw_post.num_comments,
            'comments_loaded': comments_loaded,
            'upvote_ratio': praw_post.upvote_ratio,
            'score_delta': score_delta,
            'comments_delta': comments_delta,
            'comments_loaded_delta': comments_loaded_delta,
            'upvote_ratio_delta': upvote_ratio_delta,
            'is_synthetic': is_synthetic,
        }
    )

    #logger.debug(f'{"Created" if created else "Updated"} snapshot for post {reddit_post.reddit_id} at {snapshot_datetime}')
    return snapshot


def save_ticker_mention_snapshot(scrape_run, reddit_post, now, ticker_post_mentions, ticker_comments_mentions, is_synthetic=False, preloaded_comments=None):
    """
    Save TickerMentionSnapshot entries to database for all mentioned tickers.

    Resolves aliases to primary stocks and aggregates counts. For example, if both
    BTC and BITCOIN are mentioned, their counts are summed under the primary stock BITCOIN.

    Note: comment_mention_count is calculated from DB-stored comments for consistency,
    not from the ticker_comments_mentions parameter (which comes from unstable API data).

    Args:
        scrape_run: ScrapeRun instance
        reddit_post: RedditPost model instance
        now: DateTime for this snapshot (will be rounded to full hour)
        ticker_post_mentions: Dict of {ticker_symbol: count} for post mentions
        ticker_comments_mentions: Dict of {ticker_symbol: count} for comment mentions (ignored, kept for API compatibility)
        is_synthetic: Whether this is a synthetic snapshot (default: False)
        preloaded_comments: Optional dict of {reddit_id: comment_data} for performance

    Returns:
        int: Number of snapshots created
    """
    from stocks.models import Stock
    from reddit.utils.ticker import count_ticker_mentions_from_db

    # Round to full hour
    snapshot_datetime = get_full_hour(now)
    snapshots_created = 0

    # Get comment mentions from DB (stable source) instead of API (unstable)
    if is_synthetic:
        # For synthetic snapshots: count only comments up to end of snapshot hour
        db_comment_mentions = count_ticker_mentions_from_db(reddit_post, snapshot_datetime, preloaded_comments)
    else:
        # For real snapshots: count all comments currently in DB
        db_comment_mentions = count_ticker_mentions_from_db(reddit_post, preloaded_comments=preloaded_comments)

    # Get all unique tickers from post mentions and DB comment mentions
    all_tickers = set(ticker_post_mentions.keys()) | set(db_comment_mentions.keys())

    # Resolve aliases and aggregate counts by primary stock
    primary_stock_mentions = {}  # {primary_stock: {'post': count, 'comment': count}}

    for ticker_symbol in all_tickers:
        # Get Stock object for this ticker
        stock = Stock.objects.filter(symbol=ticker_symbol).first()
        if not stock:
            logger.warning(f'Stock {ticker_symbol} not found in database, skipping snapshot')
            continue

        # Resolve alias to primary stock
        primary_stock = stock.get_primary_stock()

        # Get counts for this ticker (alias or primary)
        post_count = ticker_post_mentions.get(ticker_symbol, 0)
        comment_count = db_comment_mentions.get(ticker_symbol, 0)

        # Aggregate counts under primary stock
        if primary_stock not in primary_stock_mentions:
            primary_stock_mentions[primary_stock] = {'post': 0, 'comment': 0}

        primary_stock_mentions[primary_stock]['post'] += post_count
        primary_stock_mentions[primary_stock]['comment'] += comment_count

    # Create snapshots for each primary stock
    for stock, counts in primary_stock_mentions.items():
        post_mention_count = counts['post']
        comment_mention_count = counts['comment']

        # Get previous snapshot for delta calculation
        previous_snapshot = TickerMentionSnapshot.objects.filter(
            post=reddit_post,
            stock=stock,
            snapshot_datetime__lt=snapshot_datetime
        ).order_by('-snapshot_datetime').first()

        # Calculate deltas
        if previous_snapshot:
            post_mention_delta = post_mention_count - previous_snapshot.post_mention_count
            comment_mention_delta = comment_mention_count - previous_snapshot.comment_mention_count
        else:
            # First snapshot - all values are deltas from 0
            post_mention_delta = post_mention_count
            comment_mention_delta = comment_mention_count

        snapshot, created = TickerMentionSnapshot.objects.update_or_create(
            post=reddit_post,
            stock=stock,
            snapshot_datetime=snapshot_datetime,
            defaults={
                'scrape_run': scrape_run,
                'post_mention_count': post_mention_count,
                'comment_mention_count': comment_mention_count,
                'post_mention_delta': post_mention_delta,
                'comment_mention_delta': comment_mention_delta,
                'is_synthetic': is_synthetic,
            }
        )

        total_mentions = post_mention_count + comment_mention_count
        #logger.debug(f'{"Created" if created else "Updated"} ticker mention snapshot for {stock.symbol} in post {reddit_post.reddit_id} at {snapshot_datetime}: {total_mentions} mentions')
        snapshots_created += 1

    return snapshots_created
