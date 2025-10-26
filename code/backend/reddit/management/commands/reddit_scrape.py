# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Daily Reddit scraping command for r/wallstreetbets ticker mentions.

This command is designed to run daily (via cron) and maintains real-time tracking
of posts and ticker mentions with accurate delta calculations.

WORKFLOW OVERVIEW:
==================

1. SCRAPE NEW POSTS (last TIME_WINDOW_DAYS = 3 days)
   - Fetches posts from Reddit API using get_scrape_day_start()
   - Time threshold aligned to 9:00 AM boundary
   - Filters: MIN_SCORE per hour, MIN_COMMENTS per hour, TICKER_THRESHOLD
   - Processes posts through process_new_post():
     * Post age > 1 day: Creates synthetic snapshots over post lifetime
     * Post age ≤ 1 day: Creates single real snapshot
   - Skips posts already in database (handled by track_existing_posts)

2. TRACK EXISTING POSTS (last TRACKING_WINDOW_DAYS = 7 days)
   - Fetches existing posts from database using get_scrape_day_start()
   - Time threshold aligned to 9:00 AM boundary
   - Checks if snapshot for today already exists (skip if yes)
   - Calculates delta from last snapshot
   - Filters: MIN_SCORE per hour since last snapshot, MIN_COMMENTS per hour
   - Creates new snapshot if activity threshold met:
     * Snapshot delta > 1 day: Creates incremental synthetic snapshots
     * Snapshot delta = 1 day: Creates single real snapshot

3. TIME BOUNDARIES (9:00 AM Alignment):
   - All time calculations use DAY_START_HOUR (9:00 AM UTC)
   - get_scrape_day_start(now, days_back):
     * If now = 18 Oct 14:30, days_back = 3 → 15 Oct 09:00
     * If now = 18 Oct 08:30, days_back = 3 → 14 Oct 09:00 (before 9:00!)
   - get_cutoff_datetime(post_created, days_forward):
     * Post created 15 Oct 12:00, days = 7 → 22 Oct 09:00
   - Comment saving: Only saves comments within TRACKING_WINDOW_DAYS (7 days)

4. SYNTHETIC SNAPSHOTS:
   - Created when post age > 1 day or snapshot delta > 1 day
   - Uses real comment timestamps to calculate activity distribution per day
   - Score/comments distributed proportionally based on comment distribution
   - Example: 40% comments on day 1 → 40% of score/comments assigned to day 1
   - Marked with is_synthetic=True
   - Limited to TRACKING_WINDOW_DAYS (7 days max)

5. TICKER MENTION TRACKING:
   - Searches post title, content AND comments (max 1000 comments)
   - Separates post_mention_count vs comment_mention_count
   - Only tracks if total mentions >= TICKER_THRESHOLD (2)
   - Resolves ticker aliases to primary stock symbols
   - Creates TickerMentionSnapshot for each stock per day

6. DATA REFRESH:
   - Refreshes DailyTickerAggregate materialized view after scraping
   - Ensures aggregated statistics are up-to-date
   - Runs before completing scrape run

CONFIGURATION:
==============
All configuration from RedditScraperConfig:
- TIME_WINDOW_DAYS = 3 (new post fetch window)
- TRACKING_WINDOW_DAYS = 7 (maximum tracking duration)
- MIN_SCORE = 1 (score per hour threshold)
- MIN_COMMENTS = 0.5 (comments per hour threshold)
- TICKER_THRESHOLD = 2 (minimum ticker mentions)
- DAY_START_HOUR = 9 (9:00 AM UTC boundary)
"""
import logging
import re
import time
from datetime import datetime
from datetime import timezone as dt_timezone
from django.core.management.base import BaseCommand
from django.utils import timezone
from reddit.models import RedditPost, PostSnapshot, TickerMentionSnapshot
from stocks.models import Stock
from reddit.config import RedditScraperConfig
from reddit.utils.scraping import (
    create_scrape_run,
    complete_scrape_run,
    initialize_subreddit_wallstreetbets,
    process_new_post,
    process_existing_post,
    get_scrape_day_start,
    refresh_ticker_aggregates
)

logger = logging.getLogger('reddit')

# Configure simple logging format for this command
# Remove existing handlers to avoid duplicate output
logger.handlers.clear()
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter('%(message)s'))
logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


class Command(BaseCommand):
    help = 'Daily Reddit scraping for r/wallstreetbets ticker mentions'

    # Import configuration from central config
    MIN_SCORE = RedditScraperConfig.MIN_SCORE
    TIME_WINDOW_DAYS = RedditScraperConfig.TIME_WINDOW_DAYS
    TICKER_THRESHOLD = RedditScraperConfig.TICKER_THRESHOLD
    TRACKING_WINDOW_DAYS = RedditScraperConfig.TRACKING_WINDOW_DAYS
    MIN_COMMENTS = RedditScraperConfig.MIN_COMMENTS
    RATE_LIMIT_PAUSE = RedditScraperConfig.RATE_LIMIT_PAUSE
    BATCH_SIZE = RedditScraperConfig.BATCH_SIZE


    def handle(self, *args, **options):
        """
        Execute the test scraping command.

        Searches r/wallstreetbets for the last TIME_WINDOW_DAYS days and counts
        ticker mentions without writing to database.
        Only shows tickers with more than MENTION_THRESHOLD mentions.

        Args:
            *args: Variable length argument list
            **options: Arbitrary keyword arguments
        """
        logger.info('Starting test Reddit scrape...')

        # Create scrape run using utility function
        scrape_run = create_scrape_run(self.TIME_WINDOW_DAYS, self.MIN_SCORE)
        logger.info(f'Created scrape run: {scrape_run.run_id}')

        try:
            # Scrape posts and collect metrics
            posts_count, comments_count = self.scrape_new_posts(scrape_run)
            posts_count, comments_count = self.track_existing_posts(scrape_run)

            # Refresh materialized view before completing scrape run
            logger.info('Refreshing daily ticker aggregate view...')
            refresh_ticker_aggregates()
            logger.info('Daily ticker aggregate view refreshed')

            # Complete scrape run using utility function
            complete_scrape_run(scrape_run, posts_count, comments_count, 'completed')
            logger.info(f'Scrape run {scrape_run.run_id} completed')
        except Exception as e:
            logger.error(f'Scrape in reddit_scrape failed: {e}')
            complete_scrape_run(scrape_run, 0, 0, 'failed')
            return



    def scrape_new_posts(self, scrape_run):
        """
        Scrape posts from subreddit and classify them for processing.

        Implements the 2-category classification:
        A) New posts within 3 days, MIN_SCORE: 10 per day, TICKER_THRESHOLD: 2
        B) Existing posts within 7 days,
        A) Existing posts: Update with new snapshots
        B) New posts (≤25h): Create with first snapshot
        C) Late discovery (>25h, high score): Create with synthetic history

        Args:
            time_threshold: Datetime threshold for post age
            scrape_run: ScrapeRun instance to associate posts with

        Returns:
            Tuple of (ticker_counts, ticker_scores, ticker_ratios, pcomments_count, posts_count, tcomments_count)
        """
        # Initialize counters and metrics
        now = datetime.now(dt_timezone.utc)  # Current time (timezone-aware)

        # Calculate time threshold: TIME_WINDOW_DAYS ago, aligned to 9:00 AM
        time_threshold = get_scrape_day_start(now, self.TIME_WINDOW_DAYS)

        posts_count = 0  # Total posts that passed all filters
        posts_ignored_count = 0  # Total posts filtered out
        comments_count = 0  # Total comments from processed posts

        logger.info(f'Fetching posts from Reddit (min score: {self.MIN_SCORE})...')

        # Initialize Reddit API and subreddit
        subreddit = initialize_subreddit_wallstreetbets()
        if not subreddit:
            raise Exception('Failed to initialize r/wallstreetbets subreddit')

        # Fetch and process posts from subreddit
        logger.info('=' * 135)
        logger.info(
            f'{"Title":<50} {"Stick":>6} {"Lock":>6} {"Dist":>11} {"Age":>5} '
            f'{"Score":>8} {"Comm":>7} {"Cross":>7} {"Ratio":>7} {"Ticker":>8}'
        )
        logger.info('=' * 135)

        # Calculate upper threshold: today's scrape day start (9:00 AM)
        upper_threshold = get_scrape_day_start(now, 0)

        for praw_post in subreddit.new(limit=1000):
            post_time = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

            # Stop when we reach posts older than time window
            if post_time < time_threshold:
                logger.info(f'Reached time threshold after processed post nr {posts_count}')
                break

            # Skip posts created after today's scrape day start (9:00 AM)
            # These belong to tomorrow's scrape
            if post_time >= upper_threshold:
                posts_ignored_count += 1
                continue

            # Process post (filter, analyze, save to database)
            if process_new_post(praw_post, now, scrape_run):
                posts_count += 1
            else:
                posts_ignored_count += 1

        logger.info('=' * 135)
        logger.info(f'Total posts analyzed: {posts_count}')

        return posts_count, comments_count


    def track_existing_posts(self, scrape_run):
        """
        Track existing posts not older than TRACKING_WINDOW_DAYS (7 days) that are still active.

        Checks all posts in database and creates snapshots if they meet activity threshold.
        Only posts with MIN_COMMENTS new comments since last snapshot are tracked.
        Checks if snapshot for today (9:00 AM boundary) already exists.

        Args:
            scrape_run: ScrapeRun instance to associate snapshots with

        Returns:
            Tuple of (posts_count, comments_count)
        """
        # Initialize counters and metrics
        now = datetime.now(dt_timezone.utc)

        # Calculate time threshold: TRACKING_WINDOW_DAYS ago, aligned to 9:00 AM
        time_threshold = get_scrape_day_start(now, self.TRACKING_WINDOW_DAYS)

        posts_count = 0
        posts_ignored_count = 0  # Total posts filtered out
        comments_count = 0

        logger.info(f'Tracking existing posts (min comments: {self.MIN_COMMENTS})...')

        # Initialize Reddit API and subreddit
        subreddit = initialize_subreddit_wallstreetbets()
        if not subreddit:
            raise Exception('Failed to initialize r/wallstreetbets subreddit')

        # Get existing posts from database within tracking window
        existing_posts = RedditPost.objects.filter(
            created_utc__gte=time_threshold
        ).select_related('scrape_run')

        logger.info(f'Found {existing_posts.count()} existing posts in database')

        # Process existing posts from database
        logger.info('=' * 105)
        logger.info(
            f'{"Title":<50} {"Delta":>10} {"Snaps":>7} {"Score":>22} {"Comments":>22}'
        )
        logger.info('=' * 105)

        for reddit_post in existing_posts:
            # Fetch current post data from Reddit API
            try:
                praw_post = subreddit._reddit.submission(id=reddit_post.reddit_id)
            except Exception as e:
                logger.error(f'Failed to fetch post {reddit_post.reddit_id}: {e}')
                posts_ignored_count += 1
                continue

            # Process existing post (check activity, create snapshot if needed)
            if process_existing_post(reddit_post, praw_post, now, scrape_run):
                posts_count += 1
            else:
                posts_ignored_count += 1

        logger.info('=' * 105)
        logger.info(f'Total existing posts tracked: {posts_count}')

        return posts_count, comments_count




    def print_results(self, posts_count, ticker_counts, ticker_scores, ticker_ratios, pcomments_count):
        """
        Print scraping results with ticker statistics.

        Args:
            posts_count: Total number of relevant posts analyzed
            ticker_counts: Dictionary of ticker mention counts
            ticker_scores: Dictionary of total scores per ticker
            ticker_ratios: Dictionary of upvote ratios per ticker
            pcomments_count: Dictionary of total comments per ticker (per post)
        """
        # Filter tickers with more than threshold mentions
        filtered_tickers = {ticker: count for ticker, count in ticker_counts.items() if count >= self.MENTION_THRESHOLD}

        logger.info(f'Scraped {posts_count} posts (with score >= {self.MIN_SCORE}) from last {self.TIME_WINDOW_DAYS} days')
        logger.info(f'Tickers mentioned at least {self.MENTION_THRESHOLD} times:')

        if filtered_tickers:
            for ticker, count in sorted(filtered_tickers.items(), key=lambda x: x[1], reverse=True):
                avg_score = ticker_scores[ticker] / ticker_counts[ticker] if ticker_counts[ticker] > 0 else 0
                total_score = ticker_scores[ticker]
                avg_ratio = sum(ticker_ratios[ticker]) / len(ticker_ratios[ticker]) if ticker_ratios[ticker] else 0
                total_comments = pcomments_count[ticker]

                # Calculate controversy indicator (low ratio = controversial)
                controversy = 'CONTROVERSIAL' if avg_ratio < 0.7 and total_comments > 50 else ''

                logger.info(
                    f'  {ticker}: {count} mentions | '
                    f'score: {total_score} (avg: {avg_score:.0f}) | '
                    f'ratio: {avg_ratio:.0%} | '
                    f'comments: {total_comments} '
                    f'{controversy}'
                )
        else:
            logger.info(f'  No tickers found with more than {self.MENTION_THRESHOLD} mentions')
