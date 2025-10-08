# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Test management command to scrape r/wallstreetbets for ticker mentions.
Simple test without database writes.
"""
import re
import praw
from datetime import datetime, timedelta, timezone
from django.core.management.base import BaseCommand
from django.conf import settings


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

        self.stdout.write('Starting test Reddit scrape...')

        # Load all tickers from database
        all_stocks = Stock.objects.all().values_list('symbol', flat=True)

        # Filter tickers: minimum length and not in blacklist
        ticker_list = [
            ticker for ticker in all_stocks
            if len(ticker) > self.MIN_TICKER_LENGTH and ticker not in self.TICKER_BLACKLIST
        ]

        filtered_count = len(all_stocks) - len(ticker_list)
        self.stdout.write(f'Loaded {len(ticker_list)} tickers from database ({filtered_count} filtered out)')

        # Initialize Reddit API
        try:
            reddit = praw.Reddit(
                client_id=settings.REDDIT_CLIENT_ID,
                client_secret=settings.REDDIT_CLIENT_SECRET,
                user_agent=settings.REDDIT_USER_AGENT,
            )
            self.stdout.write('Connected to Reddit API')
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Failed to connect to Reddit: {e}'))
            return

        # Get r/wallstreetbets
        subreddit = reddit.subreddit('wallstreetbets')

        # Calculate time threshold
        time_threshold = datetime.now(timezone.utc) - timedelta(days=self.TIME_WINDOW_DAYS)

        # Ticker mention counter and metrics tracking
        ticker_counts = {ticker: 0 for ticker in ticker_list}
        ticker_scores = {ticker: 0 for ticker in ticker_list}  # Sum of scores for posts mentioning ticker
        ticker_ratios = {ticker: [] for ticker in ticker_list}  # List of upvote ratios
        ticker_comments = {ticker: 0 for ticker in ticker_list}  # Sum of comment counts

        # Scrape new posts from configured time window
        post_count = 0
        processed_count = 0

        self.stdout.write(f'\nFetching posts from Reddit (min score: {self.MIN_SCORE})...')

        for post in subreddit.new(limit=1000):
            processed_count += 1

            # Show progress every 50 posts fetched
            if processed_count % 50 == 0:
                self.stdout.write(f'  Fetched {processed_count} posts, analyzing {post_count} relevant posts...', ending='\r')
                self.stdout.flush()

            post_time = datetime.fromtimestamp(post.created_utc, tz=timezone.utc)

            # Skip posts older than time window
            if post_time < time_threshold:
                continue

            # Skip posts with low score
            if post.score < self.MIN_SCORE:
                continue

            post_count += 1

            # Progress indicator
            if post_count % 5 == 0:
                self.stdout.write(f'  Analyzing {post_count} posts (score >= {self.MIN_SCORE})...', ending='\r')
                self.stdout.flush()

            # Search in title and selftext
            text_to_search = f"{post.title} {post.selftext}"

            # Count ticker mentions in post
            for ticker in ticker_list:
                mentions = self.find_ticker_mentions(text_to_search, ticker)
                if len(mentions) > 0:
                    ticker_counts[ticker] += len(mentions)
                    ticker_scores[ticker] += post.score
                    ticker_ratios[ticker].append(post.upvote_ratio)
                    ticker_comments[ticker] += post.num_comments

        # Clear progress line
        self.stdout.write('')

        # Filter tickers with more than threshold mentions
        filtered_tickers = {ticker: count for ticker, count in ticker_counts.items() if count >= self.MENTION_THRESHOLD}

        # Print results
        self.stdout.write(f'\nScraped {post_count} posts (with score >= {self.MIN_SCORE}) from last {self.TIME_WINDOW_DAYS} days')
        self.stdout.write(f'\nTickers mentioned at least {self.MENTION_THRESHOLD} times:')

        if filtered_tickers:
            for ticker, count in sorted(filtered_tickers.items(), key=lambda x: x[1], reverse=True):
                avg_score = ticker_scores[ticker] / ticker_counts[ticker] if ticker_counts[ticker] > 0 else 0
                total_score = ticker_scores[ticker]
                avg_ratio = sum(ticker_ratios[ticker]) / len(ticker_ratios[ticker]) if ticker_ratios[ticker] else 0
                total_comments = ticker_comments[ticker]

                # Calculate controversy indicator (low ratio = controversial)
                controversy = 'CONTROVERSIAL' if avg_ratio < 0.7 and total_comments > 50 else ''

                self.stdout.write(
                    f'  {ticker}: {count} mentions | '
                    f'score: {total_score} (avg: {avg_score:.0f}) | '
                    f'ratio: {avg_ratio:.0%} | '
                    f'comments: {total_comments} '
                    f'{controversy}'
                )
        else:
            self.stdout.write(f'  No tickers found with more than {self.MENTION_THRESHOLD} mentions')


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
