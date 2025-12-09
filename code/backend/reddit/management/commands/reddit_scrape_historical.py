# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Historical Reddit scraping command for r/wallstreetbets ticker mentions.

This command collects and processes historical posts in a single unified workflow.

WORKFLOW OVERVIEW:
==================

1. COLLECT POST IDS (Phase 1):
   - Fetches post IDs from multiple sources (hot, rising, top, controversial)
   - Multiple time filters: all, year, month, week
   - Filters posts older than HISTORICAL_TIME_WINDOW_DAYS
   - Stores post IDs in memory (no database storage)
   - Deduplicates across all sources using seen_ids set

2. PROCESS HISTORICAL POSTS (Phase 2):
   - Processes collected posts from memory
   - For each post:
     * Check if already in database → skip if exists
     * Fetch full post data from Reddit API
     * Calculate activity period based on real comment timestamps
     * Use process_new_post() with synthetic "now" time
   - Saves to database only if all filters pass

3. ACTIVITY PERIOD CALCULATION:
   - Fetches all comments for the post (max 1000)
   - Finds newest comment timestamp within first 1000 comments
   - Calculates: activity_hours = (newest_comment - post_created) / 3600
   - Limits activity to TRACKING_WINDOW_HOURS from config
   - Example: Post with comments over max period → activity capped at TRACKING_WINDOW_HOURS

4. SYNTHETIC "NOW" TIME:
   - Instead of using today's date, calculates: now = post_created + activity_hours
   - This ensures filters work correctly for historical posts
   - Example: Post created Jan 15, activity 5 days → now = Jan 20
   - Allows process_new_post() to create realistic synthetic snapshots

5. SYNTHETIC SNAPSHOTS:
   - process_new_post() creates snapshots via create_post_snapshots()
   - Uses real comment timestamps to calculate activity distribution per hour
   - Score/comments distributed proportionally across active hours
   - Limited to TRACKING_WINDOW_HOURS from config
   - Marked with is_synthetic=True

6. FILTERING:
   - Same filters as daily scraping: MIN_SCORE per hour, MIN_COMMENTS per hour
   - But calculated over activity period, not today
   - Posts that don't meet thresholds are skipped
   - TICKER_THRESHOLD still applies

7. DATA REFRESH:
   - Refreshes hourly ticker aggregate materialized view after processing
   - Ensures aggregated statistics include historical data
   - Runs before completing scrape run

UNIFIED WORKFLOW BENEFITS:
===========================
- Single command execution: Collection and processing in one go
- No database storage for intermediate data (memory-efficient)
- Deduplication across all collection sources
- Historical posts from HISTORICAL_TIME_WINDOW_DAYS only
- Uses RedditScraperConfig constants for consistency

CONFIGURATION:
==============
Uses RedditScraperConfig for consistency with daily scraping:
- MIN_SCORE: Score per hour threshold (also used for collection filtering)
- MIN_COMMENTS: Comments per hour threshold
- TICKER_THRESHOLD: Minimum ticker mentions required
- TRACKING_WINDOW_HOURS: Maximum tracking period for posts
- HISTORICAL_TIME_WINDOW_DAYS: Time window for historical data collection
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
    get_comments_data,
    refresh_ticker_aggregates
)

logger = logging.getLogger('reddit')


class Command(BaseCommand):
    help = 'Collect and process historical Reddit posts from r/wallstreetbets'

    def handle(self, *args, **options):
        """
        Collect post IDs and process them in one go.

        Phase 1: Collect post IDs from multiple sources
        Phase 2: Process collected posts
        """
        logger.info('Starting historical post collection and processing...')
        logger.info('=' * 80)

        # Initialize Reddit API
        subreddit = initialize_subreddit_wallstreetbets()
        if not subreddit:
            logger.error('Failed to initialize r/wallstreetbets subreddit')
            return

        # Phase 1: Collect post IDs
        logger.info('PHASE 1: Collecting post IDs from Reddit')
        logger.info('=' * 80)

        post_limit = 1000
        collected_posts = self.collect_post_ids(subreddit, post_limit)

        if not collected_posts:
            logger.info('No posts collected.')
            return

        logger.info('=' * 80)
        logger.info(f'PHASE 2: Processing {len(collected_posts)} collected posts')
        logger.info('=' * 80)

        # Create scrape run
        scrape_run = create_scrape_run()
        logger.info(f'Created scrape run: {scrape_run.run_id}')
        logger.info('=' * 80)

        # Print header (same as reddit_scrape.py for new posts)
        logger.info(
            f'{"Title":<50} {"Stick":>6} {"Lock":>6} {"Dist":>11} {"Age":>5} '
            f'{"Score":>8} {"Comm":>7} {"Cross":>7} {"Ratio":>7} {"Ticker":>8}'
        )
        logger.info('=' * 135)

        # Phase 2: Process historical posts
        processed_count, skipped_count = self.reddit_scrape_historical(subreddit, scrape_run, collected_posts)

        # Summary
        logger.info('=' * 135)
        logger.info(f'Processed: {processed_count} posts')
        logger.info(f'Skipped: {skipped_count} posts (already in DB or filtered out)')
        logger.info('=' * 135)

        # Refresh materialized view before completing scrape run
        logger.info('Refreshing hourly ticker aggregate view...')
        refresh_ticker_aggregates()
        logger.info('Hourly ticker aggregate view refreshed')

        # Complete scrape run
        complete_scrape_run(scrape_run, processed_count, 0, 'completed')
        logger.info(f'Scrape run {scrape_run.run_id} completed')


    def collect_post_ids(self, subreddit, post_limit):
        """
        Collect post IDs from multiple Reddit sources.

        Args:
            subreddit: PRAW subreddit instance
            post_limit: Maximum posts to collect per source

        Returns:
            list: List of post dictionaries with reddit_id, created_utc, score, title
        """
        # Define all collection strategies
        strategies = [
            ('hot', None, 'Currently trending posts'),
            ('rising', None, 'Rising posts'),
            ('top', 'year', 'Top posts of the year'),
            ('top', 'month', 'Top posts of the month'),
            ('top', 'week', 'Top posts of the week'),
            ('top', 'all', 'Top posts of all time'),
            ('controversial', 'year', 'Controversial posts of the year'),
            ('controversial', 'month', 'Controversial posts of the month'),
            ('controversial', 'week', 'Controversial posts of the week'),
            ('controversial', 'all', 'Controversial posts of all time'),
        ]

        all_posts = []
        seen_ids = set()
        total_collected = 0
        total_duplicates = 0
        total_skipped = 0

        for mode, time_filter, description in strategies:
            logger.info(f'\nCollecting: {description}')
            logger.info('-' * 80)

            posts, duplicates, skipped = self.collect_from_source(
                subreddit, mode, time_filter, post_limit, seen_ids
            )

            all_posts.extend(posts)
            seen_ids.update(p['reddit_id'] for p in posts)

            total_collected += len(posts)
            total_duplicates += duplicates
            total_skipped += skipped

            logger.info(f'  Result: {len(posts)} new, {duplicates} duplicates, {skipped} skipped')

        logger.info('=' * 80)
        logger.info(f'Total collected (unique): {total_collected}')
        logger.info(f'Total duplicates: {total_duplicates}')
        logger.info(f'Total skipped (low score/old): {total_skipped}')

        return all_posts


    def collect_from_source(self, subreddit, mode, time_filter, limit, seen_ids):
        """
        Collect post IDs from a specific Reddit source.

        Args:
            subreddit: PRAW subreddit instance
            mode: Collection mode (hot, top, controversial, etc.)
            time_filter: Time filter for top/controversial (year, month, etc.)
            limit: Maximum posts to collect
            seen_ids: Set of already collected post IDs to detect duplicates

        Returns:
            Tuple of (posts_list, duplicate_count, skipped_count) where:
                - posts_list: List of post dicts with reddit_id, created_utc, score, title
                - duplicate_count: Number of duplicate posts encountered
                - skipped_count: Number of posts skipped due to filters
        """
        posts_list = []
        duplicates = 0
        skipped = 0
        skipped_old = 0

        # Calculate cutoff date (only posts from HISTORICAL_TIME_WINDOW_DAYS)
        now = datetime.now(dt_timezone.utc)
        cutoff_date = now - timedelta(days=RedditScraperConfig.HISTORICAL_TIME_WINDOW_DAYS)

        try:
            # Get posts based on mode
            if mode == 'hot':
                posts = subreddit.hot(limit=limit)
            elif mode == 'rising':
                posts = subreddit.rising(limit=limit)
            elif mode == 'top':
                posts = subreddit.top(time_filter=time_filter, limit=limit)
            elif mode == 'controversial':
                posts = subreddit.controversial(time_filter=time_filter, limit=limit)
            else:
                logger.warning(f'Unknown mode: {mode}')
                return [], 0, 0

            # Collect post IDs
            for post in posts:
                post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

                # Skip posts older than HISTORICAL_TIME_WINDOW_DAYS
                if post_time < cutoff_date:
                    skipped_old += 1
                    continue

                # Skip posts with low score
                if post.score < RedditScraperConfig.MIN_SCORE:
                    skipped += 1
                    continue

                # Check for duplicates
                if post.id in seen_ids:
                    duplicates += 1
                    continue

                # Add post to list
                posts_list.append({
                    'reddit_id': post.id,
                    'created_utc': post_time,
                    'score': post.score,
                    'title': post.title[:500]
                })

        except Exception as e:
            logger.error(f'Error collecting from {mode} ({time_filter}): {e}')

        if skipped_old > 0:
            logger.info(f'  Skipped {skipped_old} posts older than {RedditScraperConfig.HISTORICAL_TIME_WINDOW_DAYS} days')

        return posts_list, duplicates, skipped


    def reddit_scrape_historical(self, subreddit, scrape_run, collected_posts):
        """
        Process historical posts from collected list.

        Args:
            subreddit: PRAW subreddit instance
            scrape_run: ScrapeRun instance for this scraping session
            collected_posts: List of post dicts with reddit_id, created_utc, score, title

        Returns:
            tuple: (processed_count, skipped_count)
        """
        processed_count = 0
        skipped_count = 0

        for post_data in collected_posts:
            # Check if post already exists in database
            existing_post = RedditPost.objects.filter(reddit_id=post_data['reddit_id']).first()

            if existing_post:
                # Post already in database - skip
                skipped_count += 1
                continue

            # Fetch post from Reddit API
            try:
                praw_post = subreddit._reddit.submission(id=post_data['reddit_id'])
            except Exception as e:
                logger.error(f'Failed to fetch post {post_data["reddit_id"]}: {e}')
                skipped_count += 1
                continue

            # Calculate post activity period based on real comment timestamps
            post_time = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

            # Get comments to analyze activity period
            _, comments_data = get_comments_data(praw_post)

            # Calculate activity duration from comment timestamps
            if comments_data:
                # Find newest comment timestamp
                newest_comment_time = max(comment['created_utc'] for comment in comments_data)
                # Calculate activity duration in hours
                activity_hours = (newest_comment_time - post_time).total_seconds() / 3600
                # Limit to TRACKING_WINDOW_HOURS from config
                activity_hours = min(activity_hours, RedditScraperConfig.TRACKING_WINDOW_HOURS)
                # Use at least 1 hour if there are comments
                activity_hours = max(activity_hours, 1.0)

                # Log activity period
                logger.info(
                    f'  → {post_data["reddit_id"]}: {len(comments_data)} comments, '
                    f'activity: {activity_hours:.1f}h ({activity_hours/24:.1f}d), '
                    f'newest: {newest_comment_time.strftime("%Y-%m-%d %H:%M")}'
                )
            else:
                # No comments - use 1 hour as minimum
                activity_hours = 1.0
                logger.info(f'  → {post_data["reddit_id"]}: no comments, using 1 hour')

            # Calculate synthetic "now" based on actual post activity period
            now = post_time + timedelta(hours=activity_hours)

            # Process new post (filter, analyze, save to database)
            # process_new_post() creates hourly snapshots with synthetic timestamps
            if process_new_post(praw_post, now, scrape_run):
                processed_count += 1
            else:
                skipped_count += 1

        return processed_count, skipped_count
