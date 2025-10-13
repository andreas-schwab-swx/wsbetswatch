# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Django admin configuration for Reddit models.
"""
from django.contrib import admin
from .models import ScrapeRun, RedditPost, PostSnapshot, PostTickerMentionSnapshot, DailyTickerAggregate


@admin.register(ScrapeRun)
class ScrapeRunAdmin(admin.ModelAdmin):
    list_display = ['run_id', 'started_at', 'completed_at', 'status', 'posts_scraped', 'comments_count', 'comments_scraped', 'time_window_days', 'min_score']
    list_filter = ['status', 'started_at']
    search_fields = ['run_id']
    readonly_fields = ['started_at', 'completed_at']
    ordering = ['-started_at']


@admin.register(RedditPost)
class RedditPostAdmin(admin.ModelAdmin):
    list_display = ['reddit_id', 'title', 'author', 'created_utc', 'scrape_run']
    list_filter = ['scrape_run', 'created_utc']
    search_fields = ['reddit_id', 'title', 'author']
    ordering = ['-created_utc']


@admin.register(PostSnapshot)
class PostSnapshotAdmin(admin.ModelAdmin):
    list_display = ['post', 'snapshot_date', 'score', 'score_delta', 'comments_count', 'comments_delta', 'upvote_ratio', 'scrape_run']
    list_filter = ['snapshot_date', 'scrape_run']
    search_fields = ['post__reddit_id', 'post__title']
    ordering = ['-snapshot_date', '-score_delta']
    readonly_fields = ['score_delta', 'comments_delta']


@admin.register(PostTickerMentionSnapshot)
class PostTickerMentionSnapshotAdmin(admin.ModelAdmin):
    list_display = ['stock', 'post', 'snapshot_date', 'post_mention_count', 'post_mention_delta', 'comment_mention_count', 'comment_mention_delta', 'total_mentions', 'scrape_run']
    list_filter = ['snapshot_date', 'stock', 'scrape_run']
    search_fields = ['stock__symbol', 'post__reddit_id', 'post__title']
    ordering = ['-snapshot_date', '-post_mention_count']
    readonly_fields = ['post_mention_delta', 'comment_mention_delta']

    def total_mentions(self, obj):
        return obj.post_mention_count + obj.comment_mention_count
    total_mentions.short_description = 'Total'


@admin.register(DailyTickerAggregate)
class DailyTickerAggregateAdmin(admin.ModelAdmin):
    list_display = ['stock', 'snapshot_date', 'total_mentions', 'mentions_delta', 'posts_count', 'posts_delta', 'avg_score', 'total_score', 'total_comments', 'avg_upvote_ratio']
    list_filter = ['snapshot_date']
    search_fields = ['stock__symbol']
    ordering = ['-snapshot_date', '-total_mentions']
    readonly_fields = ['stock', 'snapshot_date', 'total_mentions', 'posts_count', 'total_score', 'avg_score', 'total_comments', 'avg_upvote_ratio', 'mentions_delta', 'posts_delta']

    def has_add_permission(self, request):
        # This is a materialized view, cannot add records manually
        return False

    def has_delete_permission(self, request, obj=None):
        # This is a materialized view, cannot delete records manually
        return False
