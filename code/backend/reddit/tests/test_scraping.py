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
from reddit.utils.scraping import (
    get_cutoff_datetime,
    get_scrape_day_start,
    get_post_age,
    remove_emojis,
    create_scrape_run,
    complete_scrape_run,
    get_comments_data,
    refresh_ticker_aggregates,
    process_new_post,
    process_existing_post
)
from reddit.models import ScrapeRun


class GetCutoffDatetimeTest(TestCase):
    """
    Test get_cutoff_datetime() function.

    This function calculates post_created + X days aligned to 9:00 AM.
    Used for: Comment cutoff, post tracking end.
    """

    def test_basic_forward_calculation(self):
        """Test basic forward calculation with 7 days."""
        # Post created: 15 Oct 2025 12:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 12, 0))

        # Shift: 15 Oct 12:00 + 15h = 16 Oct 03:00 → date = 16 Oct
        # Expected: 16 Oct + 7 days = 23 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 23, 9, 0))

        result = get_cutoff_datetime(post_created, RedditScraperConfig.TRACKING_WINDOW_DAYS)

        self.assertEqual(result, expected)

    def test_post_created_before_9am(self):
        """Test post created before 9:00 AM."""
        # Post created: 15 Oct 2025 08:00 (before 9:00)
        post_created = timezone.make_aware(datetime(2025, 10, 15, 8, 0))

        # Shift to next day: 15 Oct 08:00 + 15h = 15 Oct 23:00 → date = 15 Oct
        # Expected: 15 Oct + 7 days = 22 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 22, 9, 0))

        result = get_cutoff_datetime(post_created, 7)

        self.assertEqual(result, expected)

    def test_post_created_at_9am(self):
        """Test post created exactly at 9:00 AM."""
        # Post created: 15 Oct 2025 09:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 9, 0))

        # Shift: 15 Oct 09:00 + 15h = 16 Oct 00:00 → date = 16 Oct
        # Expected: 16 Oct + 7 days = 23 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 23, 9, 0))

        result = get_cutoff_datetime(post_created, 7)

        self.assertEqual(result, expected)

    def test_post_created_after_9am(self):
        """Test post created after 9:00 AM."""
        # Post created: 15 Oct 2025 14:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 14, 0))

        # Shift: 15 Oct 14:00 + 15h = 16 Oct 05:00 → date = 16 Oct
        # Expected: 16 Oct + 7 days = 23 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 23, 9, 0))

        result = get_cutoff_datetime(post_created, 7)

        self.assertEqual(result, expected)

    def test_one_day_window(self):
        """Test with 1 day window."""
        # Post created: 15 Oct 2025 12:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 12, 0))

        # Shift: 15 Oct 12:00 + 15h = 16 Oct 03:00 → date = 16 Oct
        # Expected: 16 Oct + 1 day = 17 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 17, 9, 0))

        result = get_cutoff_datetime(post_created, 1)

        self.assertEqual(result, expected)


class GetScrapeDayStartTest(TestCase):
    """
    Test get_scrape_day_start() function.

    This function calculates today - X days aligned to 9:00 AM.
    Used for: Time threshold for new posts, tracking existing posts.
    """

    def test_afternoon_scrape_3_days_back(self):
        """Test scraping in afternoon (after 9:00 AM), 3 days back."""
        # Now: 18 Oct 2025 14:30 (after 9:00)
        now = timezone.make_aware(datetime(2025, 10, 18, 14, 30))

        # Current scrape day = 18 Oct (because 14:30 >= 9:00)
        # 3 days back = 15 Oct
        # Expected: 15 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 15, 9, 0))

        result = get_scrape_day_start(now, 3)

        self.assertEqual(result, expected)

    def test_morning_scrape_3_days_back(self):
        """Test scraping in morning (before 9:00 AM), 3 days back."""
        # Now: 18 Oct 2025 08:30 (before 9:00)
        now = timezone.make_aware(datetime(2025, 10, 18, 8, 30))

        # Current scrape day = 17 Oct (because 08:30 < 9:00, belongs to yesterday)
        # 3 days back = 14 Oct
        # Expected: 14 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 14, 9, 0))

        result = get_scrape_day_start(now, 3)

        self.assertEqual(result, expected)

    def test_exactly_9am_3_days_back(self):
        """Test scraping exactly at 9:00 AM, 3 days back."""
        # Now: 18 Oct 2025 09:00 (exactly at 9:00)
        now = timezone.make_aware(datetime(2025, 10, 18, 9, 0))

        # Current scrape day = 18 Oct (because 09:00 >= 9:00)
        # 3 days back = 15 Oct
        # Expected: 15 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 15, 9, 0))

        result = get_scrape_day_start(now, 3)

        self.assertEqual(result, expected)

    def test_late_night_scrape_7_days_back(self):
        """Test scraping late at night (22:47), 7 days back."""
        # Now: 18 Oct 2025 22:47 (late evening)
        now = timezone.make_aware(datetime(2025, 10, 18, 22, 47))

        # Current scrape day = 18 Oct (because 22:47 >= 9:00)
        # 7 days back = 11 Oct
        # Expected: 11 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 11, 9, 0))

        result = get_scrape_day_start(now, 7)

        self.assertEqual(result, expected)

    def test_zero_days_back_afternoon(self):
        """Test 0 days back (today's scrape day start), afternoon."""
        # Now: 18 Oct 2025 14:30
        now = timezone.make_aware(datetime(2025, 10, 18, 14, 30))

        # Current scrape day = 18 Oct
        # 0 days back = 18 Oct
        # Expected: 18 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 18, 9, 0))

        result = get_scrape_day_start(now, 0)

        self.assertEqual(result, expected)

    def test_zero_days_back_morning(self):
        """Test 0 days back (today's scrape day start), morning."""
        # Now: 18 Oct 2025 08:30
        now = timezone.make_aware(datetime(2025, 10, 18, 8, 30))

        # Current scrape day = 17 Oct (before 9:00)
        # 0 days back = 17 Oct
        # Expected: 17 Oct 09:00
        expected = timezone.make_aware(datetime(2025, 10, 17, 9, 0))

        result = get_scrape_day_start(now, 0)

        self.assertEqual(result, expected)


class TimeBoundaryIntegrationTest(TestCase):
    """
    Integration tests for time boundary scenarios.

    Tests realistic scraping scenarios with both functions.
    """

    def test_scrape_window_afternoon(self):
        """Test complete scrape window calculation in afternoon."""
        # Scraping at: 18 Oct 2025 14:30
        now = timezone.make_aware(datetime(2025, 10, 18, 14, 30))

        # Time threshold (3 days back): 15 Oct 09:00
        time_threshold = get_scrape_day_start(now, 3)
        expected_threshold = timezone.make_aware(datetime(2025, 10, 15, 9, 0))
        self.assertEqual(time_threshold, expected_threshold)

        # Upper threshold (today's scrape start): 18 Oct 09:00
        upper_threshold = get_scrape_day_start(now, 0)
        expected_upper = timezone.make_aware(datetime(2025, 10, 18, 9, 0))
        self.assertEqual(upper_threshold, expected_upper)

        # Posts should be processed if:
        # 15 Oct 09:00 <= post_time < 18 Oct 09:00

    def test_scrape_window_late_night(self):
        """Test complete scrape window calculation late at night."""
        # Scraping at: 18 Oct 2025 22:47
        now = timezone.make_aware(datetime(2025, 10, 18, 22, 47))

        # Time threshold (3 days back): 15 Oct 09:00
        time_threshold = get_scrape_day_start(now, 3)
        expected_threshold = timezone.make_aware(datetime(2025, 10, 15, 9, 0))
        self.assertEqual(time_threshold, expected_threshold)

        # Upper threshold (today's scrape start): 18 Oct 09:00
        upper_threshold = get_scrape_day_start(now, 0)
        expected_upper = timezone.make_aware(datetime(2025, 10, 18, 9, 0))
        self.assertEqual(upper_threshold, expected_upper)

        # Posts should be processed if:
        # 15 Oct 09:00 <= post_time < 18 Oct 09:00
        # Post at 18 Oct 10:00 → SKIP (>= upper_threshold)
        # Post at 18 Oct 08:00 → PROCESS (< upper_threshold)

    def test_post_comment_cutoff(self):
        """Test post comment saving cutoff."""
        # Post created: 15 Oct 2025 12:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 12, 0))

        # Comment cutoff: 23 Oct 09:00 (7 days later)
        # Shift: 15 Oct 12:00 + 15h = 16 Oct 03:00 → date = 16 Oct
        # 16 Oct + 7 days = 23 Oct 09:00
        cutoff = get_cutoff_datetime(post_created, 7)
        expected = timezone.make_aware(datetime(2025, 10, 23, 9, 0))
        self.assertEqual(cutoff, expected)

        # Comments should be saved if:
        # comment_time <= 23 Oct 09:00
        comment_within = timezone.make_aware(datetime(2025, 10, 22, 23, 59))
        comment_outside = timezone.make_aware(datetime(2025, 10, 23, 10, 0))

        self.assertLess(comment_within, cutoff)  # Should be saved
        self.assertGreater(comment_outside, cutoff)  # Should be skipped


class GetPostAgeTest(TestCase):
    """
    Test get_post_age() function.

    Calculates post age in days with decimal precision.
    """

    def test_exact_days(self):
        """Test age calculation with exact days."""
        # Post created: 15 Oct 2025 12:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 12, 0))

        # Reference time: 18 Oct 2025 12:00 (exactly 3 days later)
        reference = timezone.make_aware(datetime(2025, 10, 18, 12, 0))

        age = get_post_age(post_created, reference)

        self.assertEqual(age, 3.0)

    def test_fractional_days(self):
        """Test age calculation with fractional days."""
        # Post created: 15 Oct 2025 12:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 12, 0))

        # Reference time: 15 Oct 2025 18:00 (6 hours later = 0.25 days)
        reference = timezone.make_aware(datetime(2025, 10, 15, 18, 0))

        age = get_post_age(post_created, reference)

        self.assertEqual(age, 0.25)

    def test_one_hour_old(self):
        """Test age calculation for 1 hour old post."""
        # Post created: 15 Oct 2025 12:00
        post_created = timezone.make_aware(datetime(2025, 10, 15, 12, 0))

        # Reference time: 15 Oct 2025 13:00 (1 hour later)
        reference = timezone.make_aware(datetime(2025, 10, 15, 13, 0))

        age = get_post_age(post_created, reference)

        # 1 hour = 1/24 days = 0.04 (rounded to 2 decimals)
        self.assertEqual(age, 0.04)

    def test_default_reference_time(self):
        """Test age calculation with default reference time (now)."""
        # Create post 1 hour ago
        post_created = timezone.now() - timedelta(hours=1)

        age = get_post_age(post_created)

        # Should be approximately 0.04 days (tolerance for test execution time)
        self.assertAlmostEqual(age, 0.04, delta=0.01)

    def test_seven_days_old(self):
        """Test age calculation for 7 days old post."""
        # Post created: 11 Oct 2025 09:00
        post_created = timezone.make_aware(datetime(2025, 10, 11, 9, 0))

        # Reference time: 18 Oct 2025 09:00 (exactly 7 days later)
        reference = timezone.make_aware(datetime(2025, 10, 18, 9, 0))

        age = get_post_age(post_created, reference)

        self.assertEqual(age, 7.0)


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
        scrape_run = create_scrape_run(time_window_days=3, min_score=10)

        self.assertIsNotNone(scrape_run)
        self.assertEqual(scrape_run.time_window_days, 3)
        self.assertEqual(scrape_run.min_score, 10)
        self.assertEqual(scrape_run.status, 'running')
        self.assertIsNotNone(scrape_run.run_id)

    def test_run_id_format(self):
        """Test run_id follows YYMMDD-HHMMSS format."""
        scrape_run = create_scrape_run(time_window_days=3, min_score=10)

        # Run ID should match format: YYMMDD-HHMMSS
        self.assertEqual(len(scrape_run.run_id), 13)
        self.assertEqual(scrape_run.run_id[6], '-')

    def test_started_utc_set(self):
        """Test started_utc is automatically set."""
        scrape_run = create_scrape_run(time_window_days=3, min_score=10)

        # Should have started_utc set (not None)
        self.assertIsNotNone(scrape_run.started_utc)


class CompleteScrapeRunTest(TestCase):
    """
    Test complete_scrape_run() function.

    Updates scrape run with completion data.
    """

    def test_complete_successful_run(self):
        """Test completing a successful scrape run."""
        scrape_run = create_scrape_run(time_window_days=3, min_score=10)

        complete_scrape_run(scrape_run, posts_scraped=15, comments_count=350, status='completed')

        scrape_run.refresh_from_db()
        self.assertEqual(scrape_run.posts_scraped, 15)
        self.assertEqual(scrape_run.comments_count, 350)
        self.assertEqual(scrape_run.status, 'completed')
        self.assertIsNotNone(scrape_run.completed_utc)

    def test_complete_failed_run(self):
        """Test completing a failed scrape run."""
        scrape_run = create_scrape_run(time_window_days=3, min_score=10)

        complete_scrape_run(scrape_run, posts_scraped=5, comments_count=50, status='failed')

        scrape_run.refresh_from_db()
        self.assertEqual(scrape_run.status, 'failed')
        self.assertIsNotNone(scrape_run.completed_utc)

    def test_completed_utc_set(self):
        """Test completed_utc is set on completion."""
        scrape_run = create_scrape_run(time_window_days=3, min_score=10)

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
        comments_text, comments_data = get_comments_data(mock_post)

        # Verify results
        self.assertEqual(comments_text, 'This is comment 1 This is comment 2')
        self.assertEqual(len(comments_data), 2)
        self.assertEqual(comments_data[0]['reddit_id'], 'comment1')
        self.assertEqual(comments_data[0]['body'], 'This is comment 1')
        self.assertEqual(comments_data[0]['author'], 'user1')
        self.assertEqual(comments_data[1]['reddit_id'], 'comment2')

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

        _, comments_data = get_comments_data(mock_post)

        self.assertEqual(comments_data[0]['author'], '[deleted]')

    def test_handle_no_comments(self):
        """Test handling post with no comments."""
        mock_post = Mock()
        mock_post.comments.replace_more = Mock()
        mock_post.comments.list = Mock(return_value=[])

        comments_text, comments_data = get_comments_data(mock_post)

        self.assertEqual(comments_text, '')
        self.assertEqual(len(comments_data), 0)

    def test_handle_exception(self):
        """Test handling exception during comment extraction."""
        mock_post = Mock()
        mock_post.comments.replace_more = Mock(side_effect=Exception("API Error"))

        comments_text, comments_data = get_comments_data(mock_post)

        # Should return empty data on exception
        self.assertEqual(comments_text, '')
        self.assertEqual(len(comments_data), 0)


class RefreshTickerAggregatesTest(TestCase):
    """
    Test refresh_ticker_aggregates() function.

    Refreshes materialized view for daily ticker aggregates.
    """

    @patch('reddit.utils.scraping.DailyTickerAggregate')
    def test_successful_refresh(self, mock_aggregate):
        """Test successful materialized view refresh."""
        mock_aggregate.refresh = Mock()

        refresh_ticker_aggregates()

        mock_aggregate.refresh.assert_called_once()

    @patch('reddit.utils.scraping.DailyTickerAggregate')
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
    """

    def setUp(self):
        """Set up common test data."""
        self.scrape_run = create_scrape_run(time_window_days=3, min_score=10)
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

    @patch('reddit.utils.scraping.save_ticker_mention_snapshot')
    @patch('reddit.utils.scraping.save_post_snapshot')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_process_new_post_success(self, mock_get_comments, mock_get_tickers,
                                      mock_save_post, mock_save_comments,
                                      mock_save_snapshot, mock_save_ticker_snapshot):
        """Test successfully processing a new post."""
        # Setup mocks
        mock_post = self.create_mock_post()
        mock_get_comments.return_value = ('TSLA calls', [])
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_reddit_post = Mock()
        mock_save_post.return_value = mock_reddit_post

        # Execute
        result = process_new_post(mock_post, self.now, self.scrape_run)

        # Verify
        self.assertTrue(result)
        mock_save_post.assert_called_once()
        mock_save_comments.assert_called_once()
        mock_save_snapshot.assert_called_once()

    @patch('reddit.utils.scraping.get_comments_data')
    def test_filter_low_score_per_hour(self, mock_get_comments):
        """Test filtering posts with low score per hour."""
        # Post with score 5 but 10 hours old (needs 10+ score)
        mock_post = self.create_mock_post(
            score=5,
            created_utc=(self.now - timedelta(hours=10)).timestamp()
        )

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result)
        mock_get_comments.assert_not_called()

    @patch('reddit.utils.scraping.get_comments_data')
    def test_filter_low_comments_per_hour(self, mock_get_comments):
        """Test filtering posts with low comments per hour."""
        # Post with 2 comments but 10 hours old (needs 5+ comments)
        mock_post = self.create_mock_post(
            score=100,  # Good score
            num_comments=2,
            created_utc=(self.now - timedelta(hours=10)).timestamp()
        )

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result)
        mock_get_comments.assert_not_called()

    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_filter_low_ticker_count(self, mock_get_comments, mock_get_tickers):
        """Test filtering posts with low ticker mentions."""
        mock_post = self.create_mock_post()
        mock_get_comments.return_value = ('some text', [])
        mock_get_tickers.return_value = (1, {'TSLA': 1}, {'TSLA': 1}, {})  # Only 1 ticker

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result)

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
        mock_get_comments.return_value = ('TSLA calls', [])
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertFalse(result)

    @patch('reddit.utils.scraping.create_virtual_ticker_mention_snapshot')
    @patch('reddit.utils.scraping.create_virtual_post_snapshots')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_virtual_snapshots_for_old_post(self, mock_get_comments, mock_get_tickers,
                                                    mock_save_post, mock_save_comments,
                                                    mock_create_virtual, mock_create_ticker):
        """Test creating virtual snapshots for posts older than 1 day."""
        # Post created 2 days ago
        mock_post = self.create_mock_post(
            created_utc=(self.now - timedelta(days=2)).timestamp()
        )

        mock_get_comments.return_value = ('TSLA calls', [])
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_reddit_post = Mock()
        mock_save_post.return_value = mock_reddit_post

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertTrue(result)
        mock_create_virtual.assert_called_once()
        mock_create_ticker.assert_called_once()

    @patch('reddit.utils.scraping.save_ticker_mention_snapshot')
    @patch('reddit.utils.scraping.save_post_snapshot')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_real_snapshot_for_new_post(self, mock_get_comments, mock_get_tickers,
                                               mock_save_post, mock_save_comments,
                                               mock_save_snapshot, mock_save_ticker):
        """Test creating real snapshot for posts less than 1 day old."""
        # Post created 6 hours ago
        mock_post = self.create_mock_post(
            created_utc=(self.now - timedelta(hours=6)).timestamp()
        )

        mock_get_comments.return_value = ('TSLA calls', [])
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_reddit_post = Mock()
        mock_save_post.return_value = mock_reddit_post

        result = process_new_post(mock_post, self.now, self.scrape_run)

        self.assertTrue(result)
        mock_save_snapshot.assert_called_once()
        mock_save_ticker.assert_called_once()


class ProcessExistingPostTest(TestCase):
    """
    Test process_existing_post() function.

    Tests snapshot creation logic for existing posts.
    """

    def setUp(self):
        """Set up common test data."""
        self.scrape_run = create_scrape_run(time_window_days=3, min_score=10)
        self.now = timezone.make_aware(datetime(2025, 10, 18, 14, 30))  # Afternoon

        # Create existing post
        from reddit.models import RedditPost, PostSnapshot
        self.reddit_post = RedditPost.objects.create(
            reddit_id='post123',
            title='Test Post',
            scrape_run=self.scrape_run,
            created_utc=timezone.make_aware(datetime(2025, 10, 15, 12, 0))
        )

        # Create last snapshot (17 Oct)
        self.last_snapshot = PostSnapshot.objects.create(
            post=self.reddit_post,
            scrape_run=self.scrape_run,
            snapshot_date=datetime(2025, 10, 17).date(),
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
        }
        defaults.update(kwargs)

        mock_post = Mock()
        for key, value in defaults.items():
            setattr(mock_post, key, value)

        return mock_post

    @patch('reddit.utils.scraping.save_ticker_mention_snapshot')
    @patch('reddit.utils.scraping.save_post_snapshot')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_snapshot_for_active_post(self, mock_get_comments, mock_get_tickers,
                                             mock_save_post, mock_save_comments,
                                             mock_save_snapshot, mock_save_ticker):
        """Test creating snapshot for active existing post."""
        mock_post = self.create_mock_post(score=100, num_comments=50)
        mock_get_comments.return_value = ('TSLA calls', [])
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_save_post.return_value = self.reddit_post

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertTrue(result)
        mock_save_snapshot.assert_called_once()

    def test_skip_if_snapshot_already_exists(self):
        """Test skipping if snapshot for today already exists."""
        from reddit.models import PostSnapshot

        # Create snapshot for today (18 Oct)
        PostSnapshot.objects.create(
            post=self.reddit_post,
            scrape_run=self.scrape_run,
            snapshot_date=datetime(2025, 10, 18).date(),
            score=100,
            comments_count=50
        )

        mock_post = self.create_mock_post()

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertFalse(result)

    @patch('reddit.utils.scraping.get_comments_data')
    def test_skip_low_delta_score(self, mock_get_comments):
        """Test skipping posts with low delta score per hour."""
        # Delta score = 100 - 50 = 50
        # Delta days = 1 day = 24 hours
        # Need: 50 >= 24 * 1 = 24 (PASS)
        # But if score is only 55:
        # Delta score = 55 - 50 = 5
        # Need: 5 >= 24 (FAIL)

        mock_post = self.create_mock_post(score=55, num_comments=50)

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertFalse(result)
        mock_get_comments.assert_not_called()

    @patch('reddit.utils.scraping.get_comments_data')
    def test_skip_low_delta_comments(self, mock_get_comments):
        """Test skipping posts with low delta comments per hour."""
        # Delta comments = 25 - 20 = 5
        # Delta days = 1 day = 24 hours
        # Need: 5 >= 24 * 0.5 = 12 (FAIL)

        mock_post = self.create_mock_post(score=100, num_comments=25)

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertFalse(result)
        mock_get_comments.assert_not_called()

    @patch('reddit.utils.scraping.create_virtual_ticker_mention_snapshot_incremental')
    @patch('reddit.utils.scraping.create_virtual_post_snapshots_incremental')
    @patch('reddit.utils.scraping.save_comments')
    @patch('reddit.utils.scraping.save_post')
    @patch('reddit.utils.scraping.get_post_ticker_mentions')
    @patch('reddit.utils.scraping.get_comments_data')
    def test_create_virtual_snapshots_for_multi_day_gap(self, mock_get_comments, mock_get_tickers,
                                                        mock_save_post, mock_save_comments,
                                                        mock_create_virtual, mock_create_ticker):
        """Test creating virtual snapshots when gap is more than 1 day."""
        from reddit.models import PostSnapshot

        # Update last snapshot to be 3 days ago (15 Oct)
        self.last_snapshot.snapshot_date = datetime(2025, 10, 15).date()
        self.last_snapshot.save()

        mock_post = self.create_mock_post(score=200, num_comments=100)
        mock_get_comments.return_value = ('TSLA calls', [])
        mock_get_tickers.return_value = (10, {'TSLA': 10}, {'TSLA': 2}, {'TSLA': 8})
        mock_save_post.return_value = self.reddit_post
        mock_create_virtual.return_value = (3, [0.3, 0.3, 0.4], 0)
        mock_create_ticker.return_value = 3

        result = process_existing_post(self.reddit_post, mock_post, self.now, self.scrape_run)

        self.assertTrue(result)
        mock_create_virtual.assert_called_once()
        mock_create_ticker.assert_called_once()

    def test_scrape_day_calculation_before_9am(self):
        """Test scrape day calculation when running before 9:00 AM."""
        from reddit.models import PostSnapshot

        # Set time to early morning (8:30 AM on 18 Oct)
        morning_time = timezone.make_aware(datetime(2025, 10, 18, 8, 30))

        # Current scrape day should be 17 Oct (yesterday)
        # Check if snapshot for 17 Oct exists (yes, created in setUp)

        mock_post = self.create_mock_post()

        result = process_existing_post(self.reddit_post, mock_post, morning_time, self.scrape_run)

        # Should return False because snapshot for 17 Oct already exists
        self.assertFalse(result)
