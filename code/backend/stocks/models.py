# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Stock models for managing ticker symbols and exchange data.
"""
from django.db import models


class Stock(models.Model):
    """
    Stock ticker symbol with exchange metadata.

    Stores basic information about publicly traded stocks from
    NASDAQ and NYSE exchanges for Reddit mention tracking and
    sentiment analysis.
    """
    EXCHANGE_CHOICES = [
        ('NASDAQ', 'NASDAQ'),
        ('NYSE', 'NYSE'),
    ]

    symbol = models.CharField(
        max_length=20,
        unique=True,
        help_text='Stock ticker symbol (e.g., AAPL, TSLA)'
    )
    name = models.CharField(
        max_length=255,
        help_text='Full company name'
    )
    exchange = models.CharField(
        max_length=10,
        choices=EXCHANGE_CHOICES,
        db_index=True,
        help_text='Stock exchange where the stock is listed'
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text='Timestamp when the record was created'
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text='Timestamp when the record was last updated'
    )

    class Meta:
        ordering = ['symbol']
        indexes = [
            models.Index(fields=['symbol', 'exchange']),
        ]

    def __str__(self):
        return f"{self.symbol} - {self.name}"
