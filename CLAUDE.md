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
This project analyzes Reddit discussions from r/wallstreetbets to extract trading sentiment and stock mentions.

### Technology Stack
- **Backend**: Django 5.2.7 with Django REST Framework
- **Database**: PostgreSQL 18 (wsbetswatchdb)
- **Web Server**: NGINX with SSL (mkcert)
- **Container**: Docker Compose development environment
- **Admin Tools**: pgAdmin 4
- **Data Analysis**: Python with BeautifulSoup, Requests
- **Future**: Ollama for LLM integration

### Development Environment
- Python 3.13 (Debian Trixie)
- Virtual environment in Docker volume (`/.venv`)
- Symlinked to `/code/.venv` for VS Code access
- VS Code DevContainer with Claude Code integration
- Zsh with Oh My Zsh (agnoster theme)

### Project Structure
```
/workspace/
├── code/backend/              # Django application code
│   ├── wsbetswatch_django/    # Django project settings
│   ├── manage.py              # Django management script
│   └── .venv -> /.venv        # Symlink to venv
├── docker/                    # Docker configuration
│   ├── compose.yml            # Docker Compose setup
│   ├── config/                # Service configurations
│   └── scripts/               # Entrypoint scripts
├── data/containers/           # Persistent data volumes
└── .devcontainer/             # VS Code DevContainer config
```

### Services (Docker Compose)
- **wsbetswatch-django**: Django application (port 8000)
- **wsbetswatch-postgres**: PostgreSQL database (port 5432)
- **wsbetswatch-nginx**: Reverse proxy with SSL (ports 80, 443)
- **wsbetswatch-pgadmin**: Database admin interface (port 5050)
- **wsbetswatch-mkcert**: SSL certificate generation

### Key Configuration
- Django allowed hosts: `localhost`, `wsbetswatch-django.local`
- Timezone: Europe/Vienna
- Database: PostgreSQL with user `postgres`
- Python dependencies: See `/docker/config/wsbetswatch-django-requirements.txt`
- Environment variables (container): `/host-mounts/.env`
- Environment variables (host): `/data/containers/wsbetswatch-django/host-mounts/.env`

### Environment Variables
Configuration via `.env` file:
- **Container path**: `/host-mounts/.env`
- **Host path**: `/data/containers/wsbetswatch-django/host-mounts/.env`
- **Reddit API**: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`
- **Reddit Auth**: `REDDIT_USERNAME`, `REDDIT_PASSWORD` (optional)
- **Django**: `DEBUG`, `SECRET_KEY`
- **Database**: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`

See `.env.example` in the same directory for template.

### Development Workflow
1. Container creates venv automatically on first run
2. Django project auto-initialized if not present
3. VS Code connects via DevContainer
4. All config files persist in `/data/containers/`

### Important Constraints
- **No Docker access**: Claude Code runs inside the DevContainer and has no access to Docker commands
- **No docker-compose**: Container management must be done from the host system
- **Limited system access**: Only access to files and tools within the container environment
