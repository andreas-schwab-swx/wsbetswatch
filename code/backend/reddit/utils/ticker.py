# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Ticker symbol management and matching utilities.

Provides functions for loading ticker lists, filtering, and pattern matching
in Reddit posts and comments.
"""
import re
from reddit.models import RedditComment
from stocks.models import Stock



# Global ticker list cache (lives for duration of process)
_ticker_list_cache = None


def get_ticker_list(force_reload=False):
    """
    Get list of all tracked ticker symbols with caching.

    The list is loaded once per process and cached for subsequent calls.
    For Management Commands, the process lifecycle is:
    - Command starts → list loaded once → cached during entire scrape run
    - Command ends → process terminates → cache cleared

    Returns all stocks from database including aliases. Filtering is done
    during stock import (import_stock_listings command):
    - Stocks shorter than MIN_TICKER_LENGTH are deleted
    - Blacklisted stocks are deleted
    - Only desired stocks remain in database

    Includes:
    - Primary stock tickers from NASDAQ/NYSE (filter_type=None)
    - Whitelisted symbols (filter_type='W') - commodities, crypto, etc.
    - Aliases (e.g., BTC, GLD) that point to primary stocks

    Args:
        force_reload: Force reload from database even if cached (default: False)

    Returns:
        List of all ticker symbols (primary stocks and aliases)
    """
    global _ticker_list_cache

    if _ticker_list_cache is None or force_reload:
        # Get all stocks (including aliases) - filtering already done during import
        _ticker_list_cache = list(Stock.objects.values_list('symbol', flat=True))

    return _ticker_list_cache


def count_ticker_mentions(text):
    """
    Get detailed ticker mentions with individual counts.

    Matches: AAPL, $AAPL (case-insensitive)
    Does not match: APPLE (if ticker is APPL)
    Uses negative lookbehind/lookahead for precise word boundary detection.

    Args:
        text: Text to search (post title + content + comments)

    Returns:
        Dictionary of {ticker: count} for all mentioned tickers
    """
    if not text:
        return {}

    ticker_list = get_ticker_list()

    mentions = {}
    text_upper = text.upper()

    for ticker in ticker_list:
        ticker_upper = ticker.upper()

        # Pattern matches: $TICKER or TICKER but not as part of another word
        # (?<!\w) = not preceded by word character
        # (?!\w) = not followed by word character
        pattern = rf'(?<!\w)(\${re.escape(ticker_upper)}|{re.escape(ticker_upper)})(?!\w)'
        matches = re.findall(pattern, text_upper)
        if matches:
            mentions[ticker] = len(matches)

    return mentions


def get_post_ticker_mentions(post_text, comments_text):
    """
    Get ticker mentions from post and comments separately, plus combined totals.

    Args:
        post_text: Post title and content text
        comments_text: Concatenated comments text

    Returns:
        tuple: (ticker_count, ticker_mentions, ticker_post_mentions, ticker_comments_mentions) where:
            - ticker_count: Total number of ticker mentions across post and comments
            - ticker_mentions: Combined dict of {ticker: count} for all mentions
            - ticker_post_mentions: Dict of {ticker: count} for post mentions only
            - ticker_comments_mentions: Dict of {ticker: count} for comment mentions only
    """
    # Count mentions in post and comments separately
    ticker_post_mentions = count_ticker_mentions(post_text)
    ticker_comments_mentions = count_ticker_mentions(comments_text)

    # Combine ticker mentions from post and comments
    ticker_mentions = ticker_post_mentions.copy()
    for ticker, count in ticker_comments_mentions.items():
        ticker_mentions[ticker] = ticker_mentions.get(ticker, 0) + count

    ticker_count = sum(ticker_mentions.values())

    return ticker_count, ticker_mentions, ticker_post_mentions, ticker_comments_mentions