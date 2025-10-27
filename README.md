# WSBETSWATCH - Reddit WallStreetBets Analysis

Social media sentiment analysis for stock trading, focused on r/wallstreetbets discussions.

## Project Overview

This project analyzes Reddit discussions from r/wallstreetbets to identify stock ticker mentions, sentiment trends, and trading patterns. The system combines structured data storage (PostgreSQL) with semantic analysis capabilities (planned: ChromaDB + Ollama).

## Technology Stack

- **Backend**: Django 5.2.7 with Django REST Framework
- **Database**: PostgreSQL 18
- **Web Server**: NGINX with SSL (mkcert)
- **Container**: Docker Compose development environment
- **Python**: 3.13 (Debian Trixie)
- **Data Analysis**: BeautifulSoup, Requests, tqdm
- **Planned**: ChromaDB for vector storage, Ollama for LLM analysis

## Architecture

### Django Apps

#### `stocks`
- **Purpose**: Stock ticker and exchange metadata management
- **Data Sources**:
  - NASDAQ listings: https://datahub.io/core/nasdaq-listings/_r/-/data/nasdaq-listed-symbols.csv
  - NYSE listings: https://datahub.io/core/nyse-other-listings/_r/-/data/nyse-listed.csv
- **Models**: `Stock`, `Exchange`
- **Status**: ⏳ In development

#### `reddit`
- **Purpose**: Reddit post scraping and storage
- **Target**: r/wallstreetbets
- **Models**: `RedditPost`, `PostMention`
- **Features**: Ticker mention detection, post metadata storage
- **Status**: ⏳ Planned

#### `analysis`
- **Purpose**: Central analysis engine
- **Features**:
  - Sentiment analysis
  - Ticker mention frequency
  - Correlation: Social mentions vs. price movements
  - ChromaDB integration for semantic search
  - Ollama LLM integration
- **Models**: `Sentiment`, `TrendAnalysis`, `TickerStats`
- **Status**: ⏳ Planned

### Future Extensions

- **benzinga**: News feed integration
- **twelvedata**: Market data API integration
- **twitter/discord**: Additional social media sources

## Project Structure

```
/workspace/
├── code/backend/                  # Django application
│   ├── wsbetswatch_django/        # Project settings
│   ├── stocks/                    # Stock ticker management
│   ├── reddit/                    # Reddit scraping
│   ├── analysis/                  # Analysis engine
│   ├── manage.py
│   └── .venv -> /.venv
├── docker/                        # Docker configuration
│   ├── compose.yml                # Docker Compose setup
│   ├── config/                    # Service configurations
│   │   ├── wsbetswatch-django-requirements.txt
│   │   └── wsbetswatch-nginx-default.conf
│   ├── scripts/                   # Entrypoint scripts
│   └── *.Dockerfile
├── data/containers/               # Persistent data volumes
│   ├── wsbetswatch-django/
│   ├── wsbetswatch-postgres/
│   ├── wsbetswatch-pgadmin/
│   └── wsbetswatch-nginx/
└── .devcontainer/                 # VS Code DevContainer config
```

## Docker Services

- **wsbetswatch-django**: Django application (port 8000)
- **wsbetswatch-postgres**: PostgreSQL database (port 5432)
- **wsbetswatch-nginx**: Reverse proxy with SSL (ports 80, 443)
- **wsbetswatch-pgadmin**: Database admin interface (port 5050)
- **wsbetswatch-mkcert**: SSL certificate generation

## Development Workflow

### Phase 1: Stock Ticker Management ⏳ Current
1. Download NASDAQ and NYSE listings
2. Parse CSV files
3. Create Stock and Exchange models
4. Import ticker data into PostgreSQL
5. Management command: `import_stock_listings`

### Phase 2: Reddit Scraping 📋 Next
1. Create RedditPost and PostMention models
2. Implement Reddit API/scraper
3. Search for ticker mentions in posts
4. Store posts with metadata
5. Management command: `scrape_wallstreetbets`

### Phase 3: Basic Analysis 📋 Planned
1. Ticker mention frequency counting
2. Time-based aggregations
3. Basic sentiment scoring
4. Dashboard/API endpoints

### Phase 4: Advanced Analysis 📋 Future
1. ChromaDB integration for semantic search
2. Ollama LLM for content analysis
3. Correlation analysis with market data
4. Predictive modeling

## Getting Started

### Prerequisites
- Docker and Docker Compose
- VS Code with DevContainer support (recommended)

### Setup

1. Clone the repository
2. Open in VS Code with DevContainer
3. Container will automatically:
   - Create Python virtual environment
   - Install dependencies
   - Initialize Django project
   - Set up database

### Database Access

- **PostgreSQL**: `localhost:5432`
  - Database: `wsbetswatchdb`
  - User: `postgres`
  - Password: `password123`

- **pgAdmin**: http://localhost:5050
  - Email: `andreas.schwab@softworx.at`
  - Password: `admin`

### Django Development

```bash
# Inside DevContainer
source /.venv/bin/activate

# Run migrations
python manage.py migrate

# Create superuser
python manage.py createsuperuser

# Run development server
python manage.py runserver 0.0.0.0:8000
```

## Configuration

- **Timezone**: Europe/Vienna
- **Allowed Hosts**: `localhost`, `wsbetswatch-django.local`
- **Virtual Environment**: `/.venv` (symlinked to `/code/.venv`)

## Important Notes

- Claude Code runs inside DevContainer (no Docker access)
- Container management must be done from host system
- All configuration files persist in `/data/containers/`
- SSL certificates generated via mkcert

## License

Copyright (C) 2025 softworx by andreas schwab
Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

## Contributing

This is a private development project focused on financial data analysis and sentiment tracking.
