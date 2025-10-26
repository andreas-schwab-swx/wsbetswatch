# WSBETSWATCH Backend

Django REST API for analyzing Reddit r/wallstreetbets discussions.

## Tech Stack

- Django 5.2.7 + Django REST Framework
- PostgreSQL 18
- Python 3.13

## Quick Start

```bash
python manage.py migrate
python manage.py runserver
```

## Apps

- **reddit**: Reddit data scraping and storage
- **stocks**: Stock data management
- **analysis**: Sentiment analysis and aggregation
