from django.shortcuts import render
from .utils.heatmap_aggregations import (
    get_heatmap_data_posts_comments,
    get_heatmap_data_score,
    get_heatmap_data_posts_count
)


def heatmap_view(request):
    """
    Display the wallstreetbets heatmap on the home page.

    Args:
        request: HTTP request object

    Query Parameters:
        days: Number of days to display (default: 21)
        top_n: Number of top tickers to show (default: None = all)
        filter: Filter criteria (default: 'posts_comments')
                Options: 'posts_comments', 'score', 'posts_count'
        color: Color scaling mode (default: 'log_elastic')
               Options: 'log_elastic', 'linear'

    Returns:
        Rendered heatmap page
    """
    # Get parameters from URL query string
    days = int(request.GET.get('days', 21))  # Options: 7, 14, 21, 28, 44, 58
    top_n_param = request.GET.get('top_n', None)
    top_n = int(top_n_param) if top_n_param else None
    filter_criteria = request.GET.get('filter', 'posts_count')  # Options: 'posts_count', 'posts_comments', 'score'
    color_mode = request.GET.get('color', 'linear')  # Options: 'linear', 'sqrt', 'log_elastic' 
    sort_by = request.GET.get('sort', 'daily_max')  # Options: 'daily_max', 'total'

    # Select appropriate data function based on filter
    if filter_criteria == 'score':
        heatmap_data = get_heatmap_data_score(days=days, top_n=top_n, color_mode=color_mode, sort_by=sort_by)
    elif filter_criteria == 'posts_count':
        heatmap_data = get_heatmap_data_posts_count(days=days, top_n=top_n, color_mode=color_mode, sort_by=sort_by)
    else:
        # Default to posts_comments
        heatmap_data = get_heatmap_data_posts_comments(days=days, top_n=top_n, color_mode=color_mode, sort_by=sort_by)

    context = {
        'title': 'WallStreetBets Heatmap',
        'dates': heatmap_data['dates'],
        'tickers': heatmap_data['tickers'],
        'heatmap_data': heatmap_data['heatmap_data'],
        'global_max': heatmap_data['global_max'],
        'days': days,  # Pass back to template
        'top_n': top_n,  # Pass back to template
        'filter': filter_criteria,  # Pass back to template
        'color': color_mode,  # Pass back to template
        'sort': sort_by,  # Pass back to template
    }
    return render(request, 'reddit/heatmap.html', context)
