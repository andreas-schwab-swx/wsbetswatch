# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to reset all Reddit scraping data.

Deletes all posts, snapshots, scrape runs, and refreshes the materialized view.
Use this to start fresh with clean historical data.
"""
import logging
from django.core.management.base import BaseCommand

logger = logging.getLogger('reddit')


class Command(BaseCommand):
    help = 'Delete all Reddit scraping data to start fresh'


    def add_arguments(self, parser):
        """Add command line arguments."""
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Confirm deletion (required to prevent accidental data loss)'
        )


    def handle(self, *args, **options):
        """
        Delete all Reddit data.

        Args:
            *args: Variable length argument list
            **options: Arbitrary keyword arguments
        """
        from reddit.models import (
            RedditPost, PostSnapshot, PostTickerMentionSnapshot,
            ScrapeRun, DailyTickerAggregate
        )

        if not options['confirm']:
            self.stdout.write(
                self.style.ERROR(
                    'Data deletion requires confirmation. Use --confirm flag.'
                )
            )
            self.stdout.write(
                'This will delete ALL Reddit posts, snapshots, and scrape runs.'
            )
            return

        logger.info('Starting Reddit data reset...')

        # Count records before deletion
        posts_count = RedditPost.objects.count()
        post_snapshots_count = PostSnapshot.objects.count()
        ticker_snapshots_count = PostTickerMentionSnapshot.objects.count()
        scrape_runs_count = ScrapeRun.objects.count()

        logger.info(f'Found:')
        logger.info(f'  - {posts_count} posts')
        logger.info(f'  - {post_snapshots_count} post snapshots')
        logger.info(f'  - {ticker_snapshots_count} ticker mention snapshots')
        logger.info(f'  - {scrape_runs_count} scrape runs')

        # Delete all data (cascades handle related objects)
        logger.info('Deleting all Reddit posts and related data...')
        RedditPost.objects.all().delete()

        logger.info('Deleting all scrape runs...')
        ScrapeRun.objects.all().delete()

        logger.info('Data deletion completed')

        # Refresh materialized view (will be empty now)
        logger.info('Refreshing materialized view...')
        try:
            DailyTickerAggregate.refresh()
            logger.info('Materialized view refreshed')
        except Exception as e:
            logger.warning(f'Could not refresh materialized view (might be empty): {e}')

        logger.info('Reddit data reset completed successfully')
        logger.info('You can now run reddit_scrape_historical to start fresh')

        self.stdout.write(
            self.style.SUCCESS(
                f'Successfully deleted {posts_count} posts and all related data'
            )
        )
