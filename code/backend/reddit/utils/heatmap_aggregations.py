"""
Heatmap data aggregation utilities.

Provides functions for aggregating ticker mention data from various
sources and metrics for heatmap visualization.
"""
from django.db.models import Sum, Q, F, Count
from datetime import timedelta
from ..models import TickerMentionSnapshot
from .heatmap_colors import get_heatmap_color_linear, get_heatmap_color_sqrt, get_heatmap_color_log_elastic


def get_heatmap_data_posts_count(days=21, top_n=None, color_mode='log_elastic', sort_by='daily_max'):
    """
    Aggregate ticker data by number of posts mentioning each ticker.

    Counts distinct posts (not mentions) where ticker appears.

    Args:
        days: Number of days to include (default: 21)
        top_n: Number of top tickers to show (default: None = all tickers)
        color_mode: Color scaling mode ('log_elastic' or 'linear')
        sort_by: Sorting strategy ('daily_max' or 'total')

    Returns:
        dict: Contains dates, tickers, heatmap_data, and global_max
    """
    # Get latest available date
    latest_snapshot = TickerMentionSnapshot.objects.order_by('-snapshot_datetime').first()
    if not latest_snapshot:
        return {
            'dates': [],
            'tickers': [],
            'heatmap_data': [],
            'global_max': 0
        }

    end_date = latest_snapshot.snapshot_datetime
    start_date = end_date - timedelta(days=days - 1)

    # Get all unique tickers in the date range
    all_tickers = TickerMentionSnapshot.objects.filter(
        snapshot_datetime__gte=start_date,
        snapshot_datetime__lte=end_date
    ).values_list('stock__symbol', flat=True).distinct()

    # Get data for each ticker
    ticker_data = {}
    for ticker in all_tickers:
        snapshots = TickerMentionSnapshot.objects.filter(
            stock__symbol=ticker,
            snapshot_datetime__gte=start_date,
            snapshot_datetime__lte=end_date
        ).values('snapshot_datetime').annotate(
            posts_count=Count('post', distinct=True)
        ).order_by('snapshot_datetime')

        ticker_data[ticker] = {d['snapshot_datetime']: d['posts_count'] or 0 for d in snapshots}

    # Sort tickers by strategy
    ticker_symbols = sort_tickers_by_strategy(ticker_data, sort_by)

    # Apply top_n limit if specified
    if top_n:
        ticker_symbols = ticker_symbols[:top_n]

    # Build heatmap structure using helper function
    heatmap_data, global_max = build_heatmap_structure(ticker_symbols, ticker_data, start_date, days, color_mode)
    dates = [start_date + timedelta(days=i) for i in range(days)]

    return {
        'dates': dates,
        'tickers': ticker_symbols,
        'heatmap_data': heatmap_data,
        'global_max': global_max
    }


def get_heatmap_data_posts_comments(days=21, top_n=None, color_mode='log_elastic', sort_by='total'):
    """
    Aggregate ticker mention data (posts + comments) for heatmap visualization.

    Args:
        days: Number of days to include (default: 21)
        top_n: Number of top tickers to show (default: None = all tickers)
        color_mode: Color scaling mode ('log_elastic' or 'linear')
        sort_by: Sorting strategy ('daily_max' or 'total')

    Returns:
        dict: Contains dates, tickers, heatmap_data, and global_max
    """
    # Get latest available date
    latest_snapshot = TickerMentionSnapshot.objects.order_by('-snapshot_datetime').first()
    if not latest_snapshot:
        return {
            'dates': [],
            'tickers': [],
            'heatmap_data': [],
            'global_max': 0
        }

    end_date = latest_snapshot.snapshot_datetime
    start_date = end_date - timedelta(days=days - 1)

    # Get all unique tickers in the date range
    all_tickers = TickerMentionSnapshot.objects.filter(
        snapshot_datetime__gte=start_date,
        snapshot_datetime__lte=end_date
    ).values_list('stock__symbol', flat=True).distinct()

    # Get all data for these tickers in date range (mentions per day)
    ticker_data = {}
    for ticker in all_tickers:
        snapshots = TickerMentionSnapshot.objects.filter(
            stock__symbol=ticker,
            snapshot_datetime__gte=start_date,
            snapshot_datetime__lte=end_date
        ).values('snapshot_datetime').annotate(
            mentions=Sum('post_mention_count') + Sum('comment_mention_count')
        ).order_by('snapshot_datetime')

        ticker_data[ticker] = {d['snapshot_datetime']: d['mentions'] or 0 for d in snapshots}

    # Sort tickers by strategy
    ticker_symbols = sort_tickers_by_strategy(ticker_data, sort_by)

    # Apply top_n limit if specified
    if top_n:
        ticker_symbols = ticker_symbols[:top_n]

    # Build heatmap structure using helper function
    heatmap_data, global_max = build_heatmap_structure(ticker_symbols, ticker_data, start_date, days, color_mode)
    dates = [start_date + timedelta(days=i) for i in range(days)]

    return {
        'dates': dates,
        'tickers': ticker_symbols,
        'heatmap_data': heatmap_data,
        'global_max': global_max
    }


def get_heatmap_data_score(days=21, top_n=None, color_mode='log_elastic', sort_by='total'):
    """
    Aggregate ticker score data for heatmap visualization.

    Uses the sum of post scores where the ticker was mentioned.
    Only counts the PostSnapshot from the same date as the TickerMentionSnapshot.

    Args:
        days: Number of days to include (default: 21)
        top_n: Number of top tickers to show (default: None = all tickers)
        color_mode: Color scaling mode ('log_elastic' or 'linear')

    Returns:
        dict: Contains dates, tickers, heatmap_data, and global_max
    """
    from ..models import PostSnapshot

    # Get latest available date
    latest_snapshot = TickerMentionSnapshot.objects.order_by('-snapshot_datetime').first()
    if not latest_snapshot:
        return {
            'dates': [],
            'tickers': [],
            'heatmap_data': [],
            'global_max': 0
        }

    end_date = latest_snapshot.snapshot_datetime
    start_date = end_date - timedelta(days=days - 1)

    # Get all unique tickers in the date range
    all_tickers = TickerMentionSnapshot.objects.filter(
        snapshot_datetime__gte=start_date,
        snapshot_datetime__lte=end_date
    ).values_list('stock__symbol', flat=True).distinct()

    # Get all data for these tickers in date range (score per day)
    ticker_data = {}
    for ticker in all_tickers:
        # Get sum of post scores per day for this ticker
        # Only sum PostSnapshots from the same date
        snapshots = TickerMentionSnapshot.objects.filter(
            stock__symbol=ticker,
            snapshot_datetime__gte=start_date,
            snapshot_datetime__lte=end_date
        ).values('snapshot_datetime').annotate(
            score_sum=Sum(
                'post__snapshots__score',
                filter=Q(post__snapshots__snapshot_datetime=F('snapshot_datetime'))
            )
        ).order_by('snapshot_datetime')

        ticker_data[ticker] = {d['snapshot_datetime']: d['score_sum'] or 0 for d in snapshots}

    # Sort tickers by strategy
    ticker_symbols = sort_tickers_by_strategy(ticker_data, sort_by)

    # Apply top_n limit if specified
    if top_n:
        ticker_symbols = ticker_symbols[:top_n]

    # Build heatmap structure using helper function
    heatmap_data, global_max = build_heatmap_structure(ticker_symbols, ticker_data, start_date, days, color_mode)
    dates = [start_date + timedelta(days=i) for i in range(days)]

    return {
        'dates': dates,
        'tickers': ticker_symbols,
        'heatmap_data': heatmap_data,
        'global_max': global_max
    }

def build_heatmap_structure(ticker_symbols, ticker_data, start_date, days, color_mode='log_elastic'):
    """
    Build heatmap data structure from ticker data.

    Helper function to reduce code duplication across aggregation functions.

    Args:
        ticker_symbols: List of ticker symbols
        ticker_data: Dict mapping ticker symbols to {date: value} dicts
        start_date: Start date for the date range
        days: Number of days to include
        color_mode: Color scaling mode ('linear', 'sqrt', 'log_elastic')

    Returns:
        tuple: (heatmap_data list, global_max value)
    """
    # Find global max and collect all values
    all_values = []
    for data in ticker_data.values():
        all_values.extend(data.values())
    global_max = max(all_values) if all_values else 0

    # Generate date range
    dates = [start_date + timedelta(days=i) for i in range(days)]

    # Select color function based on mode
    if color_mode == 'linear':
        color_function = get_heatmap_color_linear
    elif color_mode == 'sqrt':
        color_function = get_heatmap_color_sqrt
    else:
        color_function = get_heatmap_color_log_elastic

    # Build heatmap data structure
    heatmap_data = []
    for d in dates:
        row = {
            'date': d,
            'values': []
        }
        for ticker in ticker_symbols:
            value = ticker_data[ticker].get(d, 0)
            color_index = color_function(value, global_max)
            row['values'].append({
                'ticker': ticker,
                'mentions': value,  # Use 'mentions' key for consistency in template
                'color': color_index
            })
        heatmap_data.append(row)

    return heatmap_data, global_max

def sort_tickers_by_strategy(ticker_data, sort_by='daily_max'):
    """
    Sort tickers by specified strategy.

    Args:
        ticker_data: Dict mapping ticker symbols to {date: value} dicts
        sort_by: Sorting strategy ('daily_max' or 'total')

    Returns:
        list: Sorted ticker symbols
    """
    ticker_metrics = {}

    for ticker, daily_values in ticker_data.items():
        if not daily_values:
            continue

        if sort_by == 'daily_max':
            # Sort by maximum single-day value
            metric = max(daily_values.values())
        else:  # sort_by == 'total'
            # Sort by sum of all values
            metric = sum(daily_values.values())

        if metric > 0:
            ticker_metrics[ticker] = metric

    # Sort tickers by metric (descending)
    return sorted(ticker_metrics.keys(), key=lambda t: ticker_metrics[t], reverse=True)
