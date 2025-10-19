# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to quickly collect Reddit post IDs from multiple sources.

Phase 1 of two-phase import: Collects post IDs without fetching comments.
Can collect from: hot, rising, gilded, top (all/year/month/week), controversial (all/year/month/week)
"""
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.core.management.base import BaseCommand
from reddit.models import PostQueue
from reddit.utils.scraping import initialize_subreddit_wallstreetbets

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
    help = 'Collect Reddit post IDs from multiple sources (hot, top, controversial, etc.)'

    MIN_SCORE = 10


    def handle(self, *args, **options):
        """
        Collect post IDs from Reddit using multiple collection strategies.

        Automatically collects from all sources (hot, top, controversial, etc.)
        without requiring command line arguments.
        """

        # Fixed settings - no parameters needed
        post_limit = 1000

        logger.info('Starting comprehensive post ID collection from all sources...')
        logger.info('=' * 80)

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

        total_collected = 0
        total_duplicates = 0
        total_skipped = 0

        for mode, time_filter, description in strategies:
            logger.info(f'\nCollecting: {description}')
            logger.info('-' * 80)

            collected, duplicates, skipped = self.collect_from_source(
                mode, time_filter, post_limit
            )

            total_collected += collected
            total_duplicates += duplicates
            total_skipped += skipped

            logger.info(f'  Result: {collected} new, {duplicates} duplicates, {skipped} skipped')

        # Final summary
        total_in_queue = PostQueue.objects.filter(processed=False).count()
        logger.info('=' * 80)
        logger.info('COMPREHENSIVE COLLECTION COMPLETED')
        logger.info('=' * 80)
        logger.info(f'Total collected (new): {total_collected}')
        logger.info(f'Total duplicates: {total_duplicates}')
        logger.info(f'Total skipped (low score): {total_skipped}')
        logger.info(f'Total in queue (unprocessed): {total_in_queue}')
        logger.info('=' * 80)
        logger.info('Next: Run reddit_scrape_historical to process')


    def collect_from_source(self, mode, time_filter, limit):
        """
        Collect post IDs from a specific Reddit source.

        Args:
            mode: Collection mode (hot, top, controversial, etc.)
            time_filter: Time filter for top/controversial (year, month, etc.)
            limit: Maximum posts to collect

        Returns:
            Tuple of (collected_count, duplicate_count, skipped_count)
        """
        collected = 0
        duplicates = 0
        skipped = 0
        skipped_old = 0

        # Calculate cutoff date (only posts from last 365 days)
        now = datetime.now(dt_timezone.utc)
        cutoff_date = now - timedelta(days=365)

        subreddit = initialize_subreddit_wallstreetbets()
        if not subreddit:
            raise Exception('Failed to initialize r/wallstreetbets subreddit')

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
                return 0, 0, 0

            # Collect post IDs
            for post in posts:
                try:
                    post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

                    # Skip posts older than 365 days
                    if post_time < cutoff_date:
                        skipped_old += 1
                        continue

                    # Skip posts with low score
                    if post.score < self.MIN_SCORE:
                        skipped += 1
                        continue

                    # Store post ID
                    PostQueue.objects.create(
                        reddit_id=post.id,
                        created_utc=post_time,
                        score=post.score,
                        title=post.title[:500],
                        processed=False
                    )
                    collected += 1

                except Exception as e:
                    # Likely duplicate (unique constraint on reddit_id)
                    duplicates += 1

        except Exception as e:
            logger.error(f'Error collecting from {mode} ({time_filter}): {e}')

        if skipped_old > 0:
            logger.info(f'  Skipped {skipped_old} posts older than 365 days')

        return collected, duplicates, skipped
