# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to load and compare comments with different replace_more limits.

Compares comments loaded with limit=0, limit=32, and limit=None to understand
how Reddit's comment loading works and which comments are missed.
"""
import time
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import praw
from django.core.management.base import BaseCommand
from django.conf import settings

from reddit.models import RedditPost, RedditComment
from reddit.utils.datetime_helpers import timestamp_to_utc_datetime


class Command(BaseCommand):
    help = 'Load and compare comments for a Reddit post with different limits'

    def show_comments_list(self, title, comment_ids, comment_data, tz, max_show=20):
        """
        Show list of comments with their timestamps and content preview.

        Args:
            title: Section title
            comment_ids: Set of comment IDs
            comment_data: Dict of comment_id -> dict with 'time' and 'body'
            tz: Timezone
            max_show: Maximum comments to show
        """
        self.stdout.write('')
        self.stdout.write('=' * 100)
        self.stdout.write(f'{title}: {len(comment_ids)} comments')
        self.stdout.write('=' * 100)

        if not comment_ids:
            self.stdout.write('  (none)')
            return

        # Sort by timestamp
        sorted_comments = sorted(
            [(cid, comment_data.get(cid, {})) for cid in comment_ids if cid in comment_data],
            key=lambda x: x[1].get('time') if x[1].get('time') else datetime.min.replace(tzinfo=tz)
        )

        def format_comment(cid, data, indent='  '):
            """Format a single comment line with ID, time, and body preview."""
            ts = data.get('time')
            body = data.get('body', '')
            ts_str = ts.strftime('%Y-%m-%d %H:%M') if ts else '?'
            # Clean up body: remove newlines, truncate to 60 chars
            body_clean = ' '.join(body.split())[:60]
            if len(body) > 60:
                body_clean += '...'
            return f'{indent}{cid:<12} {ts_str}  {body_clean}'

        # Show first and last comments
        if len(sorted_comments) <= max_show:
            for cid, data in sorted_comments:
                self.stdout.write(format_comment(cid, data))
        else:
            half = max_show // 2
            self.stdout.write(f'  First {half}:')
            for cid, data in sorted_comments[:half]:
                self.stdout.write(format_comment(cid, data, '    '))

            self.stdout.write(f'  ... ({len(sorted_comments) - max_show} more) ...')

            self.stdout.write(f'  Last {half}:')
            for cid, data in sorted_comments[-half:]:
                self.stdout.write(format_comment(cid, data, '    '))

        # Summary
        if sorted_comments:
            first_ts = sorted_comments[0][1].get('time')
            last_ts = sorted_comments[-1][1].get('time')
            if first_ts and last_ts:
                self.stdout.write('')
                self.stdout.write(f'  Time range: {first_ts.strftime("%H:%M")} - {last_ts.strftime("%H:%M")}')

    def add_arguments(self, parser):
        parser.add_argument(
            'reddit_id',
            type=str,
            help='Reddit post ID (e.g., 1p6ankh)'
        )
        parser.add_argument(
            '--save',
            action='store_true',
            help='Save comments to database after comparison'
        )

    def handle(self, *args, **options):
        reddit_id = options['reddit_id']
        save_to_db = options['save']
        tz = ZoneInfo('Europe/Vienna')

        self.stdout.write(f'Comparing comment loading for post {reddit_id}')
        self.stdout.write('')

        # Check if post exists in DB
        try:
            db_post = RedditPost.objects.get(reddit_id=reddit_id)
            db_comment_ids = set(
                RedditComment.objects.filter(post=db_post).values_list('reddit_id', flat=True)
            )
            self.stdout.write(f'Post: {db_post.title[:70]}...')
            self.stdout.write(f'Comments in DB: {len(db_comment_ids)}')
        except RedditPost.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'Post {reddit_id} not found in database'))
            return

        self.stdout.write('')

        # Initialize Reddit API
        reddit = praw.Reddit(
            client_id=settings.REDDIT_CLIENT_ID,
            client_secret=settings.REDDIT_CLIENT_SECRET,
            user_agent=settings.REDDIT_USER_AGENT,
        )

        # Get submission info
        submission = reddit.submission(id=reddit_id)
        reddit_num_comments = submission.num_comments
        post_created = datetime.fromtimestamp(submission.created_utc, tz=tz)
        self.stdout.write(f'Reddit reports: {reddit_num_comments} comments')
        self.stdout.write(f'Post created: {post_created.strftime("%Y-%m-%d %H:%M")}')
        self.stdout.write('')

        # Load comments with different limits
        limits = [0, 32, None]
        results = {}

        for limit in limits:
            limit_str = str(limit) if limit is not None else 'None'
            self.stdout.write(f'Loading with limit={limit_str}...')

            # Fresh submission for each test
            submission = reddit.submission(id=reddit_id)

            start_time = time.time()
            try:
                submission.comments.replace_more(limit=limit, threshold=0)
                comments = submission.comments.list()
                elapsed = time.time() - start_time

                # Store comment data (ID, timestamp, and body)
                comment_data = {}
                for c in comments:
                    if hasattr(c, 'id') and hasattr(c, 'created_utc'):
                        comment_data[c.id] = {
                            'time': datetime.fromtimestamp(c.created_utc, tz=tz),
                            'body': getattr(c, 'body', '') or ''
                        }

                results[limit_str] = {
                    'count': len(comment_data),
                    'data': comment_data,
                    'ids': set(comment_data.keys()),
                    'time': elapsed
                }

                self.stdout.write(f'  -> {len(comment_data)} comments in {elapsed:.1f}s')

            except Exception as e:
                self.stdout.write(self.style.ERROR(f'  -> Error: {e}'))
                results[limit_str] = {'count': 0, 'data': {}, 'ids': set(), 'time': 0}

            # Pause between requests
            if limit != limits[-1]:
                self.stdout.write('  Waiting 5 seconds...')
                time.sleep(5)

        # Comparison
        self.stdout.write('')
        self.stdout.write('=' * 75)
        self.stdout.write('BASIC COMPARISON')
        self.stdout.write('=' * 75)

        ids_0 = results['0']['ids']
        ids_32 = results['32']['ids']
        ids_none = results['None']['ids']

        self.stdout.write('')
        self.stdout.write(f'{"Metric":<40} {"limit=0":>10} {"limit=32":>10} {"limit=None":>10}')
        self.stdout.write('-' * 75)
        self.stdout.write(f'{"Total comments loaded":<40} {results["0"]["count"]:>10} {results["32"]["count"]:>10} {results["None"]["count"]:>10}')
        self.stdout.write(f'{"Time (seconds)":<40} {results["0"]["time"]:>10.1f} {results["32"]["time"]:>10.1f} {results["None"]["time"]:>10.1f}')
        self.stdout.write(f'{"Coverage vs Reddit":<40} {results["0"]["count"]/reddit_num_comments*100:>9.1f}% {results["32"]["count"]/reddit_num_comments*100:>9.1f}% {results["None"]["count"]/reddit_num_comments*100:>9.1f}%')

        self.stdout.write('')
        self.stdout.write('Set comparisons:')
        self.stdout.write(f'  limit=0 subset of limit=32:     {ids_0.issubset(ids_32)}')
        self.stdout.write(f'  limit=32 subset of limit=None:  {ids_32.issubset(ids_none)}')
        self.stdout.write(f'  Additional in limit=32:         {len(ids_32 - ids_0)}')
        self.stdout.write(f'  Additional in limit=None:       {len(ids_none - ids_32)}')

        # List comments per limit level
        self.show_comments_list('COMMENTS FROM limit=0', ids_0, results['0']['data'], tz, max_show=20)

        only_32 = ids_32 - ids_0
        self.show_comments_list('ADDITIONAL COMMENTS FROM limit=32 (not in limit=0)', only_32, results['32']['data'], tz, max_show=20)

        only_none = ids_none - ids_32
        if results['None']['count'] > 0:
            self.show_comments_list('ADDITIONAL COMMENTS FROM limit=None (not in limit=32)', only_none, results['None']['data'], tz, max_show=20)

        # Analyze missed comments (in limit=None but not in limit=32)
        missed_ids = ids_none - ids_32
        if missed_ids:
            self.stdout.write('')
            self.stdout.write('=' * 75)
            self.stdout.write(f'MISSED COMMENTS ANALYSIS (limit=32 vs limit=None): {len(missed_ids)} comments')
            self.stdout.write('=' * 75)

            # Get timestamps of missed comments
            missed_times = [results['None']['data'][cid]['time'] for cid in missed_ids]
            included_times = [results['None']['data'][cid]['time'] for cid in ids_32 if cid in results['None']['data']]

            # Hourly distribution of missed vs included
            missed_hours = Counter(t.strftime('%Y-%m-%d %H:00') for t in missed_times)
            included_hours = Counter(t.strftime('%Y-%m-%d %H:00') for t in included_times)

            all_hours = sorted(set(missed_hours.keys()) | set(included_hours.keys()))

            self.stdout.write('')
            self.stdout.write(f'{"Hour":<18} {"Included":>10} {"Missed":>10} {"Miss%":>8}')
            self.stdout.write('-' * 50)

            for hour in all_hours:
                inc = included_hours.get(hour, 0)
                mis = missed_hours.get(hour, 0)
                total = inc + mis
                pct = (mis / total * 100) if total > 0 else 0
                bar = '*' * int(pct / 5)
                self.stdout.write(f'{hour:<18} {inc:>10} {mis:>10} {pct:>7.1f}% {bar}')

            # Summary: early vs late comments
            if missed_times and included_times:
                all_times = missed_times + included_times
                mid_time = sorted(all_times)[len(all_times) // 2]

                early_missed = sum(1 for t in missed_times if t < mid_time)
                late_missed = sum(1 for t in missed_times if t >= mid_time)

                self.stdout.write('')
                self.stdout.write('Summary:')
                self.stdout.write(f'  Median comment time: {mid_time.strftime("%Y-%m-%d %H:%M")}')
                self.stdout.write(f'  Missed from first half:  {early_missed:>6} ({early_missed/len(missed_ids)*100:.1f}%)')
                self.stdout.write(f'  Missed from second half: {late_missed:>6} ({late_missed/len(missed_ids)*100:.1f}%)')

        # DB comparison
        self.stdout.write('')
        self.stdout.write('=' * 75)
        self.stdout.write('DATABASE COMPARISON')
        self.stdout.write('=' * 75)
        self.stdout.write(f'  Comments in DB:                 {len(db_comment_ids)}')
        self.stdout.write(f'  DB comments in limit=None:      {len(db_comment_ids & ids_none)}')
        self.stdout.write(f'  DB comments NOT in limit=None:  {len(db_comment_ids - ids_none)} (deleted?)')
        self.stdout.write(f'  New in limit=None (not in DB):  {len(ids_none - db_comment_ids)}')

        # Save if requested
        if save_to_db and results['None']['count'] > 0:
            self.stdout.write('')
            self.stdout.write('=' * 75)
            self.stdout.write('SAVING TO DATABASE')
            self.stdout.write('=' * 75)

            # Reload with limit=None to get full comment data
            submission = reddit.submission(id=reddit_id)
            submission.comments.replace_more(limit=None, threshold=0)
            comments = submission.comments.list()

            saved_count = 0
            updated_count = 0

            for i, comment in enumerate(comments):
                if not hasattr(comment, 'body'):
                    continue

                comment_time = timestamp_to_utc_datetime(comment.created_utc)
                parent_id = comment.parent_id.split('_')[1] if hasattr(comment, 'parent_id') else None

                _, created = RedditComment.objects.update_or_create(
                    reddit_id=comment.id,
                    defaults={
                        'post': db_post,
                        'scrape_run': db_post.scrape_run,
                        'parent_id': parent_id,
                        'body': comment.body,
                        'author': str(comment.author) if comment.author else '[deleted]',
                        'created_utc': comment_time,
                    }
                )

                if created:
                    saved_count += 1
                else:
                    updated_count += 1

                if (i + 1) % 500 == 0:
                    self.stdout.write(f'  Processed {i + 1}/{len(comments)}...')

            self.stdout.write('')
            self.stdout.write(f'  New comments saved:    {saved_count}')
            self.stdout.write(f'  Existing updated:      {updated_count}')

            final_count = RedditComment.objects.filter(post=db_post).count()
            self.stdout.write(f'  Total in DB now:       {final_count}')
