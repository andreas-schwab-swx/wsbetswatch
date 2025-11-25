"""
Logging helper functions for Reddit scraping operations.

Provides structured logging for post processing with consistent formatting
and categorized skip reasons.
"""
import logging


logger = logging.getLogger('reddit')


def log_scraping_header():
    """
    Log table header for post scraping output.
    """
    separator = '=' * 135
    logger.info(separator)
    logger.info(
        f'{"Reason":16} {"Title":<50} '
        f'{"Age":>5}  '
        f'{"Score":>6} '
        f'{"Comm":>5} '
        f'{"Cross":>5} '
        f'{"Ratio":>5}'
    )
    logger.info(separator)


def remove_emojis(text):
    """
    Remove emoji and special unicode characters from text.

    Args:
        text: Input text

    Returns:
        Text with only ASCII and common latin characters
    """
    return ''.join(char for char in text if (0x20 <= ord(char) <= 0x7E) or (0xA0 <= ord(char) <= 0xFF))


def log_post_skip(reason_code, praw_post, post_age_hours, **extra):
    """
    Log skipped post with reason code.

    Args:
        reason_code: Skip reason:
            New posts (1-7):
                1 = Post already exists in database
                2 = Post created in current hour (incomplete)
                3 = Score below minimum threshold
                4 = Comments below minimum threshold
                5 = No comments data available
                6 = Ticker mentions below threshold
                7 = No snapshots could be created (no activity in completed hours)
            Existing posts (11-15):
                11 = Snapshot for current hour already exists
                12 = Post has no snapshots (database error)
                13 = Invalid PRAW data (corrupt API response)
                14 = Insufficient activity since last snapshot
                15 = No snapshots created (no activity in completed hours)
        praw_post: PRAW Reddit post object
        post_age_hours: Post age in hours
        **extra: Additional context (min_required, ticker_count, etc.)
    """
    reasons = {
        1: 'exists',
        2: 'current hour',
        3: 'low score',
        4: 'low comments',
        5: 'no comment data',
        6: 'low tickers',
        7: 'no snapshots',
        11: 'snapshot exists',
        12: 'no snapshots',
        13: 'invalid data',
        14: 'low activity',
        15: 'no activity',
    }

    title_clean = remove_emojis(praw_post.title)
    title_short = title_clean[:47] + '...' if len(title_clean) > 50 else title_clean
    reason = reasons.get(reason_code, 'unknown')
    reason_label = f'({reason_code}-{reason})'
    extra_str = f' [{", ".join(f"{k}={v}" for k, v in extra.items())}]' if extra else ''

    logger.debug(
        f'{reason_label:16} {title_short:<50} '
        f'{post_age_hours:>5.1f}h '
        f'{praw_post.score:>6} '
        f'{praw_post.num_comments:>5} '
        f'{praw_post.num_crossposts:>5} '
        f'{praw_post.upvote_ratio:>5.2f}'
        f'{extra_str}'
    )


def log_post_accept(praw_post, post_age_hours, ticker_count, ticker_mentions, distribution=None, ignored_comments=0):
    """
    Log accepted post with full details.

    Args:
        praw_post: PRAW Reddit post object
        post_age_hours: Post age in hours
        ticker_count: Total ticker mention count
        ticker_mentions: Dict of ticker symbols and their counts
        distribution: Optional list of hourly percentages
        ignored_comments: Optional number of ignored comments
    """
    title_clean = remove_emojis(praw_post.title)
    title_short = title_clean[:47] + '...' if len(title_clean) > 50 else title_clean

    # Format top 5 ticker details
    ticker_detail = ', '.join([
        f'{t}:{c}' for t, c in sorted(ticker_mentions.items(), key=lambda x: x[1], reverse=True)[:5]
    ]) or '-'

    # Base message with all columns aligned to header
    log_msg = (
        f'{"":16} {title_short:<50} '
        f'{post_age_hours:>5.1f}h '
        f'{praw_post.score:>6} '
        f'{praw_post.num_comments:>5} '
        f'{praw_post.num_crossposts:>5} '
        f'{praw_post.upvote_ratio:>5.2f} '
        f'Ticker: {ticker_detail}'
    )

    # Add distribution if available
    if distribution:
        dist_str = ', '.join([f'{d:.1%}' for d in distribution])
        log_msg += f' | Dist: {dist_str}'
        if ignored_comments > 0:
            log_msg += f' (Ign:{ignored_comments})'

    logger.info(log_msg)
