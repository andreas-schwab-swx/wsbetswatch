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
   - Skips posts already in database (handled by scrape_existing_posts)

2. SCRAPE EXISTING POSTS (last TRACKING_WINDOW_HOURS)
   - Fetches existing posts from database within the tracking window
   - Checks if snapshot for current hour already exists (skip if yes)
   - Calculates delta from last snapshot
   - Filters: MIN_SCORE and MIN_COMMENTS per hour since last snapshot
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
       - Only hours with >= MIN_COMMENTS are included in distribution
       - Marked with is_synthetic=True

   4b. For EXISTING posts (process_existing_post):
       - Only tracked within TRACKING_WINDOW_HOURS from post creation
       - Created when snapshot delta > 1 hour AND new comments exist
       - Distributes NEW score/comments over missing hours since last snapshot
       - Uses NEW comment timestamps for incremental distribution
       - Example: Last snapshot 3h ago, 10 new comments → distributes over 3 hours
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
from reddit.utils.datetime_helpers import get_full_hour
from reddit.utils.scraping import (
    create_scrape_run,
    complete_scrape_run,
    initialize_subreddit_wallstreetbets,
    process_new_post,
    process_existing_post,
    refresh_ticker_aggregates
)

logger = logging.getLogger('reddit')


class Command(BaseCommand):
    help = 'Hourly Reddit scraping for r/wallstreetbets ticker mentions'

    # Import configuration from central config
    TIME_WINDOW_HOURS = RedditScraperConfig.TIME_WINDOW_HOURS
    TRACKING_WINDOW_HOURS = RedditScraperConfig.TRACKING_WINDOW_HOURS
    MIN_COMMENTS = RedditScraperConfig.MIN_COMMENTS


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
        # Create scrape run using utility function
        scrape_run = create_scrape_run()

        try:
            # Scrape posts and collect metrics
            new_posts, new_comments = self.scrape_new_posts(scrape_run)
            existing_posts, existing_comments = self.scrape_existing_posts(scrape_run)

            # Sum up totals
            posts_count = new_posts + existing_posts
            comments_count = new_comments + existing_comments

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
        logger.info('=' * 145)
        logger.info(
            f'{"Reason":16} {"Post-ID":<10} {"Title":<50} '
            f'{"Age":>5}  '
            f'{"Score":>6} '
            f'{"Comm":>5} '
            f'{"Cross":>5} '
            f'{"Ratio":>5}'
        )
        logger.info('=' * 145)

        for praw_post in subreddit.new(limit=1000):
            post_time = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

            # Stop when we reach posts older than TIME_WINDOW_HOURS
            if post_time < time_threshold:
                logger.info(f'Reached time threshold ({self.TIME_WINDOW_HOURS}h) after {posts_count} processed posts')
                break
            
            ## -------------------- ##
            # Process post (all filtering and logging happens in process_new_post)
            success, post_comments = process_new_post(praw_post, now, scrape_run)
            if success:
                posts_count += 1
                comments_count += post_comments
            else:
                posts_ignored_count += 1

        logger.info('=' * 145)
        logger.info(f'Total new posts saved: {posts_count}')
        logger.info(f'Total posts ignored: {posts_ignored_count} (threshold not met or current hour)')

        return posts_count, comments_count


    def scrape_existing_posts(self, scrape_run):
        """
        Scrape existing posts not older than TRACKING_WINDOW_HOURS (168h = 7 days) that are still active.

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
        logger.info('=' * 145)
        logger.info(
            f'{"Reason":16} {"Post-ID":<10} {"Title":<50} '
            f'{"Age":>5}  '
            f'{"Score":>6} '
            f'{"Comm":>5} '
            f'{"Cross":>5} '
            f'{"Ratio":>5}'
        )
        logger.info('=' * 145)

        for reddit_post in existing_posts:
            # Fetch current post data from Reddit API
            try:
                praw_post = subreddit._reddit.submission(id=reddit_post.reddit_id)
            except Exception as e:
                logger.error(f'Failed to fetch post {reddit_post.reddit_id}: {e}')
                posts_ignored_count += 1
                continue

            # Process existing post (check activity, create snapshot if needed)
            success, post_comments = process_existing_post(reddit_post, praw_post, now, scrape_run)
            if success:
                posts_count += 1
                comments_count += post_comments
            else:
                posts_ignored_count += 1

        logger.info('=' * 145)
        logger.info(f'Total existing posts tracked: {posts_count}')

        return posts_count, comments_count
