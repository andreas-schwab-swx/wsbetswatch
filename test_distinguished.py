#!/usr/bin/env python
"""
Find posts with distinguished field set (moderator/admin posts).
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

print('=== Searching for distinguished posts ===\n')

# Check hot posts (stickied posts are usually distinguished)
for post in subreddit.hot(limit=10):
    if post.distinguished is not None or post.stickied:
        print(f'Post: {post.title[:60]}...')
        print(f'  Distinguished: {post.distinguished}')
        print(f'  Distinguished Type: {type(post.distinguished)}')
        print(f'  Stickied: {post.stickied}')
        print(f'  Author: {post.author}')
        print()

# Also check comments in a stickied post for distinguished examples
print('\n=== Checking comments for distinguished examples ===\n')
for post in subreddit.hot(limit=5):
    if post.stickied:
        post.comments.replace_more(limit=0)
        for comment in post.comments[:20]:
            if comment.distinguished is not None:
                print(f'Comment by {comment.author}:')
                print(f'  Distinguished: {comment.distinguished}')
                print(f'  Distinguished Type: {type(comment.distinguished)}')
                print(f'  Body: {comment.body[:60]}...')
                print()
                break
        break
