# Claude Code Guidelines

## Language Guidelines

- **Communication language**: German (Deutsch)
- **Code comments**: English only
- **Code documentation**: English only
- **Commit messages**: English only
- **Variable/function names**: English only

## Style Guidelines

- **No emojis**: Never use emoji symbols in communication, code, or documentation
- **Concise responses**: Keep responses direct and to the point
- **Professional tone**: Technical and objective communication
- **Compact code**: When asked for more compact code, make it more efficient and reduce redundancy, but NEVER remove comments. Comments are essential documentation.

## Code Style

- **Docstrings**: Use Google-style docstrings with Args, Returns, Raises sections
- **Function spacing**: Two blank lines before each function definition
- **Model documentation**: Use class docstrings and field help_text
- **Imports**: All imports must be at the top of the file (global scope). Never use imports inside functions except in rare exceptional cases
- **Example function**:
  ```python
  def function_name(arg1, arg2):
      """
      Brief description of function.

      Args:
          arg1: Description of arg1
          arg2: Description of arg2

      Returns:
          Description of return value

      Raises:
          ExceptionType: When this exception is raised
      """
  ```
- **Example model**:
  ```python
  class ModelName(models.Model):
      """
      Brief description of the model.

      Extended description explaining the model's purpose
      and context within the application.
      """
      field_name = models.CharField(
          max_length=100,
          help_text='Description of this field'
      )
  ```

## Project Context

### Project Overview
This project analyzes Reddit discussions from r/wallstreetbets to extract trading sentiment and stock mentions. Production runs at wsbetswat.ch; `README.md` holds the basics (apps, layout, quick start, addresses).

### Technology Stack
- **Backend**: Django 6.1 with Django REST Framework
- **Database**: PostgreSQL 18 (`wsbetswatchdb`)
- **Web Server**: NGINX with SSL (mkcert) in dev; Gunicorn behind nginx in production
- **Container**: Docker Compose development environment
- **Admin Tools**: pgAdmin 4
- **Data Collection**: PRAW (Reddit API), Requests, NumPy
- **Frontend build**: Node 26, Sass, Bootstrap
- **Future**: Ollama for LLM integration
- **Versions**: Django, Python, Node and the package pins follow swxtrader (`~/Documents/Django/swxtrader`); no divergent lines

### Development Environment
- Claude Code runs on the Mac (VS Code extension) and has Docker access
- Python 3.14 (Debian Trixie) in the web image; the venv is part of the image (`/opt/venv`, on `PATH`), so `python` runs without activation
- `.venv` in the repository root only serves VS Code (`docker/scripts/mac/init/setup-host-venv.sh`)
- Zsh with Oh My Zsh in the web container (`docker/scripts/stack/shell.sh`)

### Project Structure
```text
wsbetswatch/
├── code/                      # Django project, mounted at /code in web
│   ├── wsbetswatch_django/    # Settings (settings.py, settings_dev.py, settings_prod.py, settings_test.py)
│   ├── stocks/ reddit/ analysis/
│   ├── requirements.txt       # Python dependencies, pinned
│   ├── package.json           # Node dependencies (lockfile committed)
│   └── manage.py
├── docker/
│   ├── compose.yml            # Development stack
│   ├── .env                   # Development configuration (not committed)
│   ├── config/                # stack/ (Dockerfiles, nginx.conf, dev/.env.example), prod/, logrotate/
│   └── scripts/               # stack/ (entrypoints, shell.sh), mac/ (host scripts), prod/ (deploy)
└── data/                      # Local only: containers/ (bind mounts), backups/
```

### Services (Docker Compose, project `wsbetswatch`)
- **web**: Django runserver on 8000, reachable only through nginx
- **db**: PostgreSQL 18, volume `db-data`, host port `127.0.0.1:5433`
- **nginx**: TLS proxy, site on `8443`, pgAdmin on `127.0.0.1:5443`
- **pgadmin**: pgAdmin 4 in desktop mode (no login page)
- **mkcert**: one-shot, issues the certificate and keeps the root CA in `data/containers/mkcert/caroot`
- **npm**: builds and watches the static files (`code/static_src/` -> `code/static/`)
- **logrotate**: rotates `data/containers/web/log/*.log` daily

The host ports leave 443 and 5432 to the swxtrader stack on the same Mac.

### Configuration
- Configuration comes from environment variables only; no settings module reads a `.env` file
- Dev: compose reads `docker/.env` and passes the Django variables to web (`web.environment` in `compose.yml`); a change takes effect after `docker compose up -d`, not after `restart`
- Production: systemd and the deploy scripts read `~/wsbetswatch_app/.env`
- `DJANGO_SETTINGS_MODULE` selects `settings_dev` or `settings_prod` (`settings_test`: prod without the HTTPS redirect, for the suite in the deploy); a missing required variable stops the start with its name (`REQUIRED_ENV_VARS`)
- Templates: `docker/config/stack/dev/.env.example` and `docker/config/prod/.env.example`; their header says what to touch when a variable is added or removed
- Never read `.env` files or other files holding passwords; only variable names
- Timezone: Europe/Vienna

### Development Workflow
Run from `docker/`:
- `docker compose up -d` starts the stack; the images are built where missing
- `docker compose exec web python manage.py <command>` for every Django command
- Tests: `docker compose exec web python -W error manage.py test`
- A new package goes into `code/requirements.txt`; web installs it on start (`docker compose restart web`)
- Database dump: `docker/scripts/mac/dump-dev-db.sh` writes to `data/backups/`

### Git and Deploy
- Claude commits its own changes; Andreas always pushes. Never run `git push`
- Before a commit that adds or removes files, run `docker/scripts/mac/sync-files.sh` and commit the ship lists it writes (`docker/config/stack/dev/dev-files.txt`, `docker/config/prod/prod-files.txt`) in the same commit; production deploys a sparse checkout of exactly its list, and the guard test `test_ship_lists` fails until the lists match
- Production (eagle1, `~wsbetswatch/wsbetswatch_app`) is a sparse checkout of this repository; every push to `main` deploys it through GitHub Actions (`.github/workflows/deploy.yml` -> `docker/scripts/prod/deploy.sh`: pull, pip, npm build, migrate, collectstatic, gunicorn restart, readiness, test suite)
- SSH: `wsbetswatch_eagle1` (user `wsbetswatch`; its only sudo rule restarts `wsbetswatch-gunicorn.service`); deploy log `/var/log/wsbetswatch_app/deploy.log`
- Writes on eagle1 and deletions of data need Andreas' OK first
