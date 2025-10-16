#!/usr/bin/env python
"""
Test script to discover available Reddit post attributes.
"""
import os
import sys
import django

# Add backend to path
sys.path.insert(0, '/workspace/code/backend')

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'django_wsbets.settings')
django.setup()

import praw
from django.conf import settings

# Initialize Reddit
reddit = praw.Reddit(
    client_id=settings.REDDIT_CLIENT_ID,
    client_secret=settings.REDDIT_CLIENT_SECRET,
    user_agent=settings.REDDIT_USER_AGENT,
)

# Get r/wallstreetbets
subreddit = reddit.subreddit('wallstreetbets')

print('=== Testing Reddit Post Attributes ===\n')

# Get one hot post
for post in subreddit.hot(limit=1):
    print(f'Post: {post.title[:60]}...')
    print(f'Score: {post.score}')
    print(f'URL: {post.url}\n')

    # Get all attributes using dir()
    attrs = [attr for attr in dir(post) if not attr.startswith('_') and not callable(getattr(post, attr, None))]

    print('=== Available Attributes ===')
    for attr in sorted(attrs):
        try:
            value = getattr(post, attr)
            # Truncate long values
            value_str = str(value)[:100] if len(str(value)) > 100 else str(value)
            print(f'{attr}: {value_str}')
        except Exception as e:
            print(f'{attr}: <Error: {e}>')

    break
