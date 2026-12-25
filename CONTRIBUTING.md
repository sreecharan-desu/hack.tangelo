# Contributing to Tangelo

Thanks for helping make Tangelo better.

## Reporting bugs and ideas

Open an issue with the bug or feature template. For bugs, include your OS, Python version, whether you used local Postgres/Redis or Docker, the request you sent, and what you expected to happen.

Do not open a public issue for security problems. See [SECURITY.md](SECURITY.md).

## Development setup

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), and Postgres 15+. Redis 7 is optional. Document upload also needs MinIO or another S3-compatible store. Use a local database. Do not point a contributor checkout at a hosted production database, and do not paste production secrets into `.env`.

```bash
git clone https://github.com/sreecharan-desu/hack.tangelo.git
cd hack.tangelo
cp .env.example .env
# .env.example already targets local Postgres and Redis.
# Set JWT_SECRET_KEY to a random string of at least 32 bytes.
# Keep DEV_ADMIN_EMAIL on an @example.com address.

uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"

# Alembic reads DATABASE_URL from the process environment, not from .env.
# Do not `source .env`: JSON values such as CORS_ORIGINS are not valid shell.
# A DATABASE_URL already exported in the shell overrides .env; point it at local Postgres.
export DATABASE_URL=postgresql+asyncpg://tangelo:tangelo@localhost:5432/tangelo
export DATABASE_URL_UNPOOLED="$DATABASE_URL"
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --no-proxy-headers
```

The API listens on http://localhost:8000. Interactive docs: http://localhost:8000/docs.

`scripts/seed.py` refuses to run when `APP_ENV=production`. It creates roles, permissions, leave types, and a local admin from `DEV_ADMIN_EMAIL` / `DEV_ADMIN_PASSWORD`. Use fictional `@example.com` accounts only.

Optional Docker services:

```bash
docker compose up -d redis minio
docker compose --profile test up -d postgres-test
```

`postgres-test` listens on localhost:5433 with user, password, and database `hrmf_test`.

## Testing

```bash
ruff check app tests
mypy app
pytest -q --cov=app --cov-report=term-missing
```

API tests use in-memory SQLite by default. Live Redis tests, including login lockout after five failures, need Redis on `REDIS_URL` (default `redis://localhost:6379/0`).

The live uvicorn lockout regression needs local Postgres and Redis. Set `POSTGRES_TEST_URL` to a local database before the full suite as well; those tests fail if that variable is missing or unreachable:

```bash
POSTGRES_TEST_URL=postgresql+asyncpg://USER:PASSWORD@localhost:5432/DBNAME \
  pytest -q tests/integration/test_uvicorn_lockout.py tests/unit/test_client_ip.py
```

Accounts in tests must stay on `@example.com`. Use a spare local database for `POSTGRES_TEST_URL`; that regression recreates the public schema.

CI runs ruff, mypy, migrations against Postgres, pytest with coverage, and a Docker image build.

## Pull requests

- Keep changes focused, and describe what you changed and how you tested it.
- Follow the existing layout: FastAPI presentation, application use cases, domain rules, SQLAlchemy infrastructure.
- Run `ruff check app tests`, `mypy app`, and `pytest` before you open the pull request.
- Update `CHANGELOG.md` under Unreleased when the change is visible to users or contributors.
- Do not commit `.env`, production credentials, or real employee data.
- Leave the HR_ADMIN role-grant policy as it is unless a maintainer asks for a change. `PUT /api/v1/users/{id}/roles` still lets any caller with `admin.manage` assign `HR_ADMIN`.

By contributing, you agree that your contributions are licensed under the MIT License.
