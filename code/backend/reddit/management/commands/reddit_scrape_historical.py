# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to scrape historical r/wallstreetbets data.

Creates synthetic daily snapshots for posts from the past using Beta distribution
for score modeling and real comment timestamps for accurate historical analysis.
"""
import re
import praw
import logging
import time
from datetime import datetime, timedelta, date
from datetime import timezone as dt_timezone
from scipy.stats import beta as beta_dist
from django.core.management.base import BaseCommand
from django.conf import settings

logger = logging.getLogger('reddit')


class Command(BaseCommand):
    help = 'Scrape historical Reddit data and create synthetic daily snapshots'

    MENTION_THRESHOLD = 2
    MIN_SCORE = 10
    MIN_TICKER_LENGTH = 2
    TIME_WINDOW_DAYS = 365  # Look back 1 year
    RATE_LIMIT_PAUSE = 90  # Pause in seconds after batch (90s = safe buffer)
    BATCH_SIZE = 100  # Process N posts before pause (100 posts per 90s)

    # Blacklist of common words that are also ticker symbols
    TICKER_BLACKLIST = {
        'BE', 'GO', 'IT', 'OR', 'SO', 'NO', 'UP', 'FOR', 'BY', 'AS', 'HE', 'AM', 'AN', 'DD', 'OP', 'ALL', 'YOU', 'TV', 'PM', 'HAS',
        'ARE', 'PUMP', 'EOD', 'DAY', 'WTF', 'HIT'
    }


    def handle(self, *args, **options):
        """
        Execute historical scraping with synthetic snapshot generation.

        Automatically detects if PostQueue has unprocessed posts and processes them.
        Otherwise continues from the oldest post in database by deleting it and re-scraping.
        """
        from stocks.models import Stock
        from reddit.models import PostQueue

        # Check if we have unprocessed posts in queue
        unprocessed_count = PostQueue.objects.filter(processed=False).count()

        if unprocessed_count > 0:
            logger.info(f'Found {unprocessed_count} unprocessed posts in queue, processing from queue...')
            self.process_from_queue()
            return

        # No queue posts, proceed with regular scraping
        # Fixed settings - no parameters needed
        self.TIME_WINDOW_DAYS = 365
        post_limit = 400

        logger.info(f'Starting historical Reddit scrape ({self.TIME_WINDOW_DAYS} days, limit={post_limit})...')

        # Find and delete oldest post (for resumable scraping)
        resume_from = self.prepare_resume_point()
        if resume_from:
            logger.info(f'Resuming from {resume_from} (oldest post deleted and will be re-scraped)')

        # Create scrape run
        scrape_run = self.create_scrape_run()
        logger.info(f'Created scrape run: {scrape_run.run_id}')

        # Load all tickers from database
        all_stocks = Stock.objects.all().values_list('symbol', flat=True)

        # Filter tickers: minimum length and not in blacklist
        ticker_list = [
            ticker for ticker in all_stocks
            if len(ticker) > self.MIN_TICKER_LENGTH and ticker not in self.TICKER_BLACKLIST
        ]

        filtered_count = len(all_stocks) - len(ticker_list)
        logger.info(f'Loaded {len(ticker_list)} tickers from database ({filtered_count} filtered out)')

        # Initialize Reddit API
        reddit = self.initialize_reddit()
        if not reddit:
            self.complete_scrape_run(scrape_run, 0, 0, 'failed')
            return

        # Get r/wallstreetbets
        subreddit = reddit.subreddit('wallstreetbets')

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
            subreddit, ticker_list, time_threshold, scrape_run, post_limit
        )

        # Complete scrape run
        self.complete_scrape_run(scrape_run, posts_count, tcomments_count, 'completed')
        logger.info(f'Scrape run {scrape_run.run_id} completed: {posts_count} posts processed')

        # Refresh materialized view
        logger.info('Refreshing daily ticker aggregate view...')
        self.refresh_ticker_aggregates()
        logger.info('Daily ticker aggregate view refreshed')


    def process_from_queue(self):
        """
        Process posts from PostQueue instead of fetching from Reddit.

        Fetches unprocessed posts from queue, loads full details from Reddit API,
        creates synthetic snapshots, and marks posts as processed.
        """
        from stocks.models import Stock
        from reddit.models import ScrapeRun, PostQueue

        # Create scrape run
        scrape_run = self.create_scrape_run()
        logger.info(f'Created scrape run: {scrape_run.run_id}')

        # Load all tickers
        all_stocks = Stock.objects.all().values_list('symbol', flat=True)
        ticker_list = [
            ticker for ticker in all_stocks
            if len(ticker) > self.MIN_TICKER_LENGTH and ticker not in self.TICKER_BLACKLIST
        ]
        logger.info(f'Loaded {len(ticker_list)} tickers from database')

        # Initialize Reddit API
        reddit = self.initialize_reddit()
        if not reddit:
            self.complete_scrape_run(scrape_run, 0, 0, 'failed')
            return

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

                # Process post with synthetic snapshots
                self.process_historical_post(submission, ticker_list, scrape_run)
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

        # Complete scrape run
        self.complete_scrape_run(scrape_run, posts_processed, tcomments_count, 'completed')
        logger.info(f'Queue processing completed: {posts_processed} processed, {posts_skipped} skipped (low score)')

        # Refresh materialized view
        logger.info('Refreshing daily ticker aggregate view...')
        self.refresh_ticker_aggregates()
        logger.info('Daily ticker aggregate view refreshed')


    def prepare_resume_point(self):
        """
        Find oldest post in database, delete it and all its snapshots.

        This allows resumable scraping: if interrupted, next run will
        re-scrape the oldest post (ensuring it's complete) and continue.

        Returns:
            datetime: Timestamp to resume from (oldest post's created_utc),
                     or None if no posts in database
        """
        from reddit.models import RedditPost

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


    def create_scrape_run(self):
        """
        Create a new scrape run record.

        Returns:
            ScrapeRun: New scrape run instance
        """
        from reddit.models import ScrapeRun
        from django.utils import timezone

        # Generate run ID: YYMMDD-HHMMSS
        now = timezone.now()
        run_id = now.strftime('%y%m%d-%H%M%S')

        scrape_run = ScrapeRun.objects.create(
            run_id=run_id,
            time_window_days=self.TIME_WINDOW_DAYS,
            min_score=self.MIN_SCORE,
            status='running'
        )
        return scrape_run


    def complete_scrape_run(self, scrape_run, posts_scraped, comments_count, status):
        """
        Update scrape run with completion data.

        Args:
            scrape_run: ScrapeRun instance to update
            posts_scraped: Number of posts scraped
            comments_count: Total number of comments on all posts
            status: Final status ('completed' or 'failed')
        """
        from django.utils import timezone

        scrape_run.posts_scraped = posts_scraped
        scrape_run.comments_count = comments_count
        scrape_run.completed_at = timezone.now()
        scrape_run.status = status
        scrape_run.save()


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


    def scrape_historical_posts(self, subreddit, ticker_list, time_threshold, scrape_run, post_limit):
        """
        Scrape historical posts and create synthetic daily snapshots.

        Args:
            subreddit: Reddit subreddit instance
            ticker_list: List of ticker symbols to search for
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

            # Process post with synthetic snapshots
            try:
                self.process_historical_post(post, ticker_list, scrape_run)
            except Exception as e:
                logger.error(f'Failed to process post {post.id}: {e}')
                continue

            # Rate limiting: pause after batch
            if posts_count % self.BATCH_SIZE == 0:
                logger.info(f'Processed {posts_count} posts, pausing for {self.RATE_LIMIT_PAUSE}s (rate limit)...')
                time.sleep(self.RATE_LIMIT_PAUSE)

        logger.info(f'Historical scrape completed: {posts_count} posts processed from {processed_count} fetched')
        return posts_count, tcomments_count


    def process_historical_post(self, post, ticker_list, scrape_run):
        """
        Process a single historical post: save post, fetch comments, create synthetic snapshots.

        Args:
            post: Reddit post object from PRAW
            ticker_list: List of ticker symbols
            scrape_run: ScrapeRun instance
        """
        from reddit.models import RedditPost

        # Save post to database
        reddit_post = self.save_post(post, scrape_run)

        # Fetch all comments (with rate limiting handled by PRAW)
        post.comments.replace_more(limit=0)  # Remove "load more" placeholders
        all_comments = list(post.comments.list())

        # Create comment distribution by date
        comment_distribution = self.create_comment_distribution(all_comments, reddit_post.created_utc.date())

        # Create synthetic daily snapshots using Beta distribution
        self.create_synthetic_snapshots(reddit_post, post, comment_distribution, scrape_run)

        # Analyze ticker mentions and create ticker snapshots
        self.analyze_ticker_mentions(reddit_post, post, all_comments, ticker_list, comment_distribution, scrape_run)


    def save_post(self, post, scrape_run):
        """
        Save Reddit post to database.

        Args:
            post: Reddit post object from PRAW
            scrape_run: ScrapeRun instance

        Returns:
            RedditPost: Saved post instance
        """
        from reddit.models import RedditPost

        post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

        reddit_post, created = RedditPost.objects.update_or_create(
            reddit_id=post.id,
            defaults={
                'scrape_run': scrape_run,
                'title': post.title[:500],
                'content': post.selftext,
                'author': str(post.author) if post.author else '[deleted]',
                'created_utc': post_time,
                'url': post.url[:500],
            }
        )

        return reddit_post


    def create_comment_distribution(self, comments, post_created_date):
        """
        Group comments by creation date.

        Args:
            comments: List of Reddit comment objects
            post_created_date: Date when post was created

        Returns:
            Dict mapping date to comment count
        """
        distribution = {}

        for comment in comments:
            try:
                comment_date = datetime.fromtimestamp(comment.created_utc, tz=dt_timezone.utc).date()
                distribution[comment_date] = distribution.get(comment_date, 0) + 1
            except (AttributeError, OSError):
                # Skip comments with invalid timestamps
                continue

        return distribution


    def create_synthetic_snapshots(self, reddit_post, post, comment_distribution, scrape_run):
        """
        Create synthetic daily snapshots using Beta distribution for scores.

        Args:
            reddit_post: RedditPost model instance
            post: Reddit post object from PRAW
            comment_distribution: Dict of date -> comment count
            scrape_run: ScrapeRun instance
        """
        from reddit.models import PostSnapshot

        created_date = reddit_post.created_utc.date()
        today = date.today()
        days_old = (today - created_date).days

        if days_old < 0:
            logger.warning(f'Post {reddit_post.reddit_id} created in future, skipping snapshots')
            return

        # Distribute score over time using Beta distribution
        score_distribution = self.distribute_score_beta(post.score, days_old, comment_distribution, created_date)

        # Distribute comments cumulatively
        cumulative_comments = self.distribute_comments_cumulative(comment_distribution, created_date, days_old)

        # Create daily snapshots
        for day_offset in range(days_old + 1):
            snapshot_date = created_date + timedelta(days=day_offset)

            score = score_distribution[day_offset]
            comments_count = cumulative_comments[day_offset]
            score_delta = score - score_distribution[day_offset - 1] if day_offset > 0 else score
            comments_delta = comments_count - cumulative_comments[day_offset - 1] if day_offset > 0 else comments_count

            PostSnapshot.objects.update_or_create(
                post=reddit_post,
                snapshot_date=snapshot_date,
                defaults={
                    'scrape_run': scrape_run,
                    'score': score,
                    'comments_count': comments_count,
                    'upvote_ratio': post.upvote_ratio,  # Constant (no historical data available)
                    'score_delta': score_delta,
                    'comments_delta': comments_delta,
                    'is_synthetic': True,
                }
            )


    def distribute_score_beta(self, total_score, days_old, comment_distribution, created_date):
        """
        Distribute score over time using Beta distribution weighted by comment activity.

        Args:
            total_score: Final total score
            days_old: Number of days since post creation
            comment_distribution: Dict of date -> comment count
            created_date: Date when post was created

        Returns:
            List of cumulative scores per day
        """
        if days_old == 0:
            return [total_score]

        # Beta distribution parameters (peak early, long tail)
        alpha = 2.0
        beta_param = 5.0

        weights = []
        for day_offset in range(days_old + 1):
            # Normalized position in lifecycle (0 to 1)
            x = day_offset / days_old if days_old > 0 else 0

            # Beta distribution weight
            beta_weight = beta_dist.pdf(x, alpha, beta_param)

            # Comment-based boost: increase weight if many comments on this day
            current_date = created_date + timedelta(days=day_offset)
            comment_count = comment_distribution.get(current_date, 0)
            comment_boost = 1 + (comment_count / 10)  # Boost based on comment activity

            weights.append(beta_weight * comment_boost)

        # Normalize and scale to total_score
        total_weight = sum(weights)
        if total_weight == 0:
            total_weight = 1

        daily_scores = [int(w / total_weight * total_score) for w in weights]

        # Convert to cumulative scores
        cumulative_scores = []
        cumsum = 0
        for score in daily_scores:
            cumsum += score
            cumulative_scores.append(cumsum)

        # Ensure last day equals total_score
        if cumulative_scores:
            cumulative_scores[-1] = total_score

        return cumulative_scores


    def distribute_comments_cumulative(self, comment_distribution, created_date, days_old):
        """
        Create cumulative comment counts per day based on actual comment timestamps.

        Args:
            comment_distribution: Dict of date -> comment count
            created_date: Date when post was created
            days_old: Number of days since post creation

        Returns:
            List of cumulative comment counts per day
        """
        cumulative = []
        total = 0

        for day_offset in range(days_old + 1):
            current_date = created_date + timedelta(days=day_offset)
            daily_comments = comment_distribution.get(current_date, 0)
            total += daily_comments
            cumulative.append(total)

        return cumulative


    def analyze_ticker_mentions(self, reddit_post, post, comments, ticker_list, comment_distribution, scrape_run):
        """
        Analyze ticker mentions in post and comments, create synthetic mention snapshots.

        Args:
            reddit_post: RedditPost model instance
            post: Reddit post object from PRAW
            comments: List of comment objects
            ticker_list: List of ticker symbols
            comment_distribution: Dict of date -> comment count
            scrape_run: ScrapeRun instance
        """
        # Analyze post text for ticker mentions
        post_text = f"{post.title} {post.selftext}"

        # Group comments by date and analyze mentions
        comments_by_date = {}
        for comment in comments:
            try:
                comment_date = datetime.fromtimestamp(comment.created_utc, tz=dt_timezone.utc).date()
                if comment_date not in comments_by_date:
                    comments_by_date[comment_date] = []
                comments_by_date[comment_date].append(comment.body if hasattr(comment, 'body') else '')
            except (AttributeError, OSError):
                continue

        # Find tickers in post and comments
        for ticker in ticker_list:
            # Post mentions (constant across all days)
            post_mentions = len(self.find_ticker_mentions(post_text, ticker))

            if post_mentions == 0:
                continue  # Skip tickers not mentioned in post

            # Create daily ticker mention snapshots
            self.create_ticker_mention_snapshots(
                reddit_post, ticker, post_mentions, comments_by_date, scrape_run
            )


    def create_ticker_mention_snapshots(self, reddit_post, ticker, post_mentions, comments_by_date, scrape_run):
        """
        Create daily ticker mention snapshots based on comment dates.

        Args:
            reddit_post: RedditPost model instance
            ticker: Ticker symbol
            post_mentions: Number of mentions in post
            comments_by_date: Dict of date -> list of comment texts
            scrape_run: ScrapeRun instance
        """
        from reddit.models import PostTickerMentionSnapshot
        from stocks.models import Stock

        try:
            stock = Stock.objects.get(symbol=ticker)
        except Stock.DoesNotExist:
            return

        created_date = reddit_post.created_utc.date()
        today = date.today()
        days_old = (today - created_date).days

        # Create snapshots for each day
        cumulative_comment_mentions = 0

        for day_offset in range(days_old + 1):
            snapshot_date = created_date + timedelta(days=day_offset)

            # Count comment mentions on this day
            daily_comment_mentions = 0
            if snapshot_date in comments_by_date:
                for comment_text in comments_by_date[snapshot_date]:
                    daily_comment_mentions += len(self.find_ticker_mentions(comment_text, ticker))

            cumulative_comment_mentions += daily_comment_mentions

            # Calculate deltas
            if day_offset == 0:
                post_mention_delta = post_mentions
                comment_mention_delta = daily_comment_mentions
            else:
                post_mention_delta = 0  # Post mentions don't change
                comment_mention_delta = daily_comment_mentions

            PostTickerMentionSnapshot.objects.update_or_create(
                post=reddit_post,
                stock=stock,
                snapshot_date=snapshot_date,
                defaults={
                    'scrape_run': scrape_run,
                    'post_mention_count': post_mentions,
                    'comment_mention_count': cumulative_comment_mentions,
                    'post_mention_delta': post_mention_delta,
                    'comment_mention_delta': comment_mention_delta,
                    'is_synthetic': True,
                }
            )


    def find_ticker_mentions(self, text, ticker):
        """
        Find case-sensitive ticker mentions in text.

        Args:
            text: Text to search in
            ticker: Ticker symbol to search for

        Returns:
            List of matched mentions
        """
        if not text:
            return []

        pattern = rf'(?<!\w)(\${re.escape(ticker)}|{re.escape(ticker)})(?!\w)'
        return re.findall(pattern, text)


    def refresh_ticker_aggregates(self):
        """
        Refresh the materialized view for daily ticker aggregates.
        """
        from reddit.models import DailyTickerAggregate

        try:
            DailyTickerAggregate.refresh()
        except Exception as e:
            logger.error(f'Failed to refresh daily ticker aggregates: {e}')
