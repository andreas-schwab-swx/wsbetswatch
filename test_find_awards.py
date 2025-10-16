#!/usr/bin/env python
"""
Search for posts with awards, gildings, or crossposts.
"""
import os
import sys
import django

sys.path.insert(0, '/workspace/code/backend')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'django_wsbets.settings')
django.setup()

import praw
from django.conf import settings

reddit = praw.Reddit(
    client_id=settings.REDDIT_CLIENT_ID,
    client_secret=settings.REDDIT_CLIENT_SECRET,
    user_agent=settings.REDDIT_USER_AGENT,
)

subreddit = reddit.subreddit('wallstreetbets')

print('=== Searching for posts with awards/crossposts ===\n')

# Search through top posts of the month (more likely to have awards)
checked = 0
found_gilded = 0
found_awards = 0
found_crossposts = 0

print('Checking top posts of the month...\n')

for post in subreddit.top(time_filter='month', limit=100):
    checked += 1

    has_something = False

    if post.gilded > 0:
        found_gilded += 1
        has_something = True

    if post.total_awards_received > 0:
        found_awards += 1
        has_something = True

    if post.num_crossposts > 0:
        found_crossposts += 1
        has_something = True

    if has_something:
        print(f'Post: {post.title[:60]}...')
        print(f'  Score: {post.score}')
        print(f'  Gilded: {post.gilded}')
        print(f'  Total Awards: {post.total_awards_received}')
        print(f'  Crossposts: {post.num_crossposts}')
        print(f'  All Awardings: {post.all_awardings[:100] if post.all_awardings else "[]"}')
        print(f'  Gildings: {post.gildings}')
        print(f'  URL: {post.url}')
        print()

print(f'\n=== Summary ===')
print(f'Checked: {checked} posts')
print(f'Posts with gilded > 0: {found_gilded}')
print(f'Posts with total_awards_received > 0: {found_awards}')
print(f'Posts with num_crossposts > 0: {found_crossposts}')
