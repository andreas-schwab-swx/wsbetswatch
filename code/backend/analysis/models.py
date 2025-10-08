# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Analysis models for aggregating and analyzing ticker mentions.
"""
from django.db import models


class TickerStats(models.Model):
    """
    Aggregated ticker statistics per scrape run.

    Provides quick access to mention counts and post metrics
    without querying individual PostTickerMention records.
    """
    scrape_run = models.ForeignKey(
        'reddit.ScrapeRun',
        on_delete=models.CASCADE,
        related_name='ticker_stats',
        help_text='The scraping run these stats belong to'
    )
    stock = models.ForeignKey(
        'stocks.Stock',
        on_delete=models.CASCADE,
        related_name='stats',
        help_text='The stock ticker these stats are for'
    )
    total_mentions = models.IntegerField(
        default=0,
        help_text='Total number of mentions (post + comments)'
    )
    post_mentions = models.IntegerField(
        default=0,
        help_text='Mentions found in post titles and content'
    )
    comment_mentions = models.IntegerField(
        default=0,
        help_text='Mentions found in comments'
    )
    unique_posts = models.IntegerField(
        default=0,
        help_text='Number of unique posts mentioning this ticker'
    )
    total_score = models.IntegerField(
        default=0,
        help_text='Sum of all post scores mentioning this ticker'
    )
    avg_score = models.FloatField(
        default=0.0,
        help_text='Average post score for posts mentioning this ticker'
    )
    avg_upvote_ratio = models.FloatField(
        default=0.0,
        help_text='Average upvote ratio for posts mentioning this ticker'
    )
    total_comments = models.IntegerField(
        default=0,
        help_text='Sum of num_comments for all posts mentioning this ticker'
    )
    controversial_posts = models.IntegerField(
        default=0,
        help_text='Number of controversial posts (ratio < 0.7 and comments > 50)'
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='When these stats were calculated'
    )

    class Meta:
        verbose_name_plural = 'Ticker stats'
        ordering = ['-total_mentions']
        unique_together = [['scrape_run', 'stock']]
        indexes = [
            models.Index(fields=['scrape_run', '-total_mentions']),
            models.Index(fields=['stock', '-created_at']),
        ]

    def __str__(self):
        return f"{self.stock.symbol}: {self.total_mentions} mentions ({self.scrape_run.run_id})"
