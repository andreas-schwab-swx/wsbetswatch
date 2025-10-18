# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to scrape historical r/wallstreetbets data.

Creates synthetic daily snapshots for posts from the past using Beta distribution
for score modeling and real comment timestamps for accurate historical analysis.

Uses SyntheticSnapshotGenerator utility class for consistent snapshot generation.
"""
import logging
import time
from datetime import datetime
from datetime import timezone as dt_timezone
from django.core.management.base import BaseCommand
from reddit.models import PostQueue, RedditPost
from reddit.utils import (
    initialize_reddit,
    initialize_subreddit_wallstreetbets,
    create_scrape_run,
    complete_scrape_run,
    refresh_ticker_aggregates,
    process_post,
)

logger = logging.getLogger('reddit')


class Command(BaseCommand):
    help = 'Scrape historical Reddit data and create synthetic daily snapshots'

    MENTION_THRESHOLD = 2
    MIN_SCORE = 10
    MIN_TICKER_LENGTH = 2
    TIME_WINDOW_DAYS = 365  # Look back 1 year
    RATE_LIMIT_PAUSE = 90  # Pause in seconds after batch (90s = safe buffer)
    BATCH_SIZE = 100  # Process N posts before pause (100 posts per 90s)


    def handle(self, *args, **options):
        """
        Execute historical scraping with synthetic snapshot generation.

        Automatically detects if PostQueue has unprocessed posts and processes them.
        Otherwise continues from the oldest post in database by deleting it and re-scraping.
        """
        # Fixed settings - no parameters needed
        self.TIME_WINDOW_DAYS = 365
        post_limit = 400

        # Create scrape run using utility function
        scrape_run = create_scrape_run(self.TIME_WINDOW_DAYS, self.MIN_SCORE)

        try:
            # Check if we have unprocessed posts in queue
            unprocessed_count = PostQueue.objects.filter(processed=False).count()

            if unprocessed_count > 0:
                logger.info(f'Found {unprocessed_count} unprocessed posts in queue, processing from queue...')
                posts_count, tcomments_count = self.process_from_queue(scrape_run)
            else:
                # No queue posts, proceed with regular scraping
                logger.info(f'Starting historical Reddit scrape ({self.TIME_WINDOW_DAYS} days, limit={post_limit})...')

                # Find and delete oldest post (for resumable scraping)
                resume_from = self.prepare_resume_point()
                if resume_from:
                    logger.info(f'Resuming from {resume_from} (oldest post deleted and will be re-scraped)')

                # Calculate time threshold
                if resume_from:
                    # Continue from where we left off
                    time_threshold = resume_from
                else:
                    # Start fresh: begin with today
                    # After this, run reddit_scrape to update today's posts with fresh snapshots
                    time_threshold = datetime.now(dt_timezone.utc)
                    logger.info('First run: starting with posts from today')
                    logger.info('After this, run reddit_scrape to update current posts')

                logger.info(f'Scraping posts older than {time_threshold}')

                # Scrape posts with rate limiting
                posts_count, tcomments_count = self.scrape_historical_posts(
                    time_threshold, scrape_run, post_limit
                )

            # Complete scrape run using utility function
            complete_scrape_run(scrape_run, posts_count, tcomments_count, 'completed')

            # Refresh materialized view using utility function
            refresh_ticker_aggregates()

        except Exception as e:
            logger.error(f'Scrape in reddit_scrape_historical failed: {e}')
            complete_scrape_run(scrape_run, 0, 0, 'failed')
            return


    def process_from_queue(self, scrape_run):
        """
        Process posts from PostQueue instead of fetching from Reddit.

        Fetches unprocessed posts from queue, loads full details from Reddit API,
        creates synthetic snapshots, and marks posts as processed.

        Args:
            scrape_run: ScrapeRun instance

        Returns:
            Tuple of (posts_count, total_comments_count)

        Raises:
            Exception: If Reddit API initialization fails
        """
        # Initialize Reddit API using utility function
        reddit = initialize_reddit()
        if not reddit:
            raise Exception('Failed to initialize Reddit API')

        # Get unprocessed posts from queue
        queue_posts = PostQueue.objects.filter(processed=False).order_by('created_utc')
        total_queue = queue_posts.count()
        logger.info(f'Processing {total_queue} posts from queue...')

        posts_processed = 0
        posts_skipped = 0
        tcomments_count = 0

        for queue_post in queue_posts:
            try:
                # Fetch full post details from Reddit by ID
                submission = reddit.submission(id=queue_post.reddit_id)

                # Skip posts below MIN_SCORE
                if submission.score < self.MIN_SCORE:
                    queue_post.processed = True
                    queue_post.save()
                    posts_skipped += 1
                    continue

                # Process post with synthetic snapshots using unified function
                process_post(submission, scrape_run, synthetic=True)
                tcomments_count += submission.num_comments

                # Mark as processed
                queue_post.processed = True
                queue_post.save()

                posts_processed += 1

                # Progress logging
                if posts_processed % 50 == 0:
                    logger.info(f'Processed {posts_processed}/{total_queue} posts from queue...')

                # Rate limiting
                if posts_processed % self.BATCH_SIZE == 0:
                    logger.info(f'Processed {posts_processed} posts, pausing for {self.RATE_LIMIT_PAUSE}s (rate limit)...')
                    time.sleep(self.RATE_LIMIT_PAUSE)

            except Exception as e:
                logger.error(f'Failed to process queue post {queue_post.reddit_id}: {e}')
                # Don't mark as processed so we can retry later
                continue

        return posts_processed, tcomments_count


    def prepare_resume_point(self):
        """
        Find oldest post in database, delete it and all its snapshots.

        This allows resumable scraping: if interrupted, next run will
        re-scrape the oldest post (ensuring it's complete) and continue.

        Returns:
            datetime: Timestamp to resume from (oldest post's created_utc),
                     or None if no posts in database
        """

        # Find oldest post by created_utc
        oldest_post = RedditPost.objects.order_by('created_utc').first()

        if not oldest_post:
            logger.info('No existing posts found, starting fresh')
            return None

        resume_timestamp = oldest_post.created_utc
        post_id = oldest_post.reddit_id

        logger.info(f'Found oldest post: {post_id} from {resume_timestamp}')
        logger.info('Deleting oldest post and its snapshots to ensure clean re-scraping...')

        # Delete post (cascades to snapshots due to ForeignKey on_delete=CASCADE)
        oldest_post.delete()

        logger.info(f'Deleted post {post_id} and all related data')

        return resume_timestamp




    def scrape_historical_posts(self, time_threshold, scrape_run, post_limit):
        """
        Scrape historical posts and create synthetic daily snapshots.

        Args:
            time_threshold: Datetime threshold for post age
            scrape_run: ScrapeRun instance
            post_limit: Maximum number of posts to process

        Returns:
            Tuple of (posts_count, total_comments_count)
        """
        posts_count = 0
        processed_count = 0
        tcomments_count = 0

        logger.info(f'Fetching historical posts (min score: {self.MIN_SCORE}, limit: {post_limit})...')

        subreddit = initialize_subreddit_wallstreetbets()
        if not subreddit:
            raise Exception('Failed to initialize r/wallstreetbets subreddit')
 
        for post in subreddit.new(limit=post_limit):
            processed_count += 1

            # Progress indicator every 50 posts
            if processed_count % 50 == 0:
                logger.info(f'Fetched {processed_count} posts, processing {posts_count} relevant posts...')

            post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

            # Skip posts newer than time threshold (we want older posts)
            if post_time >= time_threshold:
                continue

            # Skip posts with low score
            if post.score < self.MIN_SCORE:
                continue

            posts_count += 1
            tcomments_count += post.num_comments

            # Process post with synthetic snapshots using unified function
            try:
                process_post(post, scrape_run, synthetic=True)
            except Exception as e:
                logger.error(f'Failed to process post {post.id}: {e}')
                continue

            # Rate limiting: pause after batch
            if posts_count % self.BATCH_SIZE == 0:
                logger.info(f'Processed {posts_count} posts, pausing for {self.RATE_LIMIT_PAUSE}s (rate limit)...')
                time.sleep(self.RATE_LIMIT_PAUSE)

        logger.info(f'Historical scrape completed: {posts_count} posts processed from {processed_count} fetched')
        return posts_count, tcomments_count
