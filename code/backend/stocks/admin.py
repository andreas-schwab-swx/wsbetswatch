from django.contrib import admin
from .models import Stock


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = ['symbol', 'name', 'exchange', 'created_at']
    list_filter = ['exchange']
    search_fields = ['symbol', 'name']
    ordering = ['symbol']
