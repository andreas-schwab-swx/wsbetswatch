"""
Django management command to check a Reddit post via the Reddit API.

This command fetches a post's data directly from Reddit API and displays
hourly metrics, allowing comparison with stored snapshot data.
"""
import os
import praw
from datetime import datetime, timedelta, timezone as dt_timezone
from django.core.management.base import BaseCommand
from django.utils import timezone
from reddit.models import RedditPost, PostSnapshot
from reddit.utils.datetime_helpers import get_full_hour


class Command(BaseCommand):
    """
    Check a Reddit post via the API and display its data.

    Fetches current data from Reddit API for a given post ID and displays
    score, comments, and other metrics. Shows stored snapshots and compares
    them hourly with expected values based on current API data.
    """

    help = 'Check a Reddit post via the API and compare with database snapshots'

    def add_arguments(self, parser):
        """
        Add command-line arguments.

        Args:
            parser: ArgumentParser instance
        """
        parser.add_argument(
            'post_id',
            type=str,
            help='Reddit post ID (e.g., 1oz9tpl or t3_1oz9tpl)'
        )

    def handle(self, *args, **options):
        """
        Execute the command.

        Args:
            *args: Positional arguments
            **options: Keyword arguments from command-line

        Returns:
            None
        """
        post_id = options['post_id']

        # Remove t3_ prefix if present
        if post_id.startswith('t3_'):
            post_id = post_id[3:]

        self.stdout.write(f'\n{"=" * 80}')
        self.stdout.write(f'Post ID: {post_id}')
        self.stdout.write(f'{"=" * 80}')

        # Initialize Reddit API
        try:
            reddit = praw.Reddit(
                client_id=os.getenv('REDDIT_CLIENT_ID'),
                client_secret=os.getenv('REDDIT_CLIENT_SECRET'),
                user_agent=os.getenv('REDDIT_USER_AGENT'),
                username=os.getenv('REDDIT_USERNAME'),
                password=os.getenv('REDDIT_PASSWORD')
            )
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Failed to initialize Reddit API: {e}'))
            return

        # Fetch post from Reddit
        try:
            praw_post = reddit.submission(id=post_id)

            # Force fetch to ensure we have data
            _ = praw_post.title

            # Fetch all comments
            self.stdout.write('\nFetching comments from Reddit API...')
            praw_post.comments.replace_more(limit=None)
            all_comments = list(praw_post.comments.list())
            self.stdout.write(f'Fetched {len(all_comments)} comments')

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Failed to fetch post from Reddit: {e}'))
            return

        # Display post info
        self.stdout.write(f'\n{self.style.SUCCESS("REDDIT API DATA")}')
        self.stdout.write(f'Title: {praw_post.title}')
        self.stdout.write(f'Author: {praw_post.author.name if praw_post.author else "[deleted]"}')
        self.stdout.write(f'Created (UTC): {datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)}')
        self.stdout.write(f'\n{self.style.WARNING("Current Metrics (from API):")}')
        self.stdout.write(f'Score: {praw_post.score}')
        self.stdout.write(f'Comments: {praw_post.num_comments}')
        self.stdout.write(f'Upvote Ratio: {praw_post.upvote_ratio:.2%}')

        # Check if post exists in database
        db_post = RedditPost.objects.filter(reddit_id=post_id).first()

        if not db_post:
            self.stdout.write(
                f'\n{self.style.ERROR("Post not found in database - cannot compare snapshots")}\n'
            )
            return

        # Get all snapshots ordered by time
        snapshots = PostSnapshot.objects.filter(
            post=db_post
        ).order_by('snapshot_datetime')

        if not snapshots.exists():
            self.stdout.write(
                f'\n{self.style.ERROR("No snapshots found in database")}\n'
            )
            return

        # Group comments by hour
        comments_by_hour = {}
        post_created = datetime.fromtimestamp(praw_post.created_utc, tz=dt_timezone.utc)

        for comment in all_comments:
            try:
                comment_time = datetime.fromtimestamp(comment.created_utc, tz=dt_timezone.utc)
                # Round down to hour
                comment_hour = get_full_hour(comment_time)

                if comment_hour not in comments_by_hour:
                    comments_by_hour[comment_hour] = 0
                comments_by_hour[comment_hour] += 1
            except Exception:
                continue

        # Display comparison table
        self.stdout.write(f'\n{self.style.SUCCESS("HOURLY SNAPSHOTS (Database vs API Comments)")}')
        self.stdout.write(
            f'{"Hour (UTC)":<20} {"DB Score":>10} {"Δ Score":>10} {"DB Cmts":>10} '
            f'{"Δ Cmts":>10} {"API Cmts":>10} {"Diff":>8} {"Status"}'
        )
        self.stdout.write('-' * 110)

        # Iterate through snapshots and show deltas
        cumulative_api_comments = 0
        for snap in snapshots:
            # Get actual API comments for this hour
            api_comments_this_hour = comments_by_hour.get(snap.snapshot_datetime, 0)
            cumulative_api_comments += api_comments_this_hour

            # Calculate difference between DB and actual API comments
            comment_diff = snap.comments_count - cumulative_api_comments

            # Determine status based on snapshot data quality
            if snap.score == 0 and snap.score_delta == 0 and snap.is_synthetic:
                status = self.style.ERROR('CORRUPT')
            elif snap.score == 0 and snap.score_delta < 0:
                status = self.style.ERROR('CORRUPT')
            elif snap.score_delta < 0:
                status = self.style.ERROR('Neg Delta!')
            elif snap.score == 0:
                status = self.style.WARNING('Score=0')
            elif abs(comment_diff) > 10:
                status = self.style.WARNING(f'Cmt diff!')
            else:
                status = self.style.SUCCESS('OK')

            snap_type = 'S' if snap.is_synthetic else 'R'

            self.stdout.write(
                f'{str(snap.snapshot_datetime):<20} '
                f'{snap.score:>10} {snap.score_delta:>+10} {snap.comments_count:>10} '
                f'{snap.comments_delta:>+10} '
                f'{cumulative_api_comments:>10} {comment_diff:>+8} '
                f'{status} [{snap_type}]'
            )

        # Summary
        self.stdout.write(f'\n{self.style.SUCCESS("SUMMARY")}')
        latest_snap = snapshots.last()
        total_score_diff = praw_post.score - latest_snap.score
        total_comments_diff = praw_post.num_comments - latest_snap.comments_count

        self.stdout.write(f'Latest snapshot: {latest_snap.snapshot_datetime}')
        self.stdout.write(f'Current API score: {praw_post.score}')
        self.stdout.write(f'Latest DB score: {latest_snap.score}')
        self.stdout.write(f'Score difference: {total_score_diff:+d}')
        self.stdout.write(f'Comments difference: {total_comments_diff:+d}')

        # Check for corrupt snapshots
        corrupt_snaps = snapshots.filter(score=0, is_synthetic=True)
        if corrupt_snaps.exists():
            self.stdout.write(
                f'\n{self.style.ERROR(f"WARNING: Found {corrupt_snaps.count()} potentially corrupt snapshots!")}'
            )
            self.stdout.write('Run: python manage.py clean_corrupt_snapshots')

        self.stdout.write('')
