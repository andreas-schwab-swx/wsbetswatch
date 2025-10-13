# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Django admin configuration for Reddit models.
"""
from django.contrib import admin
from .models import ScrapeRun, RedditPost, PostTickerMention


@admin.register(ScrapeRun)
class ScrapeRunAdmin(admin.ModelAdmin):
    list_display = ['run_id', 'started_at', 'completed_at', 'status', 'posts_scraped', 'comments_scraped', 'comments_count', 'time_window_days', 'min_score']
    list_filter = ['status', 'started_at']
    search_fields = ['run_id']
    readonly_fields = ['started_at', 'completed_at']
    ordering = ['-started_at']


@admin.register(RedditPost)
class RedditPostAdmin(admin.ModelAdmin):
    list_display = ['reddit_id', 'title', 'author', 'score', 'upvote_ratio', 'comments_count', 'created_utc', 'scrape_run']
    list_filter = ['scrape_run', 'created_utc']
    search_fields = ['reddit_id', 'title', 'author']
    ordering = ['-created_utc']


@admin.register(PostTickerMention)
class PostTickerMentionAdmin(admin.ModelAdmin):
    list_display = ['stock', 'post', 'post_mention_count', 'comment_mention_count', 'total_mentions']
    list_filter = ['stock']
    search_fields = ['stock__symbol', 'post__reddit_id']
    ordering = ['-post_mention_count', '-comment_mention_count']

    def total_mentions(self, obj):
        return obj.post_mention_count + obj.comment_mention_count
    total_mentions.short_description = 'Total'
