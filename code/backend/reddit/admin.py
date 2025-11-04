# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Django admin configuration for Reddit models.
"""
from django.contrib import admin
from django.shortcuts import render
from django.apps import apps
from .models import ScrapeRun, RedditPost, PostSnapshot, TickerMentionSnapshot, HourlyTickerAggregate


@admin.register(ScrapeRun)
class ScrapeRunAdmin(admin.ModelAdmin):
    list_display = ['run_id', 'started_utc', 'completed_utc', 'status', 'posts_scraped', 'comments_count', 'comments_scraped', 'display_config']
    list_filter = ['status', 'started_utc']
    search_fields = ['run_id']
    readonly_fields = ['started_utc', 'completed_utc', 'config']
    ordering = ['-started_utc']

    def display_config(self, obj):
        """Display config as readable string."""
        if not obj.config:
            return '-'
        parts = []
        if 'time_window_hours' in obj.config:
            parts.append(f"TW:{obj.config['time_window_hours']}h")
        if 'tracking_window_hours' in obj.config:
            parts.append(f"TR:{obj.config['tracking_window_hours']}h")
        if 'smoothing_window_hours' in obj.config:
            parts.append(f"SM:{obj.config['smoothing_window_hours']}h")
        if 'min_score' in obj.config:
            parts.append(f"S:{obj.config['min_score']}")
        if 'min_comments' in obj.config:
            parts.append(f"C:{obj.config['min_comments']}")
        if 'ticker_threshold' in obj.config:
            parts.append(f"T:{obj.config['ticker_threshold']}")
        return ' | '.join(parts) if parts else '-'
    display_config.short_description = 'Config'


@admin.register(RedditPost)
class RedditPostAdmin(admin.ModelAdmin):
    list_display = ['reddit_id', 'title', 'author', 'created_utc', 'scrape_run']
    list_filter = ['scrape_run', 'created_utc']
    search_fields = ['reddit_id', 'title', 'author']
    ordering = ['-created_utc']


@admin.register(PostSnapshot)
class PostSnapshotAdmin(admin.ModelAdmin):
    list_display = ['post', 'snapshot_datetime', 'score', 'score_delta', 'comments_count', 'comments_delta', 'upvote_ratio', 'scrape_run']
    list_filter = ['snapshot_datetime', 'scrape_run']
    search_fields = ['post__reddit_id', 'post__title']
    ordering = ['-snapshot_datetime', '-score_delta']
    readonly_fields = ['score_delta', 'comments_delta']


@admin.register(TickerMentionSnapshot)
class TickerMentionSnapshotAdmin(admin.ModelAdmin):
    list_display = ['stock', 'post', 'snapshot_datetime', 'post_mention_count', 'post_mention_delta', 'comment_mention_count', 'comment_mention_delta', 'total_mentions', 'scrape_run']
    list_filter = ['snapshot_datetime', 'stock', 'scrape_run']
    search_fields = ['stock__symbol', 'post__reddit_id', 'post__title']
    ordering = ['-snapshot_datetime', '-post_mention_count']
    readonly_fields = ['post_mention_delta', 'comment_mention_delta']

    def total_mentions(self, obj):
        return obj.post_mention_count + obj.comment_mention_count
    total_mentions.short_description = 'Total'


@admin.register(HourlyTickerAggregate)
class HourlyTickerAggregateAdmin(admin.ModelAdmin):
    list_display = ['stock', 'snapshot_datetime', 'total_mentions', 'mentions_delta', 'posts_count', 'posts_delta', 'avg_score', 'total_score', 'total_comments', 'avg_upvote_ratio']
    list_filter = ['snapshot_datetime']
    search_fields = ['stock__symbol']
    ordering = ['-snapshot_datetime', '-total_mentions']
    readonly_fields = ['stock', 'snapshot_datetime', 'total_mentions', 'posts_count', 'total_score', 'avg_score', 'total_comments', 'avg_upvote_ratio', 'mentions_delta', 'posts_delta']

    def has_add_permission(self, request):
        # This is a materialized view, cannot add records manually
        return False

    def has_delete_permission(self, request, obj=None):
        # This is a materialized view, cannot delete records manually
        return False


def database_stats_view(request):
    """
    Display database statistics with model counts.

    Args:
        request: HTTP request object

    Returns:
        Rendered template with database statistics
    """
    # Check if user is staff
    if not request.user.is_staff:
        from django.contrib.admin.views.decorators import staff_member_required
        return staff_member_required(lambda r: None)(request)

    stats = []

    # Get all registered models
    for model in apps.get_models():
        stats.append({
            'app_label': model._meta.app_label,
            'model_name': model._meta.model_name,
            'verbose_name': model._meta.verbose_name_plural.title(),
            'count': model.objects.count(),
        })

    # Sort by app_label, then by verbose_name
    stats.sort(key=lambda x: (x['app_label'], x['verbose_name']))

    context = {
        'stats': stats,
        'title': 'Database Statistics',
        'site_title': admin.site.site_title,
        'site_header': admin.site.site_header,
    }

    return render(request, 'admin/database_stats.html', context)


