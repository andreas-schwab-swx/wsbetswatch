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
    separator = '=' * 145
    logger.info(separator)
    logger.info(
        f'{"Reason":16} {"Post-ID":<10} {"Title":<50} '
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
            New posts (1-6):
                1 = Post already exists in database
                2 = Post created in current hour (incomplete)
                3 = 0 comments for post
                4 = Ticker mentions below TICKER_THRESHOLD
                5 = All hours have less then MIN_COMMENTS (no activity in completed hours)
                6 = Average score per hour is below MIN_SCORE
            Existing posts (10-12, plus shared 4-6):
                4 = Ticker mentions below threshold
                5 = All hours have less then MIN_COMMENTS (no activity in completed hours)
                6 = Average score per hour is below MIN_SCORE
                10 = Snapshot for current hour already exists
                11 = Post has no snapshots (database error)
                12 = Invalid PRAW data (corrupt API response)
        praw_post: PRAW Reddit post object
        post_age_hours: Post age in hours
        **extra: Additional context (min_required, ticker_count, etc.)
    """
    # max: '12345678901' = 11 digits
    reasons = {
        1: 'exists',
        2: 'current hr',
        3: '0 comments',
        4: '< TICKR_THR',
        5: '< MIN_CMNTS',
        6: '< MIN_SCR',
        10: 'snapsh ex',
        11: 'no snapsh',
        12: 'invalid d',
    }

    title_clean = remove_emojis(praw_post.title)
    title_short = title_clean[:47] + '...' if len(title_clean) > 50 else title_clean
    reason = reasons.get(reason_code, 'unknown')
    reason_label = f'({reason_code}: {reason})'
    extra_str = f' [{", ".join(f"{k}={v}" for k, v in extra.items())}]' if extra else ''

    logger.debug(
        f'{reason_label:16} {praw_post.id:<10} {title_short:<50} '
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
        distribution: Optional list of (hour_timestamp, percentage) tuples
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
        f'{"":16} {praw_post.id:<10} {title_short:<50} '
        f'{post_age_hours:>5.1f}h '
        f'{praw_post.score:>6} '
        f'{praw_post.num_comments:>5} '
        f'{praw_post.num_crossposts:>5} '
        f'{praw_post.upvote_ratio:>5.2f} '
        f'Ticker: {ticker_detail}'
    )

    # Add distribution if available
    if distribution:
        # Format: HH:MM=percentage
        dist_str = ', '.join([f'{hour.strftime("%H:%M")}={pct:.1%}' for hour, pct in distribution])
        log_msg += f' | Dist: {dist_str}'
        if ignored_comments > 0:
            log_msg += f' (Ign:{ignored_comments})'

    logger.info(log_msg)
