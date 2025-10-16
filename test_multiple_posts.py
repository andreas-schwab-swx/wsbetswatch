#!/usr/bin/env python
"""
Test if subreddit_subscribers is the same across posts.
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

print('=== Testing subreddit_subscribers across posts ===\n')

for i, post in enumerate(subreddit.new(limit=5), 1):
    print(f'{i}. Post: {post.title[:50]}...')
    print(f'   Score: {post.score}')
    print(f'   Subscribers: {post.subreddit_subscribers}')
    print(f'   Created: {post.created_utc}')
    print()
