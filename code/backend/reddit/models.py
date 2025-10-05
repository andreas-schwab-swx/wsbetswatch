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
        max_length=20,
        unique=True,
        primary_key=True,
        help_text='Unique identifier: YYMMDD-HHMM (e.g., 250611-1845)'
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
    status = models.CharField(
        max_length=20,
        default='running',
        help_text='Status: running, completed, failed'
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
    num_comments = models.IntegerField(
        help_text='Number of comments on the post'
    )
    url = models.URLField(
        max_length=500,
        help_text='Reddit URL to the post'
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='When this record was created in our database'
    )

    class Meta:
        ordering = ['-created_utc']
        indexes = [
            models.Index(fields=['reddit_id']),
            models.Index(fields=['scrape_run', 'created_utc']),
        ]

    def __str__(self):
        return f"{self.reddit_id}: {self.title[:50]}"


class TickerMention(models.Model):
    """
    Ticker symbol mention found in posts or comments.

    Tracks individual mentions with context for sentiment analysis.
    Case-sensitive matching for ticker symbols.
    """
    FOUND_IN_CHOICES = [
        ('title', 'Post Title'),
        ('content', 'Post Content'),
        ('comment', 'Comment'),
    ]

    scrape_run = models.ForeignKey(
        ScrapeRun,
        on_delete=models.CASCADE,
        related_name='mentions',
        help_text='The scraping run that found this mention'
    )
    stock = models.ForeignKey(
        'stocks.Stock',
        on_delete=models.CASCADE,
        related_name='mentions',
        help_text='The stock ticker that was mentioned'
    )
    post = models.ForeignKey(
        RedditPost,
        on_delete=models.CASCADE,
        related_name='mentions',
        help_text='The post where this mention was found'
    )
    mention_text = models.CharField(
        max_length=20,
        help_text='Exact text found (e.g., NVDA or $NVDA)'
    )
    context = models.TextField(
        help_text='Surrounding text snippet for context'
    )
    found_in = models.CharField(
        max_length=20,
        choices=FOUND_IN_CHOICES,
        help_text='Where in the post/comment the mention was found'
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='When this mention was recorded'
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['scrape_run', 'stock']),
            models.Index(fields=['stock', 'created_at']),
        ]

    def __str__(self):
        return f"{self.stock.symbol} in {self.post.reddit_id}"
