# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Reddit models for scraping and storing r/wallstreetbets data.
"""
from django.db import models


class ScrapeRun(models.Model):
    """
    Track individual scraping sessions.

    Each scraping run has a unique ID based on timestamp (YYMMDD-HHMM)
    to identify and group all data collected in that session.
    """
    run_id = models.CharField(
        max_length=13,
        unique=True,
        primary_key=True,
        help_text='Unique identifier: YYMMDD-HHMMSS (e.g., 250611-184500)'
    )
    started_at = models.DateTimeField(
        auto_now_add=True,
        help_text='When the scraping run started'
    )
    completed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='When the scraping run completed'
    )
    posts_scraped = models.IntegerField(
        default=0,
        help_text='Number of posts scraped in this run'
    )
    comments_scraped = models.IntegerField(
        default=0,
        help_text='Number of comments scraped in this run'
    )
    comments_count = models.IntegerField(
        default=0,
        help_text='Total number of comments on all scraped posts'
    )
    status = models.CharField(
        max_length=20,
        default='running',
        help_text='Status: running, completed, failed'
    )
    time_window_days = models.IntegerField(
        default=3,
        help_text='Number of days to look back for posts'
    )
    min_score = models.IntegerField(
        default=10,
        help_text='Minimum post score threshold'
    )

    class Meta:
        ordering = ['-started_at']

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
    created_utc = models.DateTimeField(
        help_text='When the post was created on Reddit'
    )
    score = models.IntegerField(
        help_text='Reddit score (upvotes - downvotes)'
    )
    upvote_ratio = models.FloatField(
        default=0.5,
        help_text='Upvote ratio (0.0 to 1.0) for controversy detection'
    )
    comments_count = models.IntegerField(
        help_text='Number of comments on the post'
    )
    url = models.URLField(
        max_length=500,
        help_text='Reddit URL to the post'
    )
    mentioned_tickers = models.ManyToManyField(
        'stocks.Stock',
        through='PostTickerMention',
        related_name='reddit_posts',
        help_text='Tickers mentioned in this post'
    )

    class Meta:
        ordering = ['-created_utc']
        indexes = [
            models.Index(fields=['reddit_id']),
            models.Index(fields=['scrape_run', 'created_utc']),
        ]

    def __str__(self):
        return f"{self.reddit_id}: {self.title[:50]}"


class PostTickerMention(models.Model):
    """
    Links a post to mentioned tickers with occurrence counts.

    Tracks how many times a ticker was mentioned in the post itself
    and in its comments separately for granular analysis.
    """
    post = models.ForeignKey(
        RedditPost,
        on_delete=models.CASCADE,
        related_name='ticker_mentions',
        help_text='The Reddit post'
    )
    stock = models.ForeignKey(
        'stocks.Stock',
        on_delete=models.CASCADE,
        related_name='post_mentions',
        help_text='The mentioned stock ticker'
    )
    post_mention_count = models.IntegerField(
        default=0,
        help_text='Number of mentions in post title and content'
    )
    comment_mention_count = models.IntegerField(
        default=0,
        help_text='Number of mentions in all comments'
    )

    class Meta:
        unique_together = [['post', 'stock']]
        indexes = [
            models.Index(fields=['stock', 'post']),
        ]

    def __str__(self):
        total = self.post_mention_count + self.comment_mention_count
        return f"{self.stock.symbol} in {self.post.reddit_id}: {total} mentions"
