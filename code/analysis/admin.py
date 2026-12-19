# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Django admin configuration for Analysis models.
"""
from django.contrib import admin
from .models import TickerStats


@admin.register(TickerStats)
class TickerStatsAdmin(admin.ModelAdmin):
    list_display = ['stock', 'scrape_run', 'total_mentions', 'post_mentions', 'comment_mentions', 'unique_posts', 'created_at']
    list_filter = ['scrape_run', 'created_at']
    search_fields = ['stock__symbol', 'stock__name']
    readonly_fields = ['created_at']
    ordering = ['-total_mentions']
