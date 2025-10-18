# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Stock models for managing ticker symbols and exchange data.
"""
from django.db import models


class Stock(models.Model):
    """
    Stock ticker symbol with exchange metadata and filtering configuration.

    Stores basic information about publicly traded stocks from
    NASDAQ and NYSE exchanges for Reddit mention tracking and
    sentiment analysis. Also handles aliases (e.g., GLD -> GOLD)
    and filtering (blacklist/whitelist).
    """
    EXCHANGE_CHOICES = [
        ('NASDAQ', 'NASDAQ'),
        ('NYSE', 'NYSE'),
        ('OTHER', 'Other'),
    ]

    FILTER_TYPE_CHOICES = [
        ('B', 'Blacklist'),
        ('W', 'Whitelist'),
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
    alias_for = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='aliases',
        help_text='If this is an alias, reference to the main stock (e.g., GLD -> GOLD)'
    )
    filter_type = models.CharField(
        max_length=1,
        choices=FILTER_TYPE_CHOICES,
        null=True,
        blank=True,
        help_text='B=Blacklist (excluded from matching), W=Whitelist (force include)'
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
            models.Index(fields=['filter_type']),
        ]

    def __str__(self):
        return f"{self.symbol} - {self.name}"


    def get_primary_stock(self):
        """
        Get the primary stock if this is an alias.

        Returns:
            Stock: The primary stock if this is an alias, otherwise self
        """
        if self.alias_for:
            return self.alias_for
        return self
