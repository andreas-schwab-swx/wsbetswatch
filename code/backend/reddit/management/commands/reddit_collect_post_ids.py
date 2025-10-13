# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to quickly collect Reddit post IDs.

Phase 1 of two-phase import: Collects post IDs without fetching comments.
This is very fast (1000 posts per API call) and allows building a complete
queue of posts to process later.
"""
import praw
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.core.management.base import BaseCommand
from django.conf import settings

logger = logging.getLogger('reddit')


class Command(BaseCommand):
    help = 'Collect Reddit post IDs for later processing (fast bulk collection)'

    MIN_SCORE = 10


    def add_arguments(self, parser):
        """Add command line arguments."""
        parser.add_argument(
            '--limit',
            type=int,
            default=100000,
            help='Maximum number of posts to collect (default: 100000)'
        )
        parser.add_argument(
            '--days',
            type=int,
            default=365,
            help='Number of days to look back (default: 365)'
        )


    def handle(self, *args, **options):
        """
        Collect post IDs from Reddit.

        Args:
            *args: Variable length argument list
            **options: Arbitrary keyword arguments (limit, days)
        """
        from reddit.models import PostQueue

        post_limit = options['limit']
        days_back = options['days']

        logger.info(f'Starting post ID collection (limit={post_limit}, days={days_back})...')

        # Initialize Reddit API
        reddit = self.initialize_reddit()
        if not reddit:
            logger.error('Failed to connect to Reddit')
            return

        # Get r/wallstreetbets
        subreddit = reddit.subreddit('wallstreetbets')

        # Calculate time threshold
        time_threshold = datetime.now(dt_timezone.utc) - timedelta(days=days_back)
        logger.info(f'Collecting posts newer than {time_threshold}')

        # Collect post IDs
        collected_count = 0
        skipped_count = 0
        duplicate_count = 0
        too_old_count = 0

        logger.info('Fetching posts from Reddit (this is fast, no comment loading)...')

        try:
            for post in subreddit.new(limit=post_limit):
                post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

                # Stop if post is too old
                if post_time < time_threshold:
                    too_old_count += 1
                    if too_old_count >= 100:  # Stop after 100 too-old posts in a row
                        logger.info(f'Reached posts older than {days_back} days, stopping')
                        break
                    continue

                # Reset too_old counter when we find a recent post
                too_old_count = 0

                # Skip posts with low score
                if post.score < self.MIN_SCORE:
                    skipped_count += 1
                    continue

                # Store post ID
                try:
                    PostQueue.objects.create(
                        reddit_id=post.id,
                        created_utc=post_time,
                        score=post.score,
                        title=post.title[:500],
                        processed=False
                    )
                    collected_count += 1

                    # Progress indicator every 1000 posts
                    if collected_count % 1000 == 0:
                        logger.info(f'Collected {collected_count} post IDs...')

                except Exception as e:
                    # Likely duplicate
                    duplicate_count += 1

        except KeyboardInterrupt:
            logger.warning('Collection interrupted by user')
        except Exception as e:
            logger.error(f'Error during collection: {e}')

        # Summary
        total_in_queue = PostQueue.objects.filter(processed=False).count()
        logger.info('=' * 80)
        logger.info(f'Post ID collection completed:')
        logger.info(f'  - Collected: {collected_count} new post IDs')
        logger.info(f'  - Skipped (low score): {skipped_count}')
        logger.info(f'  - Duplicates: {duplicate_count}')
        logger.info(f'  - Total in queue (unprocessed): {total_in_queue}')
        logger.info('=' * 80)
        logger.info('Next: Run reddit_scrape_historical to process the queue')


    def initialize_reddit(self):
        """
        Initialize Reddit API connection.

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
