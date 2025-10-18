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
from datetime import datetime, timedelta, date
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
    process_post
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
        time_threshold = now - timedelta(days=self.TIME_WINDOW_DAYS) # Calculate time threshold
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

        for post in subreddit.new(limit=1000):
            post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

            # Stop when we reach posts older than time window
            if post_time < time_threshold:
                logger.info(f'Reached time threshold after processed post nr {posts_count}')
                break

            # Process post (filter, analyze, save to database)
            if process_post(post, now, scrape_run):
                posts_count += 1
            else:
                posts_ignored_count += 1

        logger.info('=' * 135)
        logger.info(f'Total posts analyzed: {posts_count}')

        return posts_count, comments_count

        # for post in subreddit.new(limit=1000):
        #     processed_count += 1

        #     # Show progress every 50 posts fetched
        #     if processed_count % 50 == 0:
        #         logger.info(f'Fetched {processed_count} posts, processing {posts_count} relevant posts...')

        #     post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

        #     # Stop when we reach posts older than time window (posts are sorted chronologically)
        #     if post_time < time_threshold:
        #         logger.info(f'Reached time threshold at post {processed_count}, stopping fetch')
        #         break

        #     # Skip posts with low score
        #     if post.score < self.MIN_SCORE:
        #         continue

        #     posts_count += 1
        #     tcomments_count += post.num_comments

        #     # Calculate post age in hours
        #     post_age_hours = (now - post_time).total_seconds() / 3600

        #     # Check if post exists in database
        #     existing_post = RedditPost.objects.filter(reddit_id=post.id).first()

        #     # CLASSIFY AND ROUTE to appropriate handler
        #     if existing_post:
        #         # A) EXISTING POST - Update with new snapshot
        #         self.create_post_snapshot(existing_post, post, scrape_run)
        #         analyze_ticker_mentions(
        #             existing_post, post, scrape_run,
        #             find_ticker_mentions, self.create_ticker_mention_snapshot,
        #             self.MENTION_THRESHOLD
        #         )
        #         existing_count += 1

        #     elif post_age_hours <= self.NEW_POST_THRESHOLD_HOURS:
        #         # B) NEW POST - Create with first snapshot (Delta=0)
        #         process_post(
        #             post, scrape_run,
        #             synthetic=False,
        #             find_ticker_mentions_func=find_ticker_mentions,
        #             create_post_snapshot_func=self.create_post_snapshot,
        #             create_ticker_snapshot_func=self.create_ticker_mention_snapshot,
        #             mention_threshold=self.MENTION_THRESHOLD
        #         )
        #         new_count += 1

        #     elif post.score >= self.HIGH_SCORE_THRESHOLD:
        #         # C) LATE DISCOVERY - Create with synthetic history
        #         logger.info(f'Late discovery: Post {post.id} (score={post.score}) - generating synthetic history')
        #         snapshots_created = process_post(post, scrape_run, synthetic=True)
        #         logger.info(f'Late discovery post {post.id} processed: {snapshots_created} snapshots created')
        #         late_discovery_count += 1

        #     else:
        #         # D) IGNORE - Old, not in DB, low score (would have incorrect deltas)
        #         ignored_count += 1
        #         continue

        #     # Collect metrics for reporting (only for processed posts)
        #     text_to_search = f"{post.title} {post.selftext}"
        #     for ticker in get_ticker_list():
        #         mentions = find_ticker_mentions(text_to_search, ticker)
        #         if len(mentions) > 0:
        #             ticker_counts[ticker] += len(mentions)
        #             ticker_scores[ticker] += post.score
        #             ticker_ratios[ticker].append(post.upvote_ratio)
        #             pcomments_count[ticker] += post.num_comments

        #     # Rate limiting
        #     if posts_count % self.BATCH_SIZE == 0:
        #         logger.info(f'Processed {posts_count} posts, pausing for {self.RATE_LIMIT_PAUSE}s (rate limit)...')
        #         time.sleep(self.RATE_LIMIT_PAUSE)

        # logger.info(f'Scrape completed: {posts_count} posts processed from {processed_count} fetched')
        # logger.info(f'  Existing: {existing_count} | New: {new_count} | Late Discovery: {late_discovery_count} | Ignored: {ignored_count}')

        return ticker_counts, ticker_scores, ticker_ratios, pcomments_count, posts_count, tcomments_count


    def track_active_older_posts(self, scrape_run):
        """
        Track posts older than TIME_WINDOW_DAYS (3 days) that are still active.

        Posts aged 4-7 days are only tracked if they have MIN_DAILY_COMMENTS
        new comments since last snapshot.

        Args:
            reddit: Reddit API instance
            scrape_run: ScrapeRun instance

        Returns:
            int: Number of active older posts tracked
        """

        # Calculate age range: 4-7 days old (older than TIME_WINDOW_DAYS, within TRACKING_WINDOW_DAYS)
        now = timezone.now()
        min_age = now - timedelta(days=self.TRACKING_WINDOW_DAYS)  # 7 days ago
        max_age = now - timedelta(days=self.TIME_WINDOW_DAYS)      # 3 days ago

        # Get posts from DB that are 4-7 days old
        old_posts = RedditPost.objects.filter(
            created_utc__gte=min_age,
            created_utc__lt=max_age
        )

        tracked_count = 0
        skipped_count = 0

        logger.info(f'Found {old_posts.count()} posts aged 4-7 days in database')

        # Initialize Reddit API using utility function
        reddit = initialize_reddit()
        if not reddit:
            raise Exception('Failed to initialize reddit')
        
        for db_post in old_posts:
            try:
                # Get last snapshot to check comment growth
                last_snapshot = PostSnapshot.objects.filter(
                    post=db_post
                ).order_by('-snapshot_date').first()

                if not last_snapshot:
                    logger.warning(f'Post {db_post.reddit_id} has no snapshots, skipping')
                    skipped_count += 1
                    continue

                # Fetch current post data from Reddit
                reddit_post = reddit.submission(id=db_post.reddit_id)

                # Calculate comment delta since last snapshot
                comments_delta = reddit_post.num_comments - last_snapshot.comments_count

                # Calculate days since last snapshot
                today = timezone.now().date()
                days_since_snapshot = (today - last_snapshot.snapshot_date).days

                # Check if last snapshot was synthetic (from historical scrape)
                snapshot_type = 'synthetic' if last_snapshot.is_synthetic else 'real'

                if comments_delta >= self.MIN_DAILY_COMMENTS:
                    # Post is still active - update it
                    logger.info(
                        f'Post {db_post.reddit_id} active [{snapshot_type}]: '
                        f'{last_snapshot.comments_count} -> {reddit_post.num_comments} comments '
                        f'(+{comments_delta} over {days_since_snapshot} day(s)), updating'
                    )
                    self.create_post_snapshot(db_post, reddit_post, scrape_run)
                    analyze_ticker_mentions(
                        db_post, reddit_post, scrape_run,
                        find_ticker_mentions, self.create_ticker_mention_snapshot,
                        self.MENTION_THRESHOLD
                    )
                    tracked_count += 1
                else:
                    # Post is inactive - skip
                    logger.debug(
                        f'Post {db_post.reddit_id} inactive [{snapshot_type}]: '
                        f'{last_snapshot.comments_count} -> {reddit_post.num_comments} comments '
                        f'(+{comments_delta} over {days_since_snapshot} day(s)), skipping'
                    )
                    skipped_count += 1

            except Exception as e:
                logger.error(f'Error tracking old post {db_post.reddit_id}: {e}')
                skipped_count += 1
                continue

        logger.info(f'Activity tracking: {tracked_count} active, {skipped_count} inactive/skipped')
        return tracked_count


    def create_post_snapshot(self, reddit_post, post, scrape_run):
        """
        Create or update daily snapshot for a post with delta calculations.

        Args:
            reddit_post: RedditPost model instance
            post: Reddit post object from PRAW
            scrape_run: ScrapeRun instance
        """
        snapshot_date = timezone.now().date()

        # Get previous snapshot to calculate deltas
        previous_snapshot = PostSnapshot.objects.filter(
            post=reddit_post
        ).order_by('-snapshot_date').first()

        # Calculate deltas
        if previous_snapshot:
            score_delta = post.score - previous_snapshot.score
            comments_delta = post.num_comments - previous_snapshot.comments_count
        else:
            # First snapshot: deltas are the current values
            score_delta = post.score
            comments_delta = post.num_comments

        # Create or update snapshot for today
        PostSnapshot.objects.update_or_create(
            post=reddit_post,
            snapshot_date=snapshot_date,
            defaults={
                'scrape_run': scrape_run,
                'score': post.score,
                'comments_count': post.num_comments,
                'upvote_ratio': post.upvote_ratio,
                'score_delta': score_delta,
                'comments_delta': comments_delta,
            }
        )


    def create_ticker_mention_snapshot(self, reddit_post, ticker, post_mention_count, comment_mention_count, scrape_run):
        """
        Create or update daily snapshot for a ticker mention in a post.

        Args:
            reddit_post: RedditPost model instance
            ticker: Ticker symbol string
            post_mention_count: Number of mentions in post title/content
            comment_mention_count: Number of mentions in comments
            scrape_run: ScrapeRun instance
        """
        snapshot_date = timezone.now().date()

        # Get stock instance
        try:
            stock = Stock.objects.get(symbol=ticker)
        except Stock.DoesNotExist:
            logger.warning(f'Stock {ticker} not found in database')
            return

        # Get previous snapshot to calculate deltas
        previous_snapshot = TickerMentionSnapshot.objects.filter(
            post=reddit_post,
            stock=stock
        ).order_by('-snapshot_date').first()

        # Calculate deltas
        if previous_snapshot:
            post_mention_delta = post_mention_count - previous_snapshot.post_mention_count
            comment_mention_delta = comment_mention_count - previous_snapshot.comment_mention_count
        else:
            # First snapshot: deltas are the current values
            post_mention_delta = post_mention_count
            comment_mention_delta = comment_mention_count

        # Create or update snapshot for today
        TickerMentionSnapshot.objects.update_or_create(
            post=reddit_post,
            stock=stock,
            snapshot_date=snapshot_date,
            defaults={
                'scrape_run': scrape_run,
                'post_mention_count': post_mention_count,
                'comment_mention_count': comment_mention_count,
                'post_mention_delta': post_mention_delta,
                'comment_mention_delta': comment_mention_delta,
            }
        )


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
