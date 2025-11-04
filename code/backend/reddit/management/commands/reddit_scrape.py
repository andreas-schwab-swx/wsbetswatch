# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Hourly Reddit scraping command for r/wallstreetbets ticker mentions.

This command is designed to run hourly (via cron) and maintains real-time tracking
of posts and ticker mentions with accurate delta calculations.

WORKFLOW OVERVIEW:
==================

1. SCRAPE NEW POSTS (last TIME_WINDOW_HOURS)
   - Fetches posts from Reddit API within the configured time window
   - Filters: MIN_SCORE per hour, MIN_COMMENTS per hour, TICKER_THRESHOLD
   - Processes posts through process_new_post():
     * Post age > 1 hour: Creates synthetic snapshots over post lifetime
     * Post age ≤ 1 hour: Creates single real snapshot
   - Skips posts already in database (handled by track_existing_posts)

2. TRACK EXISTING POSTS (last TRACKING_WINDOW_HOURS)
   - Fetches existing posts from database within the tracking window
   - Checks if snapshot for current hour already exists (skip if yes)
   - Calculates delta from last snapshot
   - Filters: MIN_SCORE and MIN_COMMENTS per hour since last snapshot
   - SMOOTHING_WINDOW_HOURS fallback: If activity insufficient, checks last 12h average
   - Creates new snapshot if activity threshold met:
     * Snapshot delta > 1 hour AND has new comments: Creates incremental synthetic snapshots
     * Snapshot delta = 1 hour: Creates single real snapshot
     * Snapshot delta > 1 hour WITHOUT comments: Skips (post no longer popular)

3. HOURLY SNAPSHOTS:
   - All snapshots are created on hourly boundaries (rounded to full hour)
   - snapshot_datetime field stores the exact hour (e.g., 2025-10-18 14:00:00)
   - Comment saving: Only saves comments within TRACKING_WINDOW_HOURS from post creation
   - Post tracking: Continues for TRACKING_WINDOW_HOURS after creation

4. SYNTHETIC SNAPSHOTS:

   4a. For NEW posts (process_new_post):
       - Created when post age > 1 hour
       - Distributes score/comments over ALL hours since post creation
       - Uses comment timestamps to calculate hourly distribution
       - Example: Post 5h old → creates 5 synthetic snapshots (1 per hour)
       - All hours included (no MIN_COMMENTS threshold per hour)
       - Marked with is_synthetic=True

   4b. For EXISTING posts (process_existing_post):
       - Only tracked within TRACKING_WINDOW_HOURS from post creation
       - Created when snapshot delta > 1 hour AND new comments exist
       - Distributes NEW score/comments over missing hours since last snapshot
       - Uses NEW comment timestamps for incremental distribution
       - Example: Last snapshot 3h ago, 10 new comments → distributes over 3 hours
       - SMOOTHING_WINDOW_HOURS: Falls back to 12h average if hourly activity insufficient
       - If no new comments over multiple hours → post skipped (no longer popular)
       - Marked with is_synthetic=True

5. DATA REFRESH:
   - Refreshes hourly ticker aggregate materialized view after scraping
   - Ensures aggregated statistics are up-to-date
   - Runs before completing scrape run

CONFIGURATION:
==============
All configuration from RedditScraperConfig:
- TIME_WINDOW_HOURS = 72 (new post fetch window, ~3 days)
- TRACKING_WINDOW_HOURS = 168 (maximum tracking duration, ~7 days)
- SMOOTHING_WINDOW_HOURS = 12 (fallback window for activity calculation)
- MIN_SCORE = 5 (score per hour threshold)
- MIN_COMMENTS = 3 (comments per hour threshold)
- TICKER_THRESHOLD = 2 (minimum ticker mentions)
"""
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.core.management.base import BaseCommand
from reddit.models import RedditPost
from reddit.config import RedditScraperConfig
from reddit.utils.scraping import (
    create_scrape_run,
    complete_scrape_run,
    initialize_subreddit_wallstreetbets,
    process_new_post,
    process_existing_post,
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
    help = 'Hourly Reddit scraping for r/wallstreetbets ticker mentions'

    # Import configuration from central config
    TIME_WINDOW_HOURS = RedditScraperConfig.TIME_WINDOW_HOURS
    TRACKING_WINDOW_HOURS = RedditScraperConfig.TRACKING_WINDOW_HOURS
    SMOOTHING_WINDOW_HOURS = RedditScraperConfig.SMOOTHING_WINDOW_HOURS
    MIN_SCORE = RedditScraperConfig.MIN_SCORE
    MIN_COMMENTS = RedditScraperConfig.MIN_COMMENTS
    TICKER_THRESHOLD = RedditScraperConfig.TICKER_THRESHOLD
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
        scrape_run = create_scrape_run()
        logger.info(f'Created scrape run: {scrape_run.run_id}')

        try:
            # Scrape posts and collect metrics
            posts_count, comments_count = self.scrape_new_posts(scrape_run)
            posts_count, comments_count = self.track_existing_posts(scrape_run)

            # Refresh materialized view before completing scrape run
            logger.info('Refreshing hourly ticker aggregate view...')
            refresh_ticker_aggregates()
            logger.info('Hourly ticker aggregate view refreshed')

            # Complete scrape run using utility function
            complete_scrape_run(scrape_run, posts_count, comments_count, 'completed')
            logger.info(f'Scrape run {scrape_run.run_id} completed')
        except Exception as e:
            logger.error(f'Scrape in reddit_scrape failed: {e}')
            complete_scrape_run(scrape_run, 0, 0, 'failed')
            return



    def scrape_new_posts(self, scrape_run):
        """
        Scrape new posts from last TIME_WINDOW_HOURS (72h).

        Fetches posts created within the last 72 hours but excludes posts
        from the current hour (which belong to the next scrape run).

        Posts must meet activity thresholds (MIN_SCORE/h, MIN_COMMENTS/h,
        TICKER_THRESHOLD) to be saved to database.

        Args:
            scrape_run: ScrapeRun instance to associate posts with

        Returns:
            Tuple of (posts_count, comments_count)
        """
        # Initialize counters
        now = datetime.now(dt_timezone.utc)

        # Current hour start (e.g., 14:00:00) - posts from this hour are excluded
        current_hour = now.replace(minute=0, second=0, microsecond=0)

        # Time threshold: TIME_WINDOW_HOURS (72h) ago
        time_threshold = now - timedelta(hours=self.TIME_WINDOW_HOURS)

        posts_count = 0
        posts_ignored_count = 0
        comments_count = 0

        logger.info(f'Fetching new posts from last {self.TIME_WINDOW_HOURS}h (excluding current hour)...')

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

        for praw_post in subreddit.new(limit=1000):
            post_time = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

            # Stop when we reach posts older than TIME_WINDOW_HOURS
            if post_time < time_threshold:
                logger.info(f'Reached time threshold ({self.TIME_WINDOW_HOURS}h) after {posts_count} processed posts')
                break

            # Skip posts from current hour (belong to next scrape)
            if post_time >= current_hour:
                posts_ignored_count += 1
                continue

            # Process post (check thresholds, analyze, save to database)
            if process_new_post(praw_post, now, scrape_run):
                posts_count += 1
            else:
                posts_ignored_count += 1

        logger.info('=' * 135)
        logger.info(f'Total new posts saved: {posts_count}')
        logger.info(f'Total posts ignored: {posts_ignored_count} (threshold not met or current hour)')

        return posts_count, comments_count


    def track_existing_posts(self, scrape_run):
        """
        Track existing posts not older than TRACKING_WINDOW_HOURS (168h = 7 days) that are still active.

        Checks all posts in database and creates hourly snapshots if they meet activity threshold.
        Only posts with sufficient activity since last snapshot are tracked.
        Checks if snapshot for current hour already exists.

        Args:
            scrape_run: ScrapeRun instance to associate snapshots with

        Returns:
            Tuple of (posts_count, comments_count)
        """
        # Initialize counters and metrics
        now = datetime.now(dt_timezone.utc)

        # Calculate time threshold: TRACKING_WINDOW_HOURS ago
        time_threshold = now - timedelta(hours=self.TRACKING_WINDOW_HOURS)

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
