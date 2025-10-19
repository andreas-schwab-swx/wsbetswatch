# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Daily Reddit scraping command for r/wallstreetbets ticker mentions.

This command is designed to run daily (via cron) and maintains real-time tracking
of posts and ticker mentions with accurate delta calculations.

WORKFLOW OVERVIEW:
==================

1. FETCH POSTS FROM REDDIT
   - Fetches posts from last TIME_WINDOW_DAYS (default: 3 days) using Reddit API
   - Applies MIN_SCORE filter (default: 10) to focus on relevant posts

2. CLASSIFY POSTS INTO THREE CATEGORIES:

   A) EXISTING POSTS (already in database):
      → Update with new snapshot
      → Calculate accurate deltas from previous snapshot
      → Set is_synthetic=False (real data)

   B) NEW POSTS (≤25 hours old, not in database):
      → Create post in database
      → Create first snapshot with Delta=0 (no baseline)
      → Set is_synthetic=False (real data)
      → Rationale: New posts within 25h window are captured immediately

   C) LATE DISCOVERY (>25h old, not in database, high score):
      → Post was initially below MIN_SCORE, now viral
      → Create post in database
      → Generate SYNTHETIC historical snapshots (Beta distribution)
         - Uses comment timestamps for accurate historical reconstruction
         - Distributes score/comments over time using statistical model
         - Set is_synthetic=True for historical snapshots
      → Create current snapshot with real data (is_synthetic=False)
      → Rationale: Better to have interpolated history than no data

   D) IGNORED POSTS (old, not in DB, low score):
      → Skip completely
      → Would have incorrect deltas without history

3. ACTIVITY-BASED TRACKING (posts older than TIME_WINDOW_DAYS):
   - Posts beyond 3-day window are checked from database
   - Only continue tracking if MIN_DAILY_COMMENTS threshold is met
   - Maximum tracking duration: TRACKING_WINDOW_DAYS (7 days)
   - Analysis shows 98% of posts are inactive after 1-2 days

4. DELTA CALCULATION STRATEGY:
   - First snapshot: Delta = 0 (no comparison baseline)
   - Subsequent snapshots: Delta = current - previous snapshot
   - Synthetic snapshots: Calculated from interpolated values
   - Real snapshots: Calculated from actual Reddit data

5. DATA QUALITY FLAGS:
   - is_synthetic=True: Interpolated historical data (Beta distribution)
   - is_synthetic=False: Real snapshot from Reddit API
   - Allows filtering and analysis based on data quality

6. TICKER MENTION TRACKING:
   - Searches post title, content AND all comments
   - Comments are fetched using post.comments.replace_more(limit=0)
   - Separates post_mention_count vs comment_mention_count
   - Only creates snapshots if total mentions >= MENTION_THRESHOLD (2)
   - Provides visibility into where discussion happens (post vs comments)

7. SCRAPE DAY DEFINITION (9:00 AM Boundary):
   - Scrape day = the date when scrape runs at 9:00 AM
   - Scrape captures all activity from previous 9:00 AM to current 9:00 AM
   - Comments assigned to scrape day based on 9:00 AM boundary:
     * Scrape runs Oct 14 at 9:00 AM → Scrape Day = Oct 14
     * Comment at Oct 13 12:00 → belongs to Oct 14 scrape day
     * Comment at Oct 14 08:00 → belongs to Oct 14 scrape day (before 9:00!)
     * Comment at Oct 14 09:00 → belongs to Oct 15 scrape day (at/after 9:00)
   - Example: Post created Oct 13 12:00
     * Oct 14 scrape (9:00 AM): snapshot for Oct 14 with comments from Oct 13 12:00 to Oct 14 09:00
     * Oct 15 scrape (9:00 AM): snapshot for Oct 15 with comments from Oct 14 09:00 to Oct 15 09:00
   - This ensures consistency between daily and historical scraping

EXAMPLE SCENARIOS:
==================

Scenario A: Normal Daily Post
  Day 1, 10:00: Post created (score=15)
    → reddit_scrape at 11:00: Create post, snapshot (delta=0, is_synthetic=False)
  Day 2, 11:00: reddit_scrape runs
    → Update: Create snapshot (delta=calculated, is_synthetic=False)
  Day 3, 11:00: reddit_scrape runs
    → Update: Create snapshot (delta=calculated, is_synthetic=False)

Scenario B: Late Viral Post
  Day 1: Post created (score=5, below MIN_SCORE=10)
    → reddit_scrape: Ignored (too low)
  Day 2: Post goes viral (score=500)
    → reddit_scrape finds it (>25h old, not in DB, score>HIGH_SCORE_THRESHOLD)
    → Create post in DB
    → Generate synthetic snapshots for Day 1 (is_synthetic=True)
    → Create real snapshot for Day 2 (is_synthetic=False)
  Day 3: Continue normal tracking

Scenario C: Stale Post
  Day 5: Post has <10 new comments yesterday
    → Activity check: Skip (below MIN_DAILY_COMMENTS)
    → No snapshot created
    → Post drops out of tracking

CONFIGURATION:
==============
See class constants below for thresholds and filters.
All filters are documented inline with rationale.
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
    get_cutoff_datetime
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
            
            # Print results
            #self.print_results(posts_count, ticker_counts, ticker_scores, ticker_ratios, pcomments_count)

            # Complete scrape run using utility function
            complete_scrape_run(scrape_run, posts_count, comments_count, 'completed')
            logger.info(f'Scrape run {scrape_run.run_id} completed')
        except Exception as e:
            logger.error(f'Scrape in reddit_scrape failed: {e}')
            complete_scrape_run(scrape_run, 0, 0, 'failed')
            return

        # Refresh materialized view using utility function
        #logger.info('Refreshing daily ticker aggregate view...')
        #refresh_ticker_aggregates()
        #logger.info('Daily ticker aggregate view refreshed')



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
        time_threshold = get_cutoff_datetime(now, -self.TIME_WINDOW_DAYS)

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

        for praw_post in subreddit.new(limit=1000):
            post_time = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

            # Stop when we reach posts older than time window
            if post_time < time_threshold:
                logger.info(f'Reached time threshold after processed post nr {posts_count}')
                break

            # Process post (filter, analyze, save to database)
            if process_new_post(praw_post, now, scrape_run):
                posts_count += 1
            else:
                posts_ignored_count += 1

        logger.info('=' * 135)
        logger.info(f'Total posts analyzed: {posts_count}')

        return posts_count, comments_count



    def delete_all_but_first_snapshots(self):
        """
        Delete all snapshots except the first one for each post.

        This is used for testing to reset snapshot data while keeping the initial
        snapshot for each post.

        Returns:
            int: Number of snapshots deleted
        """
        from reddit.models import PostSnapshot, TickerMentionSnapshot

        # Get all posts
        posts = RedditPost.objects.all()
        total_deleted = 0

        for post in posts:
            # Get all snapshots for this post, ordered by snapshot_date
            post_snapshots = PostSnapshot.objects.filter(post=post).order_by('snapshot_date')

            if post_snapshots.count() > 1:
                # Keep first, delete rest
                first_snapshot = post_snapshots.first()
                snapshots_to_delete = post_snapshots.exclude(id=first_snapshot.id)
                deleted_count = snapshots_to_delete.count()
                snapshots_to_delete.delete()
                total_deleted += deleted_count

            # Do the same for TickerMentionSnapshots
            ticker_snapshots = TickerMentionSnapshot.objects.filter(post=post).order_by('snapshot_date')

            if ticker_snapshots.count() > 1:
                first_ticker = ticker_snapshots.first()
                ticker_to_delete = ticker_snapshots.exclude(id=first_ticker.id)
                deleted_count = ticker_to_delete.count()
                ticker_to_delete.delete()
                total_deleted += deleted_count

        logger.info(f'Deleted {total_deleted} snapshots (kept first snapshot for each post)')
        return total_deleted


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
        # TESTING: Delete all snapshots except first one for each post
        self.delete_all_but_first_snapshots()

        # Initialize counters and metrics
        now = datetime.now(dt_timezone.utc)

        # Calculate time threshold: TRACKING_WINDOW_DAYS ago, aligned to 9:00 AM
        time_threshold = get_cutoff_datetime(now, -self.TRACKING_WINDOW_DAYS)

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
