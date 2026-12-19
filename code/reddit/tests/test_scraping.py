# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Unit tests for reddit.utils.scraping module.

Tests time-based calculations, utility functions, and database operations
for scraping functions.
"""
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from unittest.mock import Mock, patch, MagicMock
from django.test import TestCase
from django.utils import timezone
from reddit.config import RedditScraperConfig
from reddit.utils.datetime_helpers import get_full_hour
from reddit.utils.scraping import (
    remove_emojis,
    create_scrape_run,
    complete_scrape_run,
    get_comments_data,
    refresh_ticker_aggregates,
    process_new_post,
    process_existing_post
)
from reddit.models import ScrapeRun




class RemoveEmojisTest(TestCase):
    """
    Test remove_emojis() function.

    Removes emoji and special unicode characters from text.
    """

    def test_remove_simple_emoji(self):
        """Test removing simple emoji."""
        text = "Hello 👋 World"
        result = remove_emojis(text)
        self.assertEqual(result, "Hello  World")

    def test_remove_multiple_emojis(self):
        """Test removing multiple emojis."""
        text = "🚀 To the moon! 📈💎🙌"
        result = remove_emojis(text)
        self.assertEqual(result, " To the moon! ")

    def test_keep_ascii_text(self):
        """Test keeping ASCII text unchanged."""
        text = "This is normal text 123 !@#$%"
        result = remove_emojis(text)
        self.assertEqual(result, text)

    def test_keep_latin1_supplement(self):
        """Test keeping latin-1 supplement characters."""
        text = "Text with © ® symbols"
        result = remove_emojis(text)
        # Latin-1 supplement characters (0xA0-0xFF) should be kept
        self.assertIn("©", result)
        self.assertIn("®", result)

    def test_empty_string(self):
        """Test with empty string."""
        text = ""
        result = remove_emojis(text)
        self.assertEqual(result, "")

    def test_only_emojis(self):
        """Test string with only emojis."""
        text = "🚀📈💎🙌"
        result = remove_emojis(text)
        self.assertEqual(result, "")


class CreateScrapeRunTest(TestCase):
    """
    Test create_scrape_run() function.

    Creates a new scrape run record in database.
    """

    def test_create_basic_scrape_run(self):
        """Test creating a basic scrape run."""
        scrape_run = create_scrape_run()

        self.assertIsNotNone(scrape_run)
        self.assertIsNotNone(scrape_run.config)
        self.assertIn('min_score', scrape_run.config)
        self.assertIn('min_comments', scrape_run.config)
        self.assertIn('time_window_hours', scrape_run.config)
        self.assertEqual(scrape_run.status, 'running')
        self.assertIsNotNone(scrape_run.run_id)

    def test_run_id_format(self):
        """Test run_id follows YYMMDD-HHMMSS format."""
        scrape_run = create_scrape_run()

        # Run ID should match format: YYMMDD-HHMMSS
        self.assertEqual(len(scrape_run.run_id), 13)
        self.assertEqual(scrape_run.run_id[6], '-')

    def test_started_utc_set(self):
        """Test started_utc is automatically set."""
        scrape_run = create_scrape_run()

        # Should have started_utc set (not None)
        self.assertIsNotNone(scrape_run.started_utc)


class CompleteScrapeRunTest(TestCase):
    """
    Test complete_scrape_run() function.

    Updates scrape run with completion data.
    """

    def test_complete_successful_run(self):
        """Test completing a successful scrape run."""
        scrape_run = create_scrape_run()

        complete_scrape_run(scrape_run, posts_scraped=15, comments_count=350, status='completed')

        scrape_run.refresh_from_db()
        self.assertEqual(scrape_run.posts_scraped, 15)
        self.assertEqual(scrape_run.comments_count, 350)
        self.assertEqual(scrape_run.status, 'completed')
        self.assertIsNotNone(scrape_run.completed_utc)

    def test_complete_failed_run(self):
        """Test completing a failed scrape run."""
        scrape_run = create_scrape_run()

        complete_scrape_run(scrape_run, posts_scraped=5, comments_count=50, status='failed')

        scrape_run.refresh_from_db()
        self.assertEqual(scrape_run.status, 'failed')
        self.assertIsNotNone(scrape_run.completed_utc)

    def test_completed_utc_set(self):
        """Test completed_utc is set on completion."""
        scrape_run = create_scrape_run()

        before = timezone.now()
        complete_scrape_run(scrape_run, posts_scraped=10, comments_count=100, status='completed')
        after = timezone.now()

        scrape_run.refresh_from_db()
        self.assertGreaterEqual(scrape_run.completed_utc, before)
        self.assertLessEqual(scrape_run.completed_utc, after)


class GetCommentsDataTest(TestCase):
    """
    Test get_comments_data() function.

    Extracts comments from a Reddit post using mocked PRAW objects.
    """

    def test_extract_basic_comments(self):
        """Test extracting basic comment data."""
        # Create mock post
        mock_post = Mock()

        # Create mock comments
        mock_comment1 = Mock()
        mock_comment1.id = 'comment1'
        mock_comment1.body = 'This is comment 1'
        mock_comment1.author = Mock()
        mock_comment1.author.__str__ = Mock(return_value='user1')
        mock_comment1.created_utc = 1697385600  # 15 Oct 2025 12:00
        mock_comment1.parent_id = 't3_post123'

        mock_comment2 = Mock()
        mock_comment2.id = 'comment2'
        mock_comment2.body = 'This is comment 2'
        mock_comment2.author = Mock()
        mock_comment2.author.__str__ = Mock(return_value='user2')
        mock_comment2.created_utc = 1697389200  # 15 Oct 2025 13:00
        mock_comment2.parent_id = 't1_comment1'

        # Mock comments list
        mock_post.comments.replace_more = Mock()
        mock_post.comments.list = Mock(return_value=[mock_comment1, mock_comment2])

        # Execute function
        comments_text, comments_by_id = get_comments_data(mock_post)

        # Verify results
        self.assertEqual(comments_text, 'This is comment 1 This is comment 2')
        self.assertEqual(len(comments_by_id), 2)
        self.assertEqual(comments_by_id['comment1']['reddit_id'], 'comment1')
        self.assertEqual(comments_by_id['comment1']['body'], 'This is comment 1')
        self.assertEqual(comments_by_id['comment1']['author'], 'user1')
        self.assertEqual(comments_by_id['comment2']['reddit_id'], 'comment2')

    def test_handle_deleted_author(self):
        """Test handling comments with deleted author."""
        mock_post = Mock()

        mock_comment = Mock()
        mock_comment.id = 'comment1'
        mock_comment.body = 'Comment body'
        mock_comment.author = None  # Deleted author
        mock_comment.created_utc = 1697385600
        mock_comment.parent_id = 't3_post123'

        mock_post.comments.replace_more = Mock()
        mock_post.comments.list = Mock(return_value=[mock_comment])

        _, comments_by_id = get_comments_data(mock_post)

        self.assertEqual(comments_by_id['comment1']['author'], '[deleted]')

    def test_handle_no_comments(self):
        """Test handling post with no comments."""
        mock_post = Mock()
        mock_post.comments.replace_more = Mock()
        mock_post.comments.list = Mock(return_value=[])

        comments_text, comments_by_id = get_comments_data(mock_post)

        self.assertEqual(comments_text, '')
        self.assertEqual(len(comments_by_id), 0)

    def test_handle_exception(self):
        """Test handling exception during comment extraction."""
        mock_post = Mock()
        mock_post.comments.replace_more = Mock(side_effect=Exception("API Error"))

        comments_text, comments_by_id = get_comments_data(mock_post)

        # Should return empty data on exception
        self.assertEqual(comments_text, '')
        self.assertEqual(len(comments_by_id), 0)


class RefreshTickerAggregatesTest(TestCase):
    """
    Test refresh_ticker_aggregates() function.

    Refreshes materialized view for hourly ticker aggregates.
    """

    @patch('reddit.utils.scraping.HourlyTickerAggregate')
    def test_successful_refresh(self, mock_aggregate):
        """Test successful materialized view refresh."""
        mock_aggregate.refresh = Mock()

        refresh_ticker_aggregates()

        mock_aggregate.refresh.assert_called_once()

    @patch('reddit.utils.scraping.HourlyTickerAggregate')
    @patch('reddit.utils.scraping.logger')
    def test_handle_refresh_exception(self, mock_logger, mock_aggregate):
        """Test handling exception during refresh."""
        mock_aggregate.refresh = Mock(side_effect=Exception("Database error"))

        refresh_ticker_aggregates()

        mock_logger.error.assert_called_once()
        self.assertIn('Failed to refresh', mock_logger.error.call_args[0][0])


class ProcessNewPostTest(TestCase):
    """
    Test process_new_post() function.

    Tests filtering logic and post processing for new posts.

    ProcessNewPost - All Possible Cases:
    =====================================

    Filter Cases (Post is NOT saved):
    ---------------------------------
    1. Post already exists in DB
       - RedditPost.objects.filter(reddit_id=...).first() returns existing post
       - Return: False
       - Test: test_skip_existing_post

    2. Score too low per hour
       - praw_post.score < post_age_hours * MIN_SCORE (5/h)
       - Return: False
       - Test: test_filter_low_score_per_hour

    3. Comments too low per hour
       - praw_post.num_comments < post_age_hours * MIN_COMMENTS (3/h)
       - Return: False
       - Test: test_filter_low_comments_per_hour

    4. Ticker mentions too low
       - ticker_count < TICKER_THRESHOLD (2 total)
       - Return: False
       - Test: test_filter_low_ticker_count

    Success Cases (Post is saved):
    ------------------------------
    5. New post < 1h old, NO completed hour
       - Post created: 14:00, Scraping: 14:30
       - create_post_snapshots() → 0 snapshots (no completed hour)
       - Return: True
       - Test: test_process_new_post_success, test_create_real_snapshot_for_recent_post

    6. New post ≥ 1h old, ONE completed hour
       - Post created: 10:30, Scraping: 11:32
       - create_post_snapshots() → 1 snapshot for 11:00
       - Return: True
       - Test: test_create_one_snapshot_for_one_hour_old_post

    7. New post > 1h old, MULTIPLE completed hours
       - Post created: 10:30, Scraping: 13:15
       - create_post_snapshots() → 3 snapshots for 11:00, 12:00, 13:00
       - Return: True
       - Test: test_create_virtual_snapshots_for_old_post
    """

    def setUp(self):
        """Set up common test data."""
        self.scrape_run = create_scrape_run()
        self.now = timezone.make_aware(datetime(2025, 10, 18, 14, 30))

    def create_mock_post(self, **kwargs):
        """Create a mock PRAW post with default values."""
        defaults = {
            'id': 'post123',
            'title': 'Test Post TSLA to the moon',
            'selftext': 'Buying TSLA calls',
            'score': 100,
            'num_comments': 50,
            'num_crossposts': 5,
            'upvote_ratio': 0.95,
            'stickied': False,
            'locked': False,
            'distinguished': None,
            'created_utc': (self.now - timedelta(hours=2)).timestamp(),  # 2 hours old
        }
        defaults.update(kwargs)

        mock_post = Mock()
        for key, value in defaults.items():
            setattr(mock_post, key, value)

        return mock_post

    @patch('reddit.utils.scraping.save_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.save_post_snapshots')
    @patch('reddit.utils.scraping.create_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_process_new_post_success(self, mock_get_comments, mock_get_tickers,
                                      mock_save_post, mock_save_comments,
                                      mock_create_post_snapshots, mock_create_ticker_snapshots,
                                      mock_save_post_snapshots, mock_save_ticker_snapshots):
        """Test successfully processing a new post (1.5 hours old with valid snapshots)."""
        # Setup mocks - post created 1.5 hours ago (before current hour)
        mock_post = self.create_mock_post(
            score=20,
            num_comments=10,
            created_utc=(self.now - timedelta(hours=1, minutes=30)).timestamp()
        )
        # Comments must not be empty or post is skipped at reason 3
        comments_by_id = {
            'c1': {'reddit_id': 'c1', 'body': 'TSLA calls', 'author': 'user', 'parent_id': None,
                   'created_utc': self.now - timedelta(hours=1)},
        }
        mock_get_comments.return_value = ('TSLA calls', comments_by_id)
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_reddit_post = Mock()
        mock_save_post.return_value = mock_reddit_post
        # Returns (snapshot_list, distribution, ignored_comments)
        h1 = get_full_hour(self.now)
        snapshot_list = [(h1, 20, 10, 0.95)]
        distribution = [(h1, 1.0)]
        mock_create_post_snapshots.return_value = (snapshot_list, distribution, 0)
        mock_create_ticker_snapshots.return_value = [(h1, {'TSLA': 2}, {'TSLA': 8})]

        # Execute
        result = process_new_post(mock_post, self.now, self.scrape_run)

        # Verify
        self.assertTrue(result[0])  # Snapshot created means True
        mock_save_post.assert_called_once()
        mock_save_comments.assert_called_once()
        mock_create_post_snapshots.assert_called_once()
        mock_create_ticker_snapshots.assert_called_once()
        mock_save_post_snapshots.assert_called_once()
        mock_save_ticker_snapshots.assert_called_once()

    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_filter_low_score_per_hour(self, mock_get_comments, mock_get_tickers, mock_create_snapshots):
        """Test filtering posts with low score per hour."""
        # Post with score 8 but 2 hours old (avg_score_per_hour = 8/2 = 4 < MIN_SCORE 5)
        mock_post = self.create_mock_post(
            score=8,
            created_utc=(self.now - timedelta(hours=2)).timestamp()
        )
        mock_get_comments.return_value = ('TSLA calls', {})
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        # Return snapshot with 2 active hours
        h1 = self.now - timedelta(hours=1)
        snapshot_list = [(h1, 8, 10, 0.95)]
        distribution = [(h1, 0.5), (self.now, 0.5)]  # 2 active hours
        mock_create_snapshots.return_value = (snapshot_list, distribution, 0)

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_filter_low_comments_per_hour(self, mock_get_comments, mock_get_tickers, mock_create_snapshots):
        """Test filtering posts with low comments per hour (empty distribution)."""
        # Post with 4 comments but 2 hours old (needs MIN_COMMENTS per hour)
        mock_post = self.create_mock_post(
            score=100,  # Good score
            num_comments=4,
            created_utc=(self.now - timedelta(hours=2)).timestamp()
        )
        mock_get_comments.return_value = ('TSLA calls', {})
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        # Return empty snapshot list (no hours met MIN_COMMENTS threshold)
        mock_create_snapshots.return_value = ([], [], 0)

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_filter_low_ticker_count(self, mock_get_comments, mock_get_tickers):
        """Test filtering posts with low ticker mentions."""
        mock_post = self.create_mock_post()
        mock_get_comments.return_value = ('some text', {})
        mock_get_tickers.return_value = (1, {'TSLA': 1}, {'TSLA': 1}, {})  # Only 1 ticker

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_skip_existing_post(self, mock_get_comments, mock_get_tickers):
        """Test skipping posts that already exist in database."""
        # Create existing post in database
        from reddit.models import RedditPost
        RedditPost.objects.create(
            reddit_id='post123',
            title='Existing Post',
            scrape_run=self.scrape_run,
            created_utc=self.now - timedelta(days=1)
        )

        mock_post = self.create_mock_post(id='post123')
        mock_get_comments.return_value = ('TSLA calls', {})
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.save_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.save_post_snapshots')
    @patch('reddit.utils.scraping.create_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_virtual_snapshots_for_old_post(self, mock_get_comments, mock_get_tickers,
                                                    mock_save_post, mock_save_comments,
                                                    mock_create_post_snapshots, mock_create_ticker_snapshots,
                                                    mock_save_post_snapshots, mock_save_ticker_snapshots):
        """Test creating virtual snapshots for posts older than 1 hour."""
        # Post created 5 hours ago with comments as Dict
        comments_by_id = {
            'c1': {'reddit_id': 'c1', 'body': 'comment', 'author': 'user', 'parent_id': None,
                   'created_utc': self.now - timedelta(hours=4)},
            'c2': {'reddit_id': 'c2', 'body': 'comment', 'author': 'user', 'parent_id': None,
                   'created_utc': self.now - timedelta(hours=3)},
            'c3': {'reddit_id': 'c3', 'body': 'comment', 'author': 'user', 'parent_id': None,
                   'created_utc': self.now - timedelta(hours=2)},
        }
        mock_post = self.create_mock_post(
            score=50,
            num_comments=15,
            created_utc=(self.now - timedelta(hours=5)).timestamp()
        )

        mock_get_comments.return_value = ('TSLA calls', comments_by_id)
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_reddit_post = Mock()
        mock_save_post.return_value = mock_reddit_post
        # Returns (snapshot_list, distribution, ignored_comments)
        h1 = self.now - timedelta(hours=4)
        h2 = self.now - timedelta(hours=3)
        h3 = self.now - timedelta(hours=2)
        snapshot_list = [(h1, 17, 5, 0.95), (h2, 34, 10, 0.95), (h3, 50, 15, 0.95)]
        distribution = [(h1, 0.33), (h2, 0.33), (h3, 0.34)]
        mock_create_post_snapshots.return_value = (snapshot_list, distribution, 0)
        mock_create_ticker_snapshots.return_value = [(h, {'TSLA': 2}, {'TSLA': 8}) for h in [h1, h2, h3]]

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertTrue(result[0])
        mock_create_post_snapshots.assert_called_once()
        mock_create_ticker_snapshots.assert_called_once()
        mock_save_post_snapshots.assert_called_once()
        mock_save_ticker_snapshots.assert_called_once()

    def test_skip_recent_post_in_current_hour(self):
        """Test that posts created in current hour are skipped (reason 2)."""
        # Post created 30 minutes ago - still in current hour
        mock_post = self.create_mock_post(
            score=10,
            num_comments=5,
            created_utc=(self.now - timedelta(minutes=30)).timestamp()
        )

        result = process_new_post(mock_post, self.now, self.scrape_run)

        # Post is in current hour, should be skipped immediately (no processing)
        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.save_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.save_post_snapshots')
    @patch('reddit.utils.scraping.create_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_one_snapshot_for_one_hour_old_post(self, mock_get_comments, mock_get_tickers,
                                                        mock_save_post, mock_save_comments,
                                                        mock_create_post_snapshots, mock_create_ticker_snapshots,
                                                        mock_save_post_snapshots, mock_save_ticker_snapshots):
        """Test creating ONE snapshot for post exactly 1 hour old (ONE completed hour)."""
        # Post created at 10:30, scraping at 11:32 (self.now adjusted for this test)
        # Completed hour: 11:00 (10:30-11:00 is the first complete hour)
        test_now = timezone.make_aware(datetime(2025, 10, 18, 11, 32))
        mock_post = self.create_mock_post(
            score=10,
            num_comments=5,
            created_utc=timezone.make_aware(datetime(2025, 10, 18, 10, 30)).timestamp()
        )

        # Comments must not be empty or post is skipped at reason 3
        comments_by_id = {
            'c1': {'reddit_id': 'c1', 'body': 'TSLA calls', 'author': 'user', 'parent_id': None,
                   'created_utc': timezone.make_aware(datetime(2025, 10, 18, 10, 45))},
        }
        mock_get_comments.return_value = ('TSLA calls', comments_by_id)
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_reddit_post = Mock()
        mock_save_post.return_value = mock_reddit_post
        # Returns (snapshot_list, distribution, ignored_comments)
        snapshot_time = timezone.make_aware(datetime(2025, 10, 18, 11, 0))
        mock_create_post_snapshots.return_value = ([(snapshot_time, 10, 5, 0.95)], [(snapshot_time, 1.0)], 0)
        mock_create_ticker_snapshots.return_value = [(snapshot_time, {'TSLA': 2}, {'TSLA': 8})]

        result = process_new_post(mock_post, test_now, self.scrape_run)

        self.assertTrue(result[0])
        mock_create_post_snapshots.assert_called_once()
        mock_create_ticker_snapshots.assert_called_once()
        mock_save_post_snapshots.assert_called_once()
        mock_save_ticker_snapshots.assert_called_once()


class ProcessExistingPostTest(TestCase):
    """
    Test process_existing_post() function.

    Tests snapshot creation logic for existing posts.

    ProcessExistingPost - All Possible Cases:
    ==========================================

    Filter Cases (Snapshot is NOT created):
    ---------------------------------------
    1. Post has no last snapshot (data error)
       - last_snapshot = None
       - Return: False
       - Test: test_error_no_last_snapshot

    2. Snapshot for current hour already exists
       - PostSnapshot.objects.filter(..., snapshot_datetime=current_hour).first() exists
       - Return: False
       - Test: test_skip_if_snapshot_already_exists

    3. Delta score too low (since last snapshot)
       - delta_score < snapshot_delta_hours * MIN_SCORE
       - AND smoothing window check also fails
       - Return: False
       - Test: test_skip_low_delta_score

    4. Delta comments too low (since last snapshot)
       - delta_comments < snapshot_delta_hours * MIN_COMMENTS
       - AND smoothing window check also fails
       - Return: False
       - Test: test_skip_low_delta_comments

    5. No snapshots created (no completed hours with activity)
       - create_post_snapshots() → snapshots_count = 0
       - Return: False
       - Test: Implicitly tested by other tests

    Success Cases (Snapshot is created):
    ------------------------------------
    6. Last snapshot 1h ago, ONE completed hour
       - Last snapshot: 13:00, Scraping: 14:15, current_hour: 14:00
       - Completed hour: 14:00 (13:00-14:00 is completed!)
       - create_post_snapshots() → 1 snapshot for 14:00
       - Return: True
       - Test: test_create_snapshot_for_active_post

    7. Last snapshot 1h ago, NO new completed hour
       - Last snapshot: 14:00, Scraping: 14:xx, current_hour: 14:00
       - No new completed hour (14:00-14:59 still running)
       - create_post_snapshots() → 0 snapshots
       - Return: False (due to snapshots_count = 0)
       - Test: test_skip_no_new_completed_hour

    8. Last snapshot >1h ago, MULTIPLE completed hours
       - Last snapshot: 10:00, Scraping: 15:05, current_hour: 15:00
       - Completed hours: 11:00, 12:00, 13:00, 14:00, 15:00
       - create_post_snapshots() → 5 snapshots
       - Return: True
       - Test: test_create_virtual_snapshots_for_multi_hour_gap

    9. Smoothing window success (despite low delta)
       - Delta since last snapshot too low
       - BUT delta over SMOOTHING_WINDOW_HOURS (12h) is sufficient
       - Return: True (with snapshots)
       - Test: test_smoothing_window_success
    """

    def setUp(self):
        """Set up common test data."""
        self.scrape_run = create_scrape_run()
        self.now = timezone.make_aware(datetime(2025, 10, 18, 14, 0, 0))  # 14:00 (rounded to hour)

        # Create existing post
        from reddit.models import RedditPost, PostSnapshot
        self.reddit_post = RedditPost.objects.create(
            reddit_id='post123',
            title='Test Post',
            scrape_run=self.scrape_run,
            created_utc=timezone.make_aware(datetime(2025, 10, 18, 12, 0))  # 2 hours ago
        )

        # Create last snapshot (1 hour ago - 13:00)
        self.last_snapshot = PostSnapshot.objects.create(
            post=self.reddit_post,
            scrape_run=self.scrape_run,
            snapshot_datetime=timezone.make_aware(datetime(2025, 10, 18, 13, 0)),
            score=50,
            comments_count=20
        )

    def create_mock_post(self, **kwargs):
        """Create a mock PRAW post with default values."""
        defaults = {
            'id': 'post123',
            'title': 'Test Post TSLA',
            'selftext': 'TSLA calls',
            'score': 100,
            'num_comments': 50,
            'num_crossposts': 5,
            'upvote_ratio': 0.95,
            'created_utc': datetime(2025, 10, 18, 12, 0).timestamp(),  # Post created at 12:00
        }
        defaults.update(kwargs)

        mock_post = Mock()
        for key, value in defaults.items():
            setattr(mock_post, key, value)

        return mock_post

    @patch('reddit.utils.scraping.create_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_snapshot_for_active_post(self, mock_get_comments, mock_get_tickers,
                                             mock_save_post, mock_save_comments,
                                             mock_create_post_snapshots, mock_create_ticker_snapshots):
        """Test creating snapshot for active existing post."""
        mock_post = self.create_mock_post(score=100, num_comments=50)
        mock_get_comments.return_value = ('TSLA calls', {})  # Now returns Dict
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_save_post.return_value = self.reddit_post
        # Returns (snapshot_list, distribution, ignored_comments)
        mock_create_post_snapshots.return_value = ([(self.now, 100, 50, 0.95)], [(self.now, 1.0)], 0)
        mock_create_ticker_snapshots.return_value = [(self.now, {'TSLA': 2}, {'TSLA': 8})]

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertTrue(result[0])
        mock_create_post_snapshots.assert_called_once()
        mock_create_ticker_snapshots.assert_called_once()

    def test_error_no_last_snapshot(self):
        """Test error case when post has no last snapshot (data error)."""
        from reddit.models import RedditPost

        # Create post WITHOUT any snapshot (data error scenario)
        post_without_snapshot = RedditPost.objects.create(
            reddit_id='post_no_snapshot',
            title='Post Without Snapshot',
            scrape_run=self.scrape_run,
            created_utc=timezone.make_aware(datetime(2025, 10, 18, 12, 0))
        )

        mock_post = self.create_mock_post(score=100, num_comments=50)

        result = process_existing_post(post_without_snapshot, mock_post, self.now, self.scrape_run)

        # Should return False and log error
        self.assertFalse(result[0])

    def test_skip_if_snapshot_already_exists(self):
        """Test skipping if snapshot for current hour already exists."""
        from reddit.models import PostSnapshot

        # Create snapshot for current hour (18 Oct 14:00)
        PostSnapshot.objects.create(
            post=self.reddit_post,
            scrape_run=self.scrape_run,
            snapshot_datetime=self.now,
            score=100,
            comments_count=50
        )

        mock_post = self.create_mock_post()

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_skip_low_delta_score(self, mock_get_comments, mock_get_tickers, mock_create_snapshots):
        """Test skipping posts with low delta score per hour."""
        # Delta score = 54 - 50 = 4
        # Delta hours = 1 hour
        # avg_score_delta_per_hour = 4 / 1 = 4 < MIN_SCORE (5) -> FAIL

        mock_post = self.create_mock_post(score=54, num_comments=50)
        mock_get_comments.return_value = ('TSLA calls', {})
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        # Return snapshots with distribution that shows 1 active hour
        mock_create_snapshots.return_value = ([(self.now, 54, 50, 0.95)], [(self.now, 1.0)], 0)

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_skip_low_delta_comments(self, mock_get_comments, mock_get_tickers, mock_create_snapshots):
        """Test skipping posts with low delta comments per hour (via empty distribution)."""
        # If there aren't enough comments per hour, create_post_snapshots returns empty list

        mock_post = self.create_mock_post(score=100, num_comments=22)
        mock_get_comments.return_value = ('TSLA calls', {})
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        # Return empty snapshot list (no hours met MIN_COMMENTS threshold)
        mock_create_snapshots.return_value = ([], [], 0)

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.create_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_virtual_snapshots_for_multi_hour_gap(self, mock_get_comments, mock_get_tickers,
                                                         mock_save_post, mock_save_comments,
                                                         mock_create_post_snapshots, mock_create_ticker_snapshots):
        """Test creating snapshots when gap is more than 1 hour."""
        from reddit.models import PostSnapshot

        # Update last snapshot to be 5 hours ago (09:00)
        self.last_snapshot.snapshot_datetime = timezone.make_aware(datetime(2025, 10, 18, 9, 0))
        self.last_snapshot.save()

        # Mock comments data as Dict with timestamps distributed over the gap
        comments_by_id = {
            'c1': {'reddit_id': 'c1', 'body': 'comment', 'author': 'user', 'parent_id': None,
                   'created_utc': timezone.make_aware(datetime(2025, 10, 18, 10, 0))},
            'c2': {'reddit_id': 'c2', 'body': 'comment', 'author': 'user', 'parent_id': None,
                   'created_utc': timezone.make_aware(datetime(2025, 10, 18, 11, 30))},
            'c3': {'reddit_id': 'c3', 'body': 'comment', 'author': 'user', 'parent_id': None,
                   'created_utc': timezone.make_aware(datetime(2025, 10, 18, 13, 0))},
        }

        mock_post = self.create_mock_post(score=100, num_comments=50)
        mock_get_comments.return_value = ('TSLA calls', comments_by_id)
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_save_post.return_value = self.reddit_post
        # Returns (snapshot_list, distribution, ignored_comments)
        h10 = timezone.make_aware(datetime(2025, 10, 18, 10, 0))
        h11 = timezone.make_aware(datetime(2025, 10, 18, 11, 0))
        h12 = timezone.make_aware(datetime(2025, 10, 18, 12, 0))
        h13 = timezone.make_aware(datetime(2025, 10, 18, 13, 0))
        h14 = timezone.make_aware(datetime(2025, 10, 18, 14, 0))
        snapshot_list = [(h10, 20, 10, 0.95), (h11, 40, 20, 0.95), (h12, 60, 30, 0.95), (h13, 80, 40, 0.95), (h14, 100, 50, 0.95)]
        distribution = [(h10, 0.2), (h11, 0.2), (h12, 0.2), (h13, 0.2), (h14, 0.2)]
        mock_create_post_snapshots.return_value = (snapshot_list, distribution, 0)
        mock_create_ticker_snapshots.return_value = [(h, {'TSLA': 2}, {'TSLA': 8}) for h in [h10, h11, h12, h13, h14]]

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertTrue(result[0])
        mock_create_post_snapshots.assert_called_once()
        mock_create_ticker_snapshots.assert_called_once()

    @patch('reddit.utils.scraping.get_comments_data')
    def test_skip_multi_hour_gap_without_comments(self, mock_get_comments):
        """Test skipping posts with multi-hour gap but no new comments."""
        from reddit.models import PostSnapshot

        # Update last snapshot to be 5 hours ago (09:00)
        self.last_snapshot.snapshot_datetime = timezone.make_aware(datetime(2025, 10, 18, 9, 0))
        self.last_snapshot.comments_count = 20
        self.last_snapshot.save()

        # Post still has 20 comments (no new comments in 5 hours)
        mock_post = self.create_mock_post(score=100, num_comments=20)
        mock_get_comments.return_value = ('TSLA calls', {})

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        # Should return False - post not popular anymore
        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.create_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_skip_no_new_completed_hour(self, mock_get_comments, mock_get_tickers,
                                        mock_save_post, mock_save_comments,
                                        mock_create_post_snapshots, mock_create_ticker_snapshots):
        """Test skipping when last snapshot = current_hour (no new completed hour)."""
        from reddit.models import PostSnapshot

        # Update last snapshot to current hour (14:00)
        # This means we're scraping during 14:xx, but 14:00-15:00 is NOT complete yet
        self.last_snapshot.snapshot_datetime = self.now  # 14:00
        self.last_snapshot.save()

        mock_post = self.create_mock_post(score=100, num_comments=50)
        mock_get_comments.return_value = ('TSLA calls', {})
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_save_post.return_value = self.reddit_post
        mock_create_post_snapshots.return_value = (0, [], 0)  # No completed hour
        mock_create_ticker_snapshots.return_value = 0

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        # Should return False - no new completed hour
        self.assertFalse(result[0])

    @patch('reddit.utils.scraping.create_ticker_mention_snapshots')
    @patch('reddit.utils.scraping.create_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_smoothing_window_success(self, mock_get_comments, mock_get_tickers,
                                       mock_save_post, mock_save_comments,
                                       mock_create_post_snapshots, mock_create_ticker_snapshots):
        """Test smoothing window allows snapshot when delta is low but smoothing window shows activity."""
        from reddit.models import PostSnapshot

        # Delete the default last_snapshot from setUp (13:00)
        self.last_snapshot.delete()

        # Create snapshots to simulate smoothing window scenario
        # Post created at 00:00, snapshots at 01:00, 02:00, ..., 13:00
        post_created = timezone.make_aware(datetime(2025, 10, 18, 0, 0))
        self.reddit_post.created_utc = post_created
        self.reddit_post.save()

        # Create snapshots every hour from 01:00 to 13:00
        for hour in range(1, 14):
            snapshot_time = timezone.make_aware(datetime(2025, 10, 18, hour, 0))
            PostSnapshot.objects.create(
                post=self.reddit_post,
                scrape_run=self.scrape_run,
                snapshot_datetime=snapshot_time,
                score=50 + hour,  # Slowly increasing score
                comments_count=20 + hour
            )

        # Last snapshot at 13:00 with score=63, comments=33
        # Current scraping at 14:00 with score=68, comments=37
        # Delta since last snapshot: score=5 (< 5/h threshold), comments=4 (> 3/h threshold)
        # But smoothing window (12h) from 02:00 to 14:00 shows good activity

        mock_post = self.create_mock_post(score=68, num_comments=37)
        mock_get_comments.return_value = ('TSLA calls', {})
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_save_post.return_value = self.reddit_post
        # Returns (snapshot_list, distribution, ignored_comments)
        h14 = timezone.make_aware(datetime(2025, 10, 18, 14, 0))
        mock_create_post_snapshots.return_value = ([(h14, 68, 37, 0.95)], [(h14, 1.0)], 0)
        mock_create_ticker_snapshots.return_value = [(h14, {'TSLA': 2}, {'TSLA': 8})]

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        # Should return True - smoothing window allows snapshot
        self.assertTrue(result[0])
        mock_create_post_snapshots.assert_called_once()
        mock_create_ticker_snapshots.assert_called_once()
