# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Test management command to scrape r/wallstreetbets for ticker mentions.
Simple test without database writes.
"""
import re
import praw
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from django.core.management.base import BaseCommand
from django.conf import settings

logger = logging.getLogger('reddit')


class Command(BaseCommand):
    help = 'Test Reddit scraping for all tickers in database'

    MENTION_THRESHOLD = 2  # Minimum mentions to show ticker
    MIN_SCORE = 10  # Minimum upvotes for post to be analyzed
    MIN_TICKER_LENGTH = 2  # Minimum ticker symbol length
    TIME_WINDOW_DAYS = 3  # Number of days to look back

    # Blacklist of common words that are also ticker symbols
    TICKER_BLACKLIST = {
        'BE', 'GO', 'IT', 'OR', 'SO', 'NO', 'UP', 'FOR', 'BY', 'AS', 'HE', 'AM', 'AN', 'DD', 'OP', 'ALL', 'YOU', 'TV', 'PM', 'HAS',
        'ARE', 'PUMP', 'EOD', 'DAY', 'WTF', 'HIT'
    }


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
        from stocks.models import Stock
        from reddit.models import ScrapeRun

        logger.info('Starting test Reddit scrape...')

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
        time_threshold = datetime.now(dt_timezone.utc) - timedelta(days=self.TIME_WINDOW_DAYS)

        # Scrape posts and collect metrics
        ticker_counts, ticker_scores, ticker_ratios, pcomments_count, posts_count, tcomments_count = self.scrape_posts(
            subreddit, ticker_list, time_threshold, scrape_run
        )

        # Print results
        self.print_results(posts_count, ticker_counts, ticker_scores, ticker_ratios, pcomments_count)

        # Complete scrape run
        self.complete_scrape_run(scrape_run, posts_count, tcomments_count, 'completed')
        logger.info(f'Scrape run {scrape_run.run_id} completed')

        # Refresh materialized view
        logger.info('Refreshing daily ticker aggregate view...')
        self.refresh_ticker_aggregates()
        logger.info('Daily ticker aggregate view refreshed')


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


    def scrape_posts(self, subreddit, ticker_list, time_threshold, scrape_run):
        """
        Scrape posts from subreddit and collect ticker mention metrics.

        Args:
            subreddit: Reddit subreddit instance
            ticker_list: List of ticker symbols to search for
            time_threshold: Datetime threshold for post age
            scrape_run: ScrapeRun instance to associate posts with

        Returns:
            Tuple of (ticker_counts, ticker_scores, ticker_ratios, pcomments_count, posts_count, tcomments_count)
        """
        # Initialize metrics
        ticker_counts = {ticker: 0 for ticker in ticker_list}
        ticker_scores = {ticker: 0 for ticker in ticker_list}
        ticker_ratios = {ticker: [] for ticker in ticker_list}
        pcomments_count = {ticker: 0 for ticker in ticker_list}

        posts_count = 0
        processed_count = 0
        tcomments_count = 0

        logger.info(f'Fetching posts from Reddit (min score: {self.MIN_SCORE})...')

        for post in subreddit.new(limit=1000):
            processed_count += 1

            # Show progress every 50 posts fetched
            if processed_count % 50 == 0:
                logger.debug(f'Fetched {processed_count} posts, analyzing {posts_count} relevant posts...')

            post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

            # Skip posts older than time window
            if post_time < time_threshold:
                continue

            # Skip posts with low score
            if post.score < self.MIN_SCORE:
                continue

            posts_count += 1
            tcomments_count += post.num_comments

            # Save post to database
            self.save_post(post, scrape_run)

            # Progress indicator
            if posts_count % 5 == 0:
                logger.debug(f'Analyzing {posts_count} posts (score >= {self.MIN_SCORE})...')

            # Search in title and selftext
            text_to_search = f"{post.title} {post.selftext}"

            # Save post to database first to get reddit_post instance
            reddit_post = self.get_reddit_post(post.id)

            # Count ticker mentions in post
            for ticker in ticker_list:
                mentions = self.find_ticker_mentions(text_to_search, ticker)
                if len(mentions) > 0:
                    ticker_counts[ticker] += len(mentions)
                    ticker_scores[ticker] += post.score
                    ticker_ratios[ticker].append(post.upvote_ratio)
                    pcomments_count[ticker] += post.num_comments

                    # Create ticker mention snapshot
                    self.create_ticker_mention_snapshot(
                        reddit_post=reddit_post,
                        ticker=ticker,
                        mention_count=len(mentions),
                        scrape_run=scrape_run
                    )

        return ticker_counts, ticker_scores, ticker_ratios, pcomments_count, posts_count, tcomments_count


    def get_reddit_post(self, reddit_id):
        """
        Get RedditPost instance by reddit_id.

        Args:
            reddit_id: Reddit post ID

        Returns:
            RedditPost instance or None if not found
        """
        from reddit.models import RedditPost

        try:
            return RedditPost.objects.get(reddit_id=reddit_id)
        except RedditPost.DoesNotExist:
            logger.error(f'RedditPost {reddit_id} not found in database')
            return None


    def save_post(self, post, scrape_run):
        """
        Save Reddit post to database and create daily snapshot.

        Args:
            post: Reddit post object from PRAW
            scrape_run: ScrapeRun instance to associate post with
        """
        from reddit.models import RedditPost, PostSnapshot
        from django.utils import timezone

        post_time = datetime.fromtimestamp(post.created_utc, tz=dt_timezone.utc)

        reddit_post, created = RedditPost.objects.update_or_create(
            reddit_id=post.id,
            defaults={
                'scrape_run': scrape_run,
                'title': post.title[:500],  # Truncate to max_length
                'content': post.selftext,
                'author': str(post.author) if post.author else '[deleted]',
                'created_utc': post_time,
                'url': post.url[:500],  # Truncate to max_length
            }
        )

        # Create daily snapshot
        self.create_post_snapshot(reddit_post, post, scrape_run)


    def create_post_snapshot(self, reddit_post, post, scrape_run):
        """
        Create or update daily snapshot for a post with delta calculations.

        Args:
            reddit_post: RedditPost model instance
            post: Reddit post object from PRAW
            scrape_run: ScrapeRun instance
        """
        from reddit.models import PostSnapshot
        from django.utils import timezone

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


    def create_ticker_mention_snapshot(self, reddit_post, ticker, mention_count, scrape_run):
        """
        Create or update daily snapshot for a ticker mention in a post.

        Args:
            reddit_post: RedditPost model instance
            ticker: Ticker symbol string
            mention_count: Number of mentions in this post
            scrape_run: ScrapeRun instance
        """
        from reddit.models import PostTickerMentionSnapshot
        from stocks.models import Stock
        from django.utils import timezone

        snapshot_date = timezone.now().date()

        # Get stock instance
        try:
            stock = Stock.objects.get(symbol=ticker)
        except Stock.DoesNotExist:
            logger.warning(f'Stock {ticker} not found in database')
            return

        # Get previous snapshot to calculate deltas
        previous_snapshot = PostTickerMentionSnapshot.objects.filter(
            post=reddit_post,
            stock=stock
        ).order_by('-snapshot_date').first()

        # Calculate deltas
        if previous_snapshot:
            post_mention_delta = mention_count - previous_snapshot.post_mention_count
            # comment_mention_delta will be 0 for now (we don't scrape comments yet)
            comment_mention_delta = 0
        else:
            # First snapshot: deltas are the current values
            post_mention_delta = mention_count
            comment_mention_delta = 0

        # Create or update snapshot for today
        PostTickerMentionSnapshot.objects.update_or_create(
            post=reddit_post,
            stock=stock,
            snapshot_date=snapshot_date,
            defaults={
                'scrape_run': scrape_run,
                'post_mention_count': mention_count,
                'comment_mention_count': 0,  # Will be populated when we scrape comments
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


    def refresh_ticker_aggregates(self):
        """
        Refresh the materialized view for daily ticker aggregates.

        This updates the aggregated statistics after scraping is complete.
        """
        from reddit.models import DailyTickerAggregate

        try:
            DailyTickerAggregate.refresh()
        except Exception as e:
            logger.error(f'Failed to refresh daily ticker aggregates: {e}')


    def find_ticker_mentions(self, text, ticker):
        """
        Find case-sensitive ticker mentions in text.

        Matches: AAPL, $AAPL
        Does not match: APPLE (if ticker is APPL)
        Uses negative lookbehind/lookahead for precise word boundary detection.

        Args:
            text: Text to search in
            ticker: Ticker symbol to search for

        Returns:
            List of matched mentions
        """
        # Pattern matches: $TICKER or TICKER but not as part of another word
        # (?<!\w) = not preceded by word character
        # (?!\w) = not followed by word character
        pattern = rf'(?<!\w)(\${re.escape(ticker)}|{re.escape(ticker)})(?!\w)'
        return re.findall(pattern, text)
