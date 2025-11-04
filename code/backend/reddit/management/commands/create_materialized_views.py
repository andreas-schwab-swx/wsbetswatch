# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to create or recreate hourly ticker aggregate materialized view.
"""
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    """
    Create or recreate hourly ticker aggregate materialized view.

    This command drops and recreates the reddit_hourly_ticker_aggregate
    materialized view with hourly snapshot data. Use this during initial
    setup or when the view definition needs to be updated.
    """
    help = 'Create or recreate hourly ticker aggregate materialized view'


    def handle(self, *args, **options):
        """
        Execute the command to create materialized views.

        Args:
            *args: Positional arguments (unused)
            **options: Command options (unused)
        """
        self.stdout.write('Creating hourly ticker aggregate materialized view...')

        with connection.cursor() as cursor:
            # Drop old view name if it exists (for migration)
            self.stdout.write('Dropping old view if present...')
            cursor.execute('DROP MATERIALIZED VIEW IF EXISTS reddit_daily_ticker_aggregate CASCADE;')

            # Drop new view name if it exists
            self.stdout.write('Dropping existing view if present...')
            cursor.execute('DROP MATERIALIZED VIEW IF EXISTS reddit_hourly_ticker_aggregate CASCADE;')

            # Create the materialized view
            self.stdout.write('Creating reddit_hourly_ticker_aggregate view...')
            cursor.execute("""
                CREATE MATERIALIZED VIEW reddit_hourly_ticker_aggregate AS
                SELECT
                    ROW_NUMBER() OVER (ORDER BY tms.snapshot_datetime DESC, tms.stock_id, tms.snapshot_datetime) AS id,
                    tms.stock_id,
                    tms.snapshot_datetime AS snapshot_date,
                    SUM(tms.post_mention_count + tms.comment_mention_count) AS total_mentions,
                    COUNT(DISTINCT tms.post_id) AS posts_count,
                    COALESCE(SUM(ps.score), 0) AS total_score,
                    COALESCE(AVG(ps.score), 0) AS avg_score,
                    COALESCE(SUM(ps.comments_count), 0) AS total_comments,
                    COALESCE(AVG(ps.upvote_ratio), 0) AS avg_upvote_ratio,
                    0 AS mentions_delta,
                    0 AS posts_delta
                FROM
                    reddit_tickermentionsnapshot tms
                LEFT JOIN
                    reddit_postsnapshot ps ON tms.post_id = ps.post_id AND tms.snapshot_datetime = ps.snapshot_datetime
                GROUP BY
                    tms.stock_id, tms.snapshot_datetime;
            """)

            # Create indexes
            self.stdout.write('Creating indexes...')
            cursor.execute("""
                CREATE INDEX idx_hourly_ticker_agg_datetime_mentions
                    ON reddit_hourly_ticker_aggregate (snapshot_date DESC, total_mentions DESC);
            """)
            cursor.execute("""
                CREATE INDEX idx_hourly_ticker_agg_stock_datetime
                    ON reddit_hourly_ticker_aggregate (stock_id, snapshot_date);
            """)

            # Populate the view with existing data
            self.stdout.write('Populating view with existing data...')
            cursor.execute('REFRESH MATERIALIZED VIEW reddit_hourly_ticker_aggregate;')

            # Get row count
            cursor.execute('SELECT COUNT(*) FROM reddit_hourly_ticker_aggregate;')
            count = cursor.fetchone()[0]

            self.stdout.write(f'View populated with {count} hourly aggregate records')

        self.stdout.write(self.style.SUCCESS('Successfully created and populated hourly ticker aggregate materialized view'))
