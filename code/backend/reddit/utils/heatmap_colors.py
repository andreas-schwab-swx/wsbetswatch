"""
Heatmap color calculation utilities.

Provides functions for mapping values to color indices for visualization.
"""
import numpy as np


def get_heatmap_color_linear(mentions, global_max):
    """
    Calculate heatmap color index (1-26) using linear/uniform distribution.

    Distributes all colors evenly across the value range from 0 to global_max.
    Each color represents an equal range of values.

    Args:
        mentions: Number of mentions for this ticker/day
        global_max: Maximum mentions across all tickers and days

    Returns:
        int: Color index 1-26 (1=lowest, 26=highest)
    """
    if mentions == 0:
        return 1
    if global_max == 0:
        return 1

    # Linear scaling: normalize to 0.0 - 1.0
    normalized = mentions / global_max

    # Map to colors 1-26 evenly
    color_index = 1 + int(normalized * 25)

    # Ensure we don't exceed 26
    return min(26, color_index)


def get_heatmap_color_sqrt(mentions, global_max):
    """
    Calculate heatmap color index (1-26) using square root scaling with elastic top range.

    Uses square root scaling to emphasize higher values while compressing lower values.
    Better differentiation in the upper 50% of values compared to logarithmic scaling.
    The top 30% of scaled values (>= 0.7) are mapped to the top 7 colors (20-26).

    Args:
        mentions: Number of mentions for this ticker/day
        global_max: Maximum mentions across all tickers and days

    Returns:
        int: Color index 1-26 (1=lowest, 26=highest)
    """
    if mentions == 0:
        return 1
    if global_max == 0:
        return 1

    # Normalize to 0.0 - 1.0
    normalized = mentions / global_max

    # Square root scaling: compresses low values, spreads high values
    scaled = normalized ** 0.5  # 0.0 - 1.0

    # Elastic top range: Values >= 70% get mapped to top colors (20-26)
    if scaled >= 0.7:
        # Map 0.7-1.0 to colors 20-26 (top 7 colors = red range)
        top_normalized = (scaled - 0.7) / 0.3  # 0.0 - 1.0
        color_index = 20 + int(top_normalized * 6)
        return min(26, color_index)
    else:
        # Map 0.0-0.7 to colors 1-19 (lower 19 colors)
        lower_normalized = scaled / 0.7  # 0.0 - 1.0
        color_index = 1 + int(lower_normalized * 18)
        return color_index


def get_heatmap_color_log_elastic(mentions, global_max):
    """
    Calculate heatmap color index (1-26) using hybrid linear scaling with elastic top range.

    Uses linear scaling with emphasis on top values:
    - Bottom 90% of values are mapped linearly to colors 1-20 (80% of colors)
    - Top 10% of values are mapped linearly to colors 21-26 (20% of colors)
    This provides better differentiation for peak values.

    Args:
        mentions: Number of mentions for this ticker/day
        global_max: Maximum mentions across all tickers and days

    Returns:
        int: Color index 1-26 (1=lowest, 26=highest)
    """
    if mentions == 0:
        return 1
    if global_max == 0:
        return 1

    # Linear scaling
    normalized = mentions / global_max  # 0.0 - 1.0

    # Elastic top range: Top 10% of values get mapped to top 6 colors (21-26)
    if normalized >= 0.9:
        # Map 0.9-1.0 to colors 21-26 (top 6 colors = red range)
        top_normalized = (normalized - 0.9) / 0.1  # 0.0 - 1.0
        color_index = 21 + int(top_normalized * 5)
        return min(26, color_index)
    else:
        # Map 0.0-0.9 to colors 1-20 (lower 20 colors)
        lower_normalized = normalized / 0.9  # 0.0 - 1.0
        color_index = 1 + int(lower_normalized * 19)
        return min(20, color_index)

