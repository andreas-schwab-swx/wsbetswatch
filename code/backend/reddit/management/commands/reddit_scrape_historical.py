# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to process historical Reddit posts from PostQueue.

Phase 2 of two-phase import: Processes post IDs collected by reddit_collect_post_ids.py
and creates full post records with synthetic historical snapshots.
"""
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.core.management.base import BaseCommand
from reddit.models import PostQueue, RedditPost
from reddit.config import RedditScraperConfig
from reddit.utils.scraping import (
    create_scrape_run,
    complete_scrape_run,
    initialize_subreddit_wallstreetbets,
    process_new_post,
    get_comments_data,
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
    help = 'Process historical Reddit posts from PostQueue'

    def handle(self, *args, **options):
        """
        Process posts from PostQueue and create full post records.

        Iterates through unprocessed posts in PostQueue.
        For each post: if not in database, call process_new_post to scrape and save it.
        """
        logger.info('Starting historical post processing...')
        logger.info('=' * 80)

        # Get unprocessed posts from queue
        unprocessed_posts = PostQueue.objects.filter(processed=False).order_by('created_utc')
        total_posts = unprocessed_posts.count()

        logger.info(f'Found {total_posts} unprocessed posts in queue')
        logger.info('=' * 80)

        if total_posts == 0:
            logger.info('No unprocessed posts found. Run reddit_collect_post_ids first.')
            return

        # Initialize Reddit API
        subreddit = initialize_subreddit_wallstreetbets()
        if not subreddit:
            logger.error('Failed to initialize r/wallstreetbets subreddit')
            return

        # Create scrape run
        scrape_run = create_scrape_run(time_window_days=365, min_score=10)
        logger.info(f'Created scrape run: {scrape_run.run_id}')
        logger.info('=' * 80)

        # Print header (same as reddit_scrape.py for new posts)
        logger.info(
            f'{"Title":<50} {"Stick":>6} {"Lock":>6} {"Dist":>11} {"Age":>5} '
            f'{"Score":>8} {"Comm":>7} {"Cross":>7} {"Ratio":>7} {"Ticker":>8}'
        )
        logger.info('=' * 135)

        # Iterate through posts
        processed_count = 0
        skipped_count = 0

        for queue_post in unprocessed_posts:
            # Check if post already exists in database
            existing_post = RedditPost.objects.filter(reddit_id=queue_post.reddit_id).first()

            if existing_post:
                # Post already in database - skip
                skipped_count += 1
                continue

            # Fetch post from Reddit API
            try:
                praw_post = subreddit._reddit.submission(id=queue_post.reddit_id)
            except Exception as e:
                logger.error(f'Failed to fetch post {queue_post.reddit_id}: {e}')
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
                # Calculate activity duration in days (full duration, no capping for historical data)
                activity_days = (newest_comment_time - post_time).total_seconds() / 86400
                # Use at least 1 day if there are comments
                activity_days = max(activity_days, 1.0)

                # Log activity period
                logger.info(
                    f'  → {queue_post.reddit_id}: {len(comments_data)} comments, '
                    f'activity: {activity_days:.2f} days, '
                    f'newest: {newest_comment_time.strftime("%Y-%m-%d %H:%M")}'
                )
            else:
                # No comments - use 1 day as minimum
                activity_days = 1.0
                logger.info(f'  → {queue_post.reddit_id}: no comments, using 1 day')

            # Calculate synthetic "now" based on actual post activity period
            now = post_time + timedelta(days=activity_days)

            # Process new post (filter, analyze, save to database)
            if process_new_post(praw_post, now, scrape_run):
                processed_count += 1
                # Mark as processed in queue
                queue_post.processed = True
                queue_post.save()
            else:
                skipped_count += 1

        # Summary
        logger.info('=' * 135)
        logger.info(f'Processed: {processed_count} posts')
        logger.info(f'Skipped: {skipped_count} posts (already in DB or filtered out)')
        logger.info('=' * 135)

        # Complete scrape run
        complete_scrape_run(scrape_run, processed_count, 0, 'completed')
        logger.info(f'Scrape run {scrape_run.run_id} completed')
