# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Tests for the heatmap view and its aggregation helpers.

Covers the empty database case (regression for KeyError: 'columns',
which returned HTTP 500 on the home page) and the regular case with
ticker mention data for every filter.
"""
from datetime import timedelta
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from reddit.models import ScrapeRun, RedditPost, PostSnapshot, TickerMentionSnapshot
from reddit.utils.heatmap_aggregations import _empty_heatmap_result
from stocks.models import Stock


# All filter options offered by the heatmap view
FILTERS = ['posts_count', 'posts_comments', 'score']

# Text shown by the template when no ticker data is available
EMPTY_STATE_TEXT = 'No ticker data available'




class HeatmapViewEmptyDatabaseTest(TestCase):
    """
    Test the heatmap view without any scraped data.

    A fresh database without TickerMentionSnapshot rows must render
    an empty state instead of failing with HTTP 500.
    """

    def test_empty_result_contains_all_view_keys(self):
        """Test that the empty result provides every key the view reads."""
        result = _empty_heatmap_result()

        for key in ('dates', 'tickers', 'columns', 'ticker_rows', 'global_max'):
            self.assertIn(key, result)

    def test_all_filters_render_empty_state(self):
        """Test that every filter returns HTTP 200 with the empty state message."""
        for filter_criteria in FILTERS:
            with self.subTest(filter=filter_criteria):
                response = self.client.get(reverse('home'), {'filter': filter_criteria})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, EMPTY_STATE_TEXT)




class HeatmapViewWithDataTest(TestCase):
    """
    Test the heatmap view with a single post mentioning one ticker.

    Ensures the regular rendering path still works for every filter.
    """

    @classmethod
    def setUpTestData(cls):
        """Create one post with a post snapshot and a ticker mention snapshot."""
        snapshot_time = timezone.now().replace(minute=0, second=0, microsecond=0)
        stock = Stock.objects.create(symbol='GME', name='GameStop Corp.', exchange='NYSE')
        scrape_run = ScrapeRun.objects.create(run_id='251216-120000')
        post = RedditPost.objects.create(
            scrape_run=scrape_run,
            reddit_id='abc123',
            title='GME to the moon',
            author='tester',
            created_utc=snapshot_time - timedelta(hours=1),
            url='https://www.reddit.com/r/wallstreetbets/comments/abc123/'
        )
        PostSnapshot.objects.create(
            post=post,
            snapshot_datetime=snapshot_time,
            scrape_run=scrape_run,
            score=42,
            comments_count=10
        )
        TickerMentionSnapshot.objects.create(
            post=post,
            snapshot_datetime=snapshot_time,
            scrape_run=scrape_run,
            stock=stock,
            post_mention_count=2,
            comment_mention_count=3
        )

    def test_all_filters_render_ticker(self):
        """Test that every filter returns HTTP 200 and shows the mentioned ticker."""
        for filter_criteria in FILTERS:
            with self.subTest(filter=filter_criteria):
                response = self.client.get(reverse('home'), {'filter': filter_criteria})

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, '<strong>GME</strong>')
                self.assertNotContains(response, EMPTY_STATE_TEXT)
