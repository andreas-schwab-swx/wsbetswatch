"""
Heatmap data aggregation utilities.

Provides functions for aggregating ticker mention data from various
sources and metrics for heatmap visualization.
"""
from django.db.models import Sum, Q, F, Count
from django.db.models.functions import TruncDate, TruncHour
from django.utils import timezone
from datetime import timedelta, datetime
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
    # Get latest available snapshot
    latest_snapshot = TickerMentionSnapshot.objects.order_by('-snapshot_datetime').first()
    if not latest_snapshot:
        return {
            'dates': [],
            'tickers': [],
            'heatmap_data': [],
            'global_max': 0,
            'date_columns': []
        }

    # Get current timezone (set by TimezoneMiddleware from user's browser)
    local_tz = timezone.get_current_timezone()

    # Convert latest snapshot to local time
    latest_local = timezone.localtime(latest_snapshot.snapshot_datetime, local_tz)
    today_date = latest_local.date()
    yesterday_date = today_date - timedelta(days=1)

    # Calculate start date for daily data (2 days ago and earlier)
    daily_start_date = today_date - timedelta(days=days - 1)

    # Query 1: Hourly data for today and yesterday
    today_start = timezone.make_aware(datetime.combine(today_date, datetime.min.time()), local_tz)
    yesterday_start = timezone.make_aware(datetime.combine(yesterday_date, datetime.min.time()), local_tz)
    tomorrow_start = timezone.make_aware(datetime.combine(today_date + timedelta(days=1), datetime.min.time()), local_tz)

    hourly_snapshots = TickerMentionSnapshot.objects.filter(
        post__created_utc__gte=yesterday_start,
        post__created_utc__lt=tomorrow_start
    ).annotate(
        local_hour=TruncHour('post__created_utc', tzinfo=local_tz)
    ).values('stock__symbol', 'local_hour').annotate(
        posts_count=Count('post', distinct=True)
    ).order_by('stock__symbol', 'local_hour')

    # Query 2: Daily data for all dates (including today and yesterday for summary columns)
    daily_snapshots = TickerMentionSnapshot.objects.annotate(
        local_date=TruncDate('post__created_utc', tzinfo=local_tz)
    ).values('stock__symbol', 'local_date').annotate(
        posts_count=Count('post', distinct=True)
    ).order_by('stock__symbol', 'local_date')

    # Build ticker_data dictionary with mixed hourly/daily keys
    ticker_data = {}

    # Add hourly data
    for snapshot in hourly_snapshots:
        ticker = snapshot['stock__symbol']
        local_hour = snapshot['local_hour']
        posts_count = snapshot['posts_count'] or 0

        if ticker not in ticker_data:
            ticker_data[ticker] = {}

        ticker_data[ticker][local_hour] = posts_count

    # Add daily data
    for snapshot in daily_snapshots:
        ticker = snapshot['stock__symbol']
        local_date = snapshot['local_date']
        posts_count = snapshot['posts_count'] or 0

        if ticker not in ticker_data:
            ticker_data[ticker] = {}

        ticker_data[ticker][local_date] = posts_count

    if not ticker_data:
        return {
            'dates': [],
            'tickers': [],
            'heatmap_data': [],
            'global_max': 0,
            'date_columns': []
        }

    # Build date_columns structure with hourly and daily columns
    date_columns = []

    # Add today (hourly column)
    # Hours in descending order (newest first): 13, 12, 11, ..., 0
    today_hours = latest_local.hour + 1  # Include current hour
    date_columns.append({
        'type': 'hourly',
        'date': today_date,
        'hours': today_hours,
        'label': today_date.strftime('%m-%d'),
        'keys': [today_start + timedelta(hours=h) for h in range(today_hours - 1, -1, -1)]
    })

    # Add yesterday (hourly column - always 24 hours)
    # Hours in descending order (newest first): 23, 22, 21, ..., 0
    date_columns.append({
        'type': 'hourly',
        'date': yesterday_date,
        'hours': 24,
        'label': yesterday_date.strftime('%m-%d'),
        'keys': [yesterday_start + timedelta(hours=h) for h in range(23, -1, -1)]
    })

    # Add daily columns for all dates (including today and yesterday as summaries)
    for i in range(days):
        day_date = today_date - timedelta(days=i)
        if day_date >= daily_start_date:
            date_columns.append({
                'type': 'daily',
                'date': day_date,
                'hours': 24,
                'label': day_date.strftime('%m-%d'),
                'keys': [day_date]
            })

    # Calculate column widths
    total_units = (today_hours * 2) + (24 * 2) + (len(date_columns) - 2) * 24
    for col in date_columns:
        if col['type'] == 'hourly':
            units = col['hours'] * 2
        else:
            units = 24
        col['width'] = (units / total_units) * 100 if total_units > 0 else 0

    # Sort tickers by strategy
    ticker_symbols = sort_tickers_by_strategy(ticker_data, sort_by)

    # Apply top_n limit if specified
    if top_n:
        ticker_symbols = ticker_symbols[:top_n]

    # Build heatmap data structure manually (can't use old helper)
    color_func = {
        'linear': get_heatmap_color_linear,
        'sqrt': get_heatmap_color_sqrt,
        'log_elastic': get_heatmap_color_log_elastic
    }.get(color_mode, get_heatmap_color_log_elastic)

    # Find global max
    # Hourly values are multiplied by 24 to make them comparable with daily totals
    # This way, hourly peaks are properly reflected in the color scale
    all_values = []
    for ticker, data in ticker_data.items():
        for key, value in data.items():
            # Check if key is a datetime (hourly) or date (daily)
            if hasattr(key, 'hour'):
                # Hourly value - multiply by 24 to project to daily equivalent
                all_values.append(value * 24)
            else:
                # Daily value - use as is
                all_values.append(value)
    global_max = max(all_values) if all_values else 0

    # Build columns list (header info only)
    columns = []
    for col in date_columns:
        columns.append({
            'date': col['date'],
            'type': col['type'],
            'width': col['width'],
            'label': col['label'],
            'hours': col.get('hours', 24)
        })

    # Build ticker_rows - one row per ticker with cells in column order
    ticker_rows = []
    for ticker in ticker_symbols:
        cells = []
        for col in date_columns:
            if col['type'] == 'hourly':
                # For hourly columns, provide individual hour values
                hourly_values = []
                total_value = 0
                num_hours = len(col['keys'])
                hour_width = (100.0 / num_hours) if num_hours > 0 else 100.0

                for key in col['keys']:
                    value = ticker_data.get(ticker, {}).get(key, 0)
                    total_value += value
                    # Multiply hourly value by 24 for color calculation (comparable to daily)
                    color_index = color_func(value * 24, global_max)
                    hourly_values.append({
                        'hour': key.hour if hasattr(key, 'hour') else 0,
                        'value': value,
                        'color': color_index,
                        'width': hour_width
                    })

                cells.append({
                    'type': 'hourly',
                    'width': col['width'],
                    'mentions': total_value,
                    'hourly_values': hourly_values,
                    'color': color_func(total_value, global_max)
                })
            else:
                # For daily columns, sum all values
                total_value = 0
                for key in col['keys']:
                    total_value += ticker_data.get(ticker, {}).get(key, 0)

                color_index = color_func(total_value, global_max)
                cells.append({
                    'type': 'daily',
                    'width': col['width'],
                    'mentions': total_value,
                    'color': color_index
                })

        ticker_rows.append({
            'ticker': ticker,
            'cells': cells
        })

    # Legacy dates list for compatibility
    dates = [col['date'] for col in date_columns]

    return {
        'dates': dates,
        'tickers': ticker_symbols,
        'columns': columns,
        'ticker_rows': ticker_rows,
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

    # Get current timezone (set by TimezoneMiddleware from user's browser)
    # Falls back to settings.TIME_ZONE if not set
    local_tz = timezone.get_current_timezone()

    # Get all data in ONE query (group by ticker and LOCAL date)
    # TruncDate with tzinfo converts UTC timestamps to user's timezone before extracting date
    snapshots = TickerMentionSnapshot.objects.annotate(
        local_date=TruncDate('snapshot_datetime', tzinfo=local_tz)
    ).values('stock__symbol', 'local_date').annotate(
        mentions=Sum('post_mention_count') + Sum('comment_mention_count')
    ).order_by('stock__symbol', 'local_date')

    # Build ticker_data dictionary from single query result
    # Keys are now date objects in local timezone
    ticker_data = {}
    for snapshot in snapshots:
        ticker = snapshot['stock__symbol']
        local_date = snapshot['local_date']
        mentions = snapshot['mentions'] or 0

        if ticker not in ticker_data:
            ticker_data[ticker] = {}

        ticker_data[ticker][local_date] = mentions

    # Determine date range from actual data
    if not ticker_data:
        return {
            'dates': [],
            'tickers': [],
            'heatmap_data': [],
            'global_max': 0
        }

    # Get max date from ticker_data (already in local timezone)
    all_dates = set()
    for data in ticker_data.values():
        all_dates.update(data.keys())

    end_date = max(all_dates)
    start_date = end_date - timedelta(days=days - 1)

    # Sort tickers by strategy
    ticker_symbols = sort_tickers_by_strategy(ticker_data, sort_by)

    # Apply top_n limit if specified
    if top_n:
        ticker_symbols = ticker_symbols[:top_n]

    # Build heatmap structure using helper function
    columns, ticker_rows, global_max = build_heatmap_structure(ticker_symbols, ticker_data, start_date, days, color_mode)
    dates = [start_date + timedelta(days=i) for i in range(days)]

    return {
        'dates': dates,
        'tickers': ticker_symbols,
        'columns': columns,
        'ticker_rows': ticker_rows,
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

    # Get current timezone (set by TimezoneMiddleware from user's browser)
    # Falls back to settings.TIME_ZONE if not set
    local_tz = timezone.get_current_timezone()

    # Get all data in ONE query (group by ticker and LOCAL date)
    # TruncDate with tzinfo converts UTC timestamps to user's timezone before extracting date
    snapshots = TickerMentionSnapshot.objects.annotate(
        local_date=TruncDate('snapshot_datetime', tzinfo=local_tz)
    ).values('stock__symbol', 'local_date').annotate(
        score_sum=Sum(
            'post__snapshots__score',
            filter=Q(post__snapshots__snapshot_datetime__date=F('local_date'))
        )
    ).order_by('stock__symbol', 'local_date')

    # Build ticker_data dictionary from single query result
    # Keys are now date objects in local timezone
    ticker_data = {}
    for snapshot in snapshots:
        ticker = snapshot['stock__symbol']
        local_date = snapshot['local_date']
        score_sum = snapshot['score_sum'] or 0

        if ticker not in ticker_data:
            ticker_data[ticker] = {}

        ticker_data[ticker][local_date] = score_sum

    # Determine date range from actual data
    if not ticker_data:
        return {
            'dates': [],
            'tickers': [],
            'heatmap_data': [],
            'global_max': 0
        }

    # Get max date from ticker_data (already in local timezone)
    all_dates = set()
    for data in ticker_data.values():
        all_dates.update(data.keys())

    end_date = max(all_dates)
    start_date = end_date - timedelta(days=days - 1)

    # Sort tickers by strategy
    ticker_symbols = sort_tickers_by_strategy(ticker_data, sort_by)

    # Apply top_n limit if specified
    if top_n:
        ticker_symbols = ticker_symbols[:top_n]

    # Build heatmap structure using helper function
    columns, ticker_rows, global_max = build_heatmap_structure(ticker_symbols, ticker_data, start_date, days, color_mode)
    dates = [start_date + timedelta(days=i) for i in range(days)]

    return {
        'dates': dates,
        'tickers': ticker_symbols,
        'columns': columns,
        'ticker_rows': ticker_rows,
        'global_max': global_max
    }


def build_heatmap_structure(ticker_symbols, ticker_data, start_date, days, color_mode='log_elastic'):
    """
    Build heatmap data structure from ticker data.

    Helper function to reduce code duplication across aggregation functions.
    Returns optimized structure for O(n*m) template rendering.

    Args:
        ticker_symbols: List of ticker symbols
        ticker_data: Dict mapping ticker symbols to {date: value} dicts
        start_date: Start date for the date range
        days: Number of days to include
        color_mode: Color scaling mode ('linear', 'sqrt', 'log_elastic')

    Returns:
        tuple: (columns list, ticker_rows list, global_max value)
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

    # Build columns list (header info)
    columns = []
    for d in dates:
        columns.append({
            'date': d,
            'type': 'daily',
            'label': d.strftime('%m-%d')
        })

    # Build ticker_rows - one row per ticker with cells in column order
    ticker_rows = []
    for ticker in ticker_symbols:
        cells = []
        for d in dates:
            value = ticker_data[ticker].get(d, 0)
            color_index = color_function(value, global_max)
            cells.append({
                'type': 'daily',
                'mentions': value,
                'color': color_index
            })
        ticker_rows.append({
            'ticker': ticker,
            'cells': cells
        })

    return columns, ticker_rows, global_max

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
