# LERNA Backend

FastAPI + SQLAlchemy async backend for the LERNA school-management platform.

## Architecture

The existing import paths and module layout are intentionally retained to avoid breaking routes, migrations, and deployed integrations. The codebase follows a layered architecture:

```text
HTTP request
    app/api/v1/                 Routers, auth dependencies, request/response handling
        ↓
    app/services/               Business rules and transaction orchestration
        ↓
    app/repositories/           SQLAlchemy queries and persistence
        ↓
    app/models/                 SQLAlchemy ORM models
    app/schemas/                Pydantic request/response contracts
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for responsibilities and conventions, and [docs/PERFORMANCE.md](docs/PERFORMANCE.md) for the optimization work and production tuning guidance.

## Requirements

- Python 3.11–3.13 (the supported range is declared in `pyproject.toml`)
- PostgreSQL
- `uv` for dependency and command management

## Local setup

1. Create a local `.env` file from your deployment's secret store. Never commit `.env` or credentials.
2. Install dependencies:

   ```bash
   uv sync
   ```

3. Apply database migrations:

   ```bash
   uv run alembic upgrade head
   ```

4. Start the API:

   ```bash
   uv run uvicorn app.main:app --reload
   ```

## Database pool settings

Pool settings are per worker process. Optional environment variables and defaults:

| Variable | Default | Meaning |
|---|---:|---|
| `DB_POOL_SIZE` | `5` | Persistent connections per worker |
| `DB_MAX_OVERFLOW` | `10` | Temporary connections above pool size |
| `DB_POOL_TIMEOUT_SECONDS` | `30` | Seconds to wait for a connection |
| `DB_POOL_RECYCLE_SECONDS` | `1800` | Recycle connections after this age |
| `DB_SQL_ECHO` | `false` | SQL logging; keep off in production |
| `API_GZIP_MINIMUM_SIZE` | `1024` | Minimum response bytes for gzip |

Budget connections across all workers: `workers × (pool_size + max_overflow)` must fit below PostgreSQL's connection limit, leaving capacity for migrations, admin tools, and other services. Tune with real traffic and database metrics rather than increasing pool sizes blindly.

## Migrations

Create new schema changes with Alembic and include a reversible downgrade. Review generated SQL before deploying. Back up production data before schema changes.

The query-performance indexes are introduced by revision `b5ad920e17c4`. Deploy it with:

```bash
uv run alembic upgrade head
```

## Testing and checks

Run syntax compilation:

```bash
uv run python -m compileall -q app scripts alembic
```

Run the optimization regression tests (install `pytest` in the development environment if it is not already available):

```bash
uv run pytest
```

Database integration tests and load tests should run against a disposable PostgreSQL database/staging deployment before production rollout.
