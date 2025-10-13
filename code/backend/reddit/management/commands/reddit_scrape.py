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
            subreddit, ticker_list, time_threshold
        )

        # Print results
        self.print_results(posts_count, ticker_counts, ticker_scores, ticker_ratios, pcomments_count)

        # Complete scrape run
        self.complete_scrape_run(scrape_run, posts_count, tcomments_count, 'completed')
        logger.info(f'Scrape run {scrape_run.run_id} completed')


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


    def scrape_posts(self, subreddit, ticker_list, time_threshold):
        """
        Scrape posts from subreddit and collect ticker mention metrics.

        Args:
            subreddit: Reddit subreddit instance
            ticker_list: List of ticker symbols to search for
            time_threshold: Datetime threshold for post age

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

            # Progress indicator
            if posts_count % 5 == 0:
                logger.debug(f'Analyzing {posts_count} posts (score >= {self.MIN_SCORE})...')

            # Search in title and selftext
            text_to_search = f"{post.title} {post.selftext}"

            # Count ticker mentions in post
            for ticker in ticker_list:
                mentions = self.find_ticker_mentions(text_to_search, ticker)
                if len(mentions) > 0:
                    ticker_counts[ticker] += len(mentions)
                    ticker_scores[ticker] += post.score
                    ticker_ratios[ticker].append(post.upvote_ratio)
                    pcomments_count[ticker] += post.num_comments

        return ticker_counts, ticker_scores, ticker_ratios, pcomments_count, posts_count, tcomments_count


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
