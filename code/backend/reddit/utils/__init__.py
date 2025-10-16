# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Reddit utilities package.
"""
from .synthetic_snapshots import SyntheticSnapshotGenerator
from .scraping import (
    get_ticker_list,
    find_ticker_mentions,
    initialize_reddit,
    create_scrape_run,
    complete_scrape_run,
    save_post,
    refresh_ticker_aggregates,
    process_historical_post,
    scrape_comments_for_tickers,
    analyze_ticker_mentions,
    get_scrape_day,
    group_comments_by_scrape_day,
    save_comments,
    process_post,
)

__all__ = [
    'SyntheticSnapshotGenerator',
    'get_ticker_list',
    'find_ticker_mentions',
    'initialize_reddit',
    'create_scrape_run',
    'complete_scrape_run',
    'save_post',
    'refresh_ticker_aggregates',
    'process_historical_post',
    'scrape_comments_for_tickers',
    'analyze_ticker_mentions',
    'get_scrape_day',
    'group_comments_by_scrape_day',
    'save_comments',
    'process_post',
]
