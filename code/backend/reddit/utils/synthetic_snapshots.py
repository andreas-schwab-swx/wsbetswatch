# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Synthetic snapshot generation for late-discovered posts.

When posts are discovered after they became viral (>25h old, high score),
this utility generates synthetic historical snapshots using:
- Beta distribution for score modeling
- Real comment timestamps for accurate temporal distribution
- Statistical modeling to approximate historical development
"""
import logging
from datetime import datetime, timedelta, date
from datetime import timezone as dt_timezone
from scipy.stats import beta as beta_dist
from .scraping import find_ticker_mentions

logger = logging.getLogger('reddit')


class SyntheticSnapshotGenerator:
    """
    Generates synthetic historical snapshots using Beta distribution.

    Used when posts are discovered late (after they became viral) to retroactively
    create historical data based on comment timestamps and statistical modeling.
    """

    def __init__(self):
        """Initialize with Beta distribution parameters."""
        self.alpha = 2.0  # Beta distribution alpha (controls early peak)
        self.beta_param = 5.0  # Beta distribution beta (controls tail length)


    def generate_snapshots_for_post(self, reddit_post, post, ticker_list, scrape_run):
        """
        Main entry point: Generate all synthetic snapshots for a post.

        Args:
            reddit_post: RedditPost model instance
            post: Reddit post object from PRAW
            ticker_list: List of ticker symbols
            scrape_run: ScrapeRun instance

        Returns:
            Number of synthetic snapshots created
        """
        logger.info(f'Generating synthetic snapshots for late discovery post {post.id}')

        # Fetch all comments
        post.comments.replace_more(limit=0)
        all_comments = list(post.comments.list())

        # Create comment distribution by date
        comment_distribution = self.create_comment_distribution(
            all_comments,
            reddit_post.created_utc.date()
        )

        # Create synthetic daily snapshots
        snapshots_created = self.create_synthetic_snapshots(
            reddit_post,
            post,
            comment_distribution,
            scrape_run
        )

        # Analyze ticker mentions and create ticker snapshots
        self.analyze_ticker_mentions(
            reddit_post,
            post,
            all_comments,
            ticker_list,
            comment_distribution,
            scrape_run
        )

        return snapshots_created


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
                comment_date = datetime.fromtimestamp(
                    comment.created_utc,
                    tz=dt_timezone.utc
                ).date()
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

        Returns:
            Number of snapshots created
        """
        from reddit.models import PostSnapshot

        created_date = reddit_post.created_utc.date()
        today = date.today()
        days_old = (today - created_date).days

        if days_old < 0:
            logger.warning(f'Post {reddit_post.reddit_id} created in future, skipping snapshots')
            return 0

        # Distribute score over time using Beta distribution
        score_distribution = self.distribute_score_beta(
            post.score,
            days_old,
            comment_distribution,
            created_date
        )

        # Distribute comments cumulatively
        cumulative_comments = self.distribute_comments_cumulative(
            comment_distribution,
            created_date,
            days_old
        )

        # Create daily snapshots (all synthetic except today)
        snapshots_created = 0
        for day_offset in range(days_old + 1):
            snapshot_date = created_date + timedelta(days=day_offset)

            score = score_distribution[day_offset]
            comments_count = cumulative_comments[day_offset]
            score_delta = score - score_distribution[day_offset - 1] if day_offset > 0 else score
            comments_delta = comments_count - cumulative_comments[day_offset - 1] if day_offset > 0 else comments_count

            # Today's snapshot is real, historical ones are synthetic
            is_synthetic = (day_offset < days_old)

            PostSnapshot.objects.update_or_create(
                post=reddit_post,
                snapshot_date=snapshot_date,
                defaults={
                    'scrape_run': scrape_run,
                    'score': score,
                    'comments_count': comments_count,
                    'upvote_ratio': post.upvote_ratio,
                    'score_delta': score_delta,
                    'comments_delta': comments_delta,
                    'is_synthetic': is_synthetic,
                }
            )
            snapshots_created += 1

        logger.info(f'Created {snapshots_created} snapshots ({snapshots_created - 1} synthetic, 1 real)')
        return snapshots_created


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

        weights = []
        for day_offset in range(days_old + 1):
            # Normalized position in lifecycle (0 to 1)
            x = day_offset / days_old if days_old > 0 else 0

            # Beta distribution weight (peaks early, long tail)
            beta_weight = beta_dist.pdf(x, self.alpha, self.beta_param)

            # Comment-based boost: increase weight if many comments on this day
            current_date = created_date + timedelta(days=day_offset)
            comment_count = comment_distribution.get(current_date, 0)
            comment_boost = 1 + (comment_count / 10)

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
                comment_date = datetime.fromtimestamp(
                    comment.created_utc,
                    tz=dt_timezone.utc
                ).date()
                if comment_date not in comments_by_date:
                    comments_by_date[comment_date] = []
                comments_by_date[comment_date].append(
                    comment.body if hasattr(comment, 'body') else ''
                )
            except (AttributeError, OSError):
                continue

        # Find tickers in post and comments
        for ticker in ticker_list:
            # Post mentions (constant across all days)
            post_mentions = len(find_ticker_mentions(post_text, ticker))

            if post_mentions == 0:
                continue  # Skip tickers not mentioned in post

            # Create daily ticker mention snapshots
            self.create_ticker_mention_snapshots(
                reddit_post,
                ticker,
                post_mentions,
                comments_by_date,
                scrape_run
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
                    daily_comment_mentions += len(find_ticker_mentions(comment_text, ticker))

            cumulative_comment_mentions += daily_comment_mentions

            # Calculate deltas
            if day_offset == 0:
                post_mention_delta = post_mentions
                comment_mention_delta = daily_comment_mentions
            else:
                post_mention_delta = 0  # Post mentions don't change
                comment_mention_delta = daily_comment_mentions

            # Today's snapshot is real, historical ones are synthetic
            is_synthetic = (day_offset < days_old)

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
                    'is_synthetic': is_synthetic,
                }
            )
