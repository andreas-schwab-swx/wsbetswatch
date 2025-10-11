"""
Django settings auto-loader for django_wsbets project.

Automatically loads the appropriate settings module based on .env file location:
1. Check for .env in project root (Production: .parent.parent.parent.parent/.env)
2. Check for /host-mounts/.env (Development in Docker)
3. Read DJANGO_ENV from .env and load settings_{DJANGO_ENV}.py
4. Raise error if no .env file found
"""

import sys
from pathlib import Path
import environ


# Initialize environment variables
env = environ.Env()

# Try to find and read .env file
# Priority 1: Production - .env in project root (4 levels up from this file)
env_file_prod = Path(__file__).resolve().parent.parent.parent.parent / '.env'
# Priority 2: Development - /host-mounts/.env
env_file_dev = Path('/host-mounts/.env')

if env_file_prod.exists():
    print(f"Loading .env from: {env_file_prod}")
    env.read_env(str(env_file_prod))
elif env_file_dev.exists():
    print(f"Loading .env from: {env_file_dev}")
    env.read_env(str(env_file_dev))
else:
    print("ERROR: No .env file found!")
    sys.exit(1)

# Get DJANGO_ENV from .env file
django_env = env('DJANGO_ENV')
print(f"DJANGO_ENV={django_env}")

# Dynamically import settings based on DJANGO_ENV
if django_env == 'prod':
    from .settings_prod import *
elif django_env == 'dev':
    from .settings_dev import *
else:
    print(f"ERROR: Unknown DJANGO_ENV '{django_env}'")
    sys.exit(1)
