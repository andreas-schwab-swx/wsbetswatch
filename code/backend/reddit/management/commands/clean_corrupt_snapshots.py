"""
Django management command to clean corrupt snapshots with score=0 and negative deltas.

This command identifies and removes synthetic snapshots that were created with
invalid PRAW API data (score=0 when the actual score should be higher), which
results in negative score deltas and corrupts the heatmap data.
"""
from django.core.management.base import BaseCommand
from django.db.models import Q
from reddit.models import PostSnapshot, TickerMentionSnapshot


class Command(BaseCommand):
    """
    Clean corrupt snapshots from the database.

    Removes PostSnapshot and TickerMentionSnapshot records that have:
    - score = 0
    - score_delta < 0 (negative delta indicates corruption)
    - is_synthetic = True
    """

    help = 'Remove corrupt synthetic snapshots with score=0 and negative deltas'

    def add_arguments(self, parser):
        """
        Add command-line arguments.

        Args:
            parser: ArgumentParser instance
        """
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting'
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
        dry_run = options['dry_run']

        # Find corrupt PostSnapshots
        # Include both: negative deltas AND score=0 with previous score > 0
        corrupt_post_snaps_negative = PostSnapshot.objects.filter(
            Q(score=0) & Q(score_delta__lt=0) & Q(is_synthetic=True)
        )

        # Also find score=0 snapshots where previous snapshot had score > 0
        # (these have incorrectly stored delta=0)
        corrupt_post_snaps_zero = []
        all_zero_snaps = PostSnapshot.objects.filter(
            Q(score=0) & Q(is_synthetic=True)
        ).order_by('post_id', 'snapshot_datetime')

        for snap in all_zero_snaps:
            prev = PostSnapshot.objects.filter(
                post=snap.post,
                snapshot_datetime__lt=snap.snapshot_datetime
            ).order_by('-snapshot_datetime').first()

            if prev and prev.score > 0:
                corrupt_post_snaps_zero.append(snap.id)

        # Combine both sets
        corrupt_ids = set(corrupt_post_snaps_negative.values_list('id', flat=True)) | set(corrupt_post_snaps_zero)
        corrupt_post_snaps = PostSnapshot.objects.filter(id__in=corrupt_ids)

        post_count = corrupt_post_snaps.count()

        if post_count == 0:
            self.stdout.write(self.style.SUCCESS('No corrupt snapshots found!'))
            return

        # Show affected posts
        self.stdout.write(self.style.WARNING(f'\nFound {post_count} corrupt PostSnapshots:'))

        affected_posts = corrupt_post_snaps.values('post__reddit_id').distinct()
        for post_data in affected_posts:
            post_id = post_data['post__reddit_id']
            count = corrupt_post_snaps.filter(post__reddit_id=post_id).count()
            self.stdout.write(f'  - Post {post_id}: {count} corrupt snapshots')

        # Find associated TickerMentionSnapshots
        ticker_snaps_to_delete = TickerMentionSnapshot.objects.filter(
            post_id__in=corrupt_post_snaps.values_list('post_id', flat=True),
            snapshot_datetime__in=corrupt_post_snaps.values_list('snapshot_datetime', flat=True),
            is_synthetic=True
        )

        ticker_count = ticker_snaps_to_delete.count()

        self.stdout.write(
            self.style.WARNING(f'\nWill delete {ticker_count} associated TickerMentionSnapshots')
        )
        self.stdout.write(
            self.style.WARNING(f'\nTotal records to delete: {post_count + ticker_count}')
        )

        if dry_run:
            self.stdout.write(self.style.SUCCESS('\nDry run - no changes made'))
            return

        # Confirm deletion
        confirm = input('\nAre you sure you want to delete these records? (yes/no): ')

        if confirm.lower() != 'yes':
            self.stdout.write(self.style.WARNING('Deletion cancelled'))
            return

        # Delete TickerMentionSnapshots first (foreign key constraint)
        deleted_ticker = ticker_snaps_to_delete.delete()
        self.stdout.write(
            self.style.SUCCESS(f'Deleted {deleted_ticker[0]} TickerMentionSnapshots')
        )

        # Delete PostSnapshots
        deleted_post = corrupt_post_snaps.delete()
        self.stdout.write(
            self.style.SUCCESS(f'Deleted {deleted_post[0]} PostSnapshots')
        )

        self.stdout.write(
            self.style.SUCCESS(f'\nCleanup complete! Total deleted: {deleted_ticker[0] + deleted_post[0]}')
        )
