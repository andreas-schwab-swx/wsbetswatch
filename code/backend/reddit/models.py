# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Reddit models for scraping and storing r/wallstreetbets data.
"""
from django.db import models


class ScrapeRun(models.Model):
    """
    Track individual scraping sessions.

    Each scraping run has a unique ID based on timestamp (YYMMDD-HHMMSS)
    to identify and group all data collected in that session.
    Stores configuration parameters used for this specific run.
    """
    run_id = models.CharField(
        max_length=13,
        unique=True,
        primary_key=True,
        help_text='Unique identifier: YYMMDD-HHMMSS (e.g., 250611-184500)'
    )
    started_utc = models.DateTimeField(
        auto_now_add=True,
        help_text='When the scraping run started'
    )
    completed_utc = models.DateTimeField(
        null=True,
        blank=True,
        help_text='When the scraping run completed'
    )

    # Statistics
    comments_count = models.IntegerField(
        default=0,
        help_text='Total number of comments on all scraped posts'
    )
    posts_scraped = models.IntegerField(
        default=0,
        help_text='Number of posts scraped in this run'
    )
    comments_scraped = models.IntegerField(
        default=0,
        help_text='Number of comments scraped in this run'
    )
    status = models.CharField(
        max_length=20,
        default='running',
        help_text='Status: running, completed, failed'
    )

    # Configuration snapshot (for historical reference)
    config = models.JSONField(
        default=dict,
        help_text='Configuration parameters used for this run (time_window_hours, tracking_window_hours, smoothing_window_hours, min_score, min_comments, ticker_threshold)'
    )

    class Meta:
        ordering = ['-started_utc']

    def __str__(self):
        return f"ScrapeRun {self.run_id} ({self.status})"


class RedditPost(models.Model):
    """
    Reddit post from r/wallstreetbets.

    Stores post metadata and content for ticker mention analysis.
    """
    scrape_run = models.ForeignKey(
        ScrapeRun,
        on_delete=models.CASCADE,
        related_name='posts',
        help_text='The scraping run that collected this post'
    )
    reddit_id = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        help_text='Reddit post ID (e.g., abc123)'
    )
    title = models.CharField(
        max_length=500,
        help_text='Post title'
    )
    content = models.TextField(
        blank=True,
        help_text='Post content/selftext'
    )
    author = models.CharField(
        max_length=100,
        help_text='Reddit username of post author'
    )
    stickied = models.BooleanField(
        default=False,
        help_text='Whether post is pinned by moderator'
    )
    crosspost_count = models.IntegerField(
        default=0,
        help_text='Number of times this post has been crossposted to other subreddits'
    )
    locked = models.BooleanField(
        default=False,
        help_text='Whether comments are disabled'
    )
    distinguished = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text='Distinguished status (e.g., moderator, admin)'
    )
    created_utc = models.DateTimeField(
        help_text='When the post was created on Reddit'
    )
    updated_utc = models.DateTimeField(
        auto_now=True,
        help_text="When the post has been updated by a scrape run"
    )
    url = models.URLField(
        max_length=500,
        help_text='Reddit URL to the post'
    )

    class Meta:
        ordering = ['-created_utc']
        indexes = [
            models.Index(fields=['reddit_id']),
            models.Index(fields=['scrape_run', 'created_utc']),
        ]

    def __str__(self):
        return f"{self.reddit_id}: {self.title[:50]}"


class RedditComment(models.Model):
    """
    Reddit comment from a post.

    Stores comment content, metadata, and timestamps for ticker mention
    analysis and temporal tracking of discussion development.
    """
    post = models.ForeignKey(
        RedditPost,
        on_delete=models.CASCADE,
        related_name='comments',
        help_text='The Reddit post this comment belongs to'
    )
    scrape_run = models.ForeignKey(
        ScrapeRun,
        on_delete=models.CASCADE,
        related_name='comments',
        help_text='The scraping run that collected this comment'
    )
    reddit_id = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        help_text='Reddit comment ID'
    )
    parent_id = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text='Parent comment ID (null if top-level comment)'
    )
    body = models.TextField(
        help_text='Comment text content'
    )
    author = models.CharField(
        max_length=100,
        help_text='Reddit username of comment author'
    )
    created_utc = models.DateTimeField(
        db_index=True,
        help_text='When the comment was created on Reddit'
    )

    class Meta:
        ordering = ['created_utc']
        indexes = [
            models.Index(fields=['reddit_id']),
            models.Index(fields=['post', 'created_utc']),
            models.Index(fields=['created_utc']),
        ]

    def __str__(self):
        return f"Comment {self.reddit_id} on {self.post.reddit_id} by {self.author}"


class PostSnapshot(models.Model):
    """
    Hourly snapshot of post metrics.

    Tracks how a post develops over time by capturing metrics
    at each scraping run (hourly). Used for trend analysis and identifying
    posts that are gaining or losing momentum.
    """
    post = models.ForeignKey(
        RedditPost,
        on_delete=models.CASCADE,
        related_name='snapshots',
        help_text='The Reddit post this snapshot belongs to'
    )
    snapshot_datetime = models.DateTimeField(
        db_index=True,
        help_text='Timestamp of this snapshot (rounded to full hour)'
    )
    scrape_run = models.ForeignKey(
        ScrapeRun,
        on_delete=models.CASCADE,
        related_name='post_snapshots',
        help_text='The scraping run that captured this snapshot'
    )

    # Absolute metrics at snapshot time
    score = models.IntegerField(
        default=0,
        help_text='Reddit score (upvotes - downvotes) at snapshot time'
    )
    comments_count = models.IntegerField(
        default=0,
        help_text='Number of total comments at snapshot time according to Reddit'
    )
    comments_loaded = models.IntegerField(
        default=0,
        help_text='Number of comments saved to the database at snapshot time'
    )
    upvote_ratio = models.FloatField(
        default=0.0,
        help_text='Upvote ratio (0.0 to 1.0) at snapshot time'
    )

    # Deltas (changes since last snapshot)
    score_delta = models.IntegerField(
        default=0,
        help_text='Change in score since previous snapshot'
    )
    comments_delta = models.IntegerField(
        default=0,
        help_text='Change in total comments since previous snapshot'
    )
    comments_loaded_delta = models.IntegerField(
        default=0,
        help_text='Change in comments saved to the database since previous snapshot'
    )
    upvote_ratio_delta = models.FloatField(
        default=0.0,
        help_text='Change in upvote ratio since previous snapshot'
    )

    # Data quality flag
    is_synthetic = models.BooleanField(
        default=False,
        help_text='True if this snapshot was synthetically reconstructed from historical data'
    )

    class Meta:
        ordering = ['-snapshot_datetime']
        unique_together = [['post', 'snapshot_datetime']]
        indexes = [
            models.Index(fields=['snapshot_datetime', '-score_delta']),
            models.Index(fields=['post', 'snapshot_datetime']),
        ]

    def __str__(self):
        return f"{self.post.reddit_id} at {self.snapshot_datetime}: score={self.score} (Δ{self.score_delta})"


class TickerMentionSnapshot(models.Model):
    """
    Hourly snapshot of ticker mentions per post.

    Tracks which tickers were mentioned in which posts at a specific hour,
    with counts and metrics for trend analysis. Replaces the static
    TickerMention model to enable temporal tracking.
    """
    post = models.ForeignKey(
        RedditPost,
        on_delete=models.CASCADE,
        related_name='ticker_mention_snapshots',
        help_text='The Reddit post'
    )
    snapshot_datetime = models.DateTimeField(
        db_index=True,
        help_text='Timestamp of this snapshot (rounded to full hour)'
    )
    scrape_run = models.ForeignKey(
        ScrapeRun,
        on_delete=models.CASCADE,
        related_name='ticker_mention_snapshots',
        help_text='The scraping run that captured this snapshot'
    )
    stock = models.ForeignKey(
        'stocks.Stock',
        on_delete=models.CASCADE,
        related_name='post_mention_snapshots',
        help_text='The mentioned stock ticker'
    )

    # Mention counts
    post_mention_count = models.IntegerField(
        default=0,
        help_text='Number of mentions in post title and content'
    )
    comment_mention_count = models.IntegerField(
        default=0,
        help_text='Number of mentions in all loaded comments'
    )

    # Deltas (changes since last snapshot)
    post_mention_delta = models.IntegerField(
        default=0,
        help_text='Change in post mentions since previous snapshot'
    )
    comment_mention_delta = models.IntegerField(
        default=0,
        help_text='Change in loaded comment mentions since previous snapshot'
    )

    # Data quality flag
    is_synthetic = models.BooleanField(
        default=False,
        help_text='True if this snapshot was synthetically reconstructed from historical data'
    )

    class Meta:
        ordering = ['-snapshot_datetime', '-post_mention_count']
        unique_together = [['post', 'stock', 'snapshot_datetime']]
        indexes = [
            models.Index(fields=['stock', 'snapshot_datetime']),
            models.Index(fields=['post', 'snapshot_datetime']),
            models.Index(fields=['snapshot_datetime', '-post_mention_count']),
        ]

    def __str__(self):
        total = self.post_mention_count + self.comment_mention_count
        return f"{self.stock.symbol} in {self.post.reddit_id} at {self.snapshot_datetime}: {total} mentions"


class HourlyTickerAggregate(models.Model):
    """
    Hourly aggregated ticker statistics across all posts.

    This is a PostgreSQL materialized view that aggregates all ticker mentions
    per hour for fast querying. The view is refreshed after each scrape run.

    Provides hourly summaries showing which tickers are trending based on
    mention counts, post engagement, and sentiment indicators.
    """
    stock = models.ForeignKey(
        'stocks.Stock',
        on_delete=models.DO_NOTHING,
        related_name='hourly_aggregates',
        help_text='The stock ticker'
    )
    snapshot_datetime = models.DateTimeField(
        db_column='snapshot_date',  # Column alias from materialized view
        help_text='Hour of this aggregate (rounded to full hour)'
    )

    # Mention metrics
    total_mentions = models.IntegerField(
        help_text='Total mentions across all posts in this hour'
    )
    posts_count = models.IntegerField(
        help_text='Number of posts mentioning this ticker'
    )

    # Score metrics (from PostSnapshot)
    total_score = models.IntegerField(
        help_text='Sum of scores from all posts mentioning this ticker'
    )
    avg_score = models.FloatField(
        help_text='Average score of posts mentioning this ticker'
    )

    # Comment metrics (from PostSnapshot)
    total_comments = models.IntegerField(
        help_text='Sum of comments from all posts mentioning this ticker'
    )

    # Sentiment metrics
    avg_upvote_ratio = models.FloatField(
        help_text='Average upvote ratio across all posts mentioning this ticker'
    )

    # Deltas (changes since previous hour)
    mentions_delta = models.IntegerField(
        default=0,
        help_text='Change in total mentions since previous hour'
    )
    posts_delta = models.IntegerField(
        default=0,
        help_text='Change in number of posts since previous hour'
    )

    class Meta:
        managed = False  # This is a materialized view, not a regular table
        db_table = 'reddit_hourly_ticker_aggregate'
        ordering = ['-snapshot_datetime', '-total_mentions']
        indexes = [
            models.Index(fields=['snapshot_datetime', '-total_mentions']),
            models.Index(fields=['stock', 'snapshot_datetime']),
        ]

    def __str__(self):
        return f"{self.stock.symbol} at {self.snapshot_datetime}: {self.total_mentions} mentions in {self.posts_count} posts"

    @classmethod
    def refresh(cls):
        """
        Refresh the materialized view with latest data.

        Call this method after scraping to update the aggregated statistics.
        """
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute('REFRESH MATERIALIZED VIEW reddit_hourly_ticker_aggregate')


class PostQueue(models.Model):
    """
    Queue of Reddit post IDs to be processed.

    Lightweight model to store post IDs during bulk collection phase.
    Posts are marked as processed once full details have been scraped.
    """
    reddit_id = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        help_text='Reddit post ID'
    )
    created_utc = models.DateTimeField(
        help_text='When the post was created on Reddit'
    )
    score = models.IntegerField(
        help_text='Initial score when collected'
    )
    title = models.CharField(
        max_length=500,
        help_text='Post title'
    )
    processed = models.BooleanField(
        default=False,
        db_index=True,
        help_text='Whether this post has been fully processed with details'
    )
    collected_utc = models.DateTimeField(
        auto_now_add=True,
        help_text='When this post ID was collected'
    )

    class Meta:
        ordering = ['created_utc']
        indexes = [
            models.Index(fields=['processed', 'created_utc']),
            models.Index(fields=['reddit_id']),
        ]

    def __str__(self):
        status = 'Processed' if self.processed else 'Pending'
        return f"{self.reddit_id} ({status}) - {self.title[:50]}"


# TickerFilter model has been removed and replaced by Stock.filter_type field
# Filtering logic is now handled in stocks.Stock model with alias_for support
