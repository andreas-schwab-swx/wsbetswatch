# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Django admin configuration for Reddit models.
"""
from django.contrib import admin
from .models import ScrapeRun, RedditPost, TickerMention


@admin.register(ScrapeRun)
class ScrapeRunAdmin(admin.ModelAdmin):
    list_display = ['run_id', 'started_at', 'completed_at', 'status', 'posts_scraped', 'comments_scraped']
    list_filter = ['status', 'started_at']
    search_fields = ['run_id']
    readonly_fields = ['started_at', 'completed_at']
    ordering = ['-started_at']


@admin.register(RedditPost)
class RedditPostAdmin(admin.ModelAdmin):
    list_display = ['reddit_id', 'title', 'author', 'score', 'num_comments', 'created_utc', 'scrape_run']
    list_filter = ['scrape_run', 'created_utc']
    search_fields = ['reddit_id', 'title', 'author']
    readonly_fields = ['created_at']
    ordering = ['-created_utc']


@admin.register(TickerMention)
class TickerMentionAdmin(admin.ModelAdmin):
    list_display = ['stock', 'mention_text', 'found_in', 'post', 'scrape_run', 'created_at']
    list_filter = ['found_in', 'scrape_run', 'stock']
    search_fields = ['stock__symbol', 'mention_text', 'post__reddit_id']
    readonly_fields = ['created_at']
    ordering = ['-created_at']
