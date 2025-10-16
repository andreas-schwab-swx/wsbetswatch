#!/usr/bin/env python
"""
Test boolean field types: stickied, locked, over_18, spoiler, etc.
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

print('=== Testing Boolean Fields ===\n')

for post in subreddit.hot(limit=5):
    print(f'Post: {post.title[:50]}...')
    print(f'  stickied: {post.stickied} (type: {type(post.stickied).__name__})')
    print(f'  locked: {post.locked} (type: {type(post.locked).__name__})')
    print(f'  over_18: {post.over_18} (type: {type(post.over_18).__name__})')
    print(f'  spoiler: {post.spoiler} (type: {type(post.spoiler).__name__})')
    print(f'  is_self: {post.is_self} (type: {type(post.is_self).__name__})')
    print(f'  is_original_content: {post.is_original_content} (type: {type(post.is_original_content).__name__})')
    print()

    if post.stickied or post.locked:
        print(f'  ↑ Found special case!\n')
