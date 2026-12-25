# Tangelo

This is a college project: an HR management API.

[![ci](https://github.com/sreecharan-desu/tangelo/actions/workflows/ci.yml/badge.svg)](https://github.com/sreecharan-desu/tangelo/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

FastAPI service for HR operations: authentication, employees, departments, attendance, leave, documents, recruitment, performance, notifications, audit logs, and reports.

A hosted demo may be available at https://hrms-backend-silk.vercel.app. Local development does not need that host, a Neon project, or any production secret.

Client contract: [docs/FRONTEND.md](docs/FRONTEND.md)

## Architecture

```
HTTP clients
  → FastAPI presentation (`/api/v1/*`, `/internal/*`)
  → application use cases and RBAC checks
  → domain rules
  → SQLAlchemy / Postgres, Redis, S3-compatible storage, job outbox
```

| Concern | Implementation |
|---|---|
| API | FastAPI, ORJSON responses, `{success, data, message}` envelope |
| Auth | Argon2 passwords, HS256 access tokens, rotating refresh tokens |
| Authorization | Role permissions plus resource checks (self, manager, HR) |
| Persistence | Async SQLAlchemy 2, Alembic, Postgres |
| Cache / lockout | Redis; permission/OTP cache may degrade, login lockout fails closed if Redis is down |
| Files | Presigned S3/MinIO upload and download |
| Jobs | Postgres outbox drained by `/internal/jobs/drain` or the ARQ worker |
| Deploy | Docker, or Vercel Python function (`api/index.py`) |

`/internal/*` is for health checks, readiness, cron drain, and cache maintenance. Clients should not call those routes.

Role grants: `PUT /api/v1/users/{id}/roles` lets any caller with `admin.manage` assign roles, including `HR_ADMIN`. That policy is unchanged in this repository's contributor docs.

## API overview

All business routes are under `/api/v1`.

| Area | Paths |
|---|---|
| Auth | `POST /auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/forgot-password`, `/auth/verify-otp`, `/auth/reset-password`, `GET /auth/me` |
| Users | `GET /users`, `GET /users/{id}`, `PUT /users/{id}/roles` |
| Employees | `POST/GET /employees`, `GET/PATCH/DELETE /employees/{id}`, compensation and nested attendance/leave/documents/performance |
| Departments | `POST/GET /departments`, `GET/PATCH/DELETE /departments/{id}`, `GET /departments/{id}/children` |
| Attendance | `POST /attendance/check-in`, `/check-out`, `/manual`, `GET /attendance`, `GET/PATCH /attendance/{id}` |
| Leave | `POST/GET /leaves`, `GET /leaves/balances/me`, approve/reject/cancel, `GET /leave-types` |
| Documents | presigned `POST /documents/upload`, confirm, list, get, delete |
| Recruitment | jobs, applications, stage moves, interviews, feedback |
| Performance | cycles, reviews, submit, approve |
| Other | notifications, audit logs, headcount / attendance / leave reports |

OpenAPI is served at `/docs` when `DOCS_ENABLED=true` or `APP_ENV` is not `production`.

## Local setup

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Postgres 15+, Redis 7+. MinIO or S3 is needed for document upload. Use a local database. Do not copy production connection strings into `.env`.

Create a local role and database (example names only):

```bash
sudo -u postgres psql -c "CREATE USER tangelo WITH PASSWORD 'tangelo';"
sudo -u postgres psql -c "CREATE DATABASE tangelo OWNER tangelo;"
```

Then install, migrate, and seed:

```bash
cp .env.example .env
# set JWT_SECRET_KEY to a random string of at least 32 bytes
# keep DEV_ADMIN_EMAIL as an @example.com address, e.g. admin@example.com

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

Seeded local admin: `admin@example.com` and the password you set in `DEV_ADMIN_PASSWORD`. Use fictional `@example.com` accounts only.

Docker (Redis and MinIO; Postgres is optional via the test profile):

```bash
docker compose up -d redis minio
# optional local Postgres on 5433, user/password/db hrmf_test
docker compose --profile test up -d postgres-test
```

If you use `postgres-test`, point `DATABASE_URL` at `postgresql+asyncpg://hrmf_test:hrmf_test@localhost:5433/hrmf_test`.

### Environment

Copy `.env.example`. The defaults are for a local machine. Important settings:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Local async SQLAlchemy URL (`postgresql+asyncpg://...@localhost/...`) |
| `DATABASE_URL_UNPOOLED` | Direct URL used by Alembic; same local database is fine |
| `REDIS_URL` | Local Redis for cache, login lockout, and OTP attempt limits |
| `JWT_SECRET_KEY` | HS256 secret, at least 32 bytes; generate your own for local use |
| `CORS_ORIGINS` | Allowed browser origins |
| `TRUSTED_PROXIES` | TCP peers allowed to supply `X-Forwarded-For`. Empty means lockout uses the direct peer |
| `STORAGE_*` | Bucket and local MinIO credentials for presigned URLs |
| `SMTP_*` | Optional outbound mail for password reset; leave blank locally if unused |
| `INTERNAL_API_TOKEN` | Local header for `/internal/ready` and cache clear |
| `CRON_SECRET` | Local bearer or `X-Cron-Secret` for job drain |
| `DOCS_ENABLED` | Force-enable OpenAPI in production |

`scripts/seed.py` refuses to run when `APP_ENV=production`. It creates roles, permissions, leave types, and a local admin from `DEV_ADMIN_EMAIL` / `DEV_ADMIN_PASSWORD`.

## Tests

```bash
ruff check app tests
mypy app
pytest -q --cov=app --cov-report=term-missing
```

API tests use in-memory SQLite. CI also starts Postgres and Redis, runs migrations, then the same pytest suite with `POSTGRES_TEST_URL` set.

Live Redis tests, including login lockout, need Redis on localhost. The live uvicorn lockout regression needs local Postgres and Redis. Set `POSTGRES_TEST_URL` to a local database; the test fails if that variable is missing or unreachable:

```bash
POSTGRES_TEST_URL=postgresql+asyncpg://USER:PASSWORD@localhost:5432/DBNAME \
  pytest -q tests/integration/test_uvicorn_lockout.py tests/unit/test_client_ip.py
```

Local load-test notes: [benchmarks/README.md](benchmarks/README.md). Use a local Postgres URL there as well.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md). Notable changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Deployment

Deployment is optional. Contributors can develop and test entirely on local Postgres and Redis.

- **Docker:** build the image from the included `Dockerfile` and run migrations before serving traffic.
- **Vercel:** `api/index.py` exports the FastAPI app. `vercel.json` rewrites all paths to that function and schedules a daily drain of `/internal/jobs/drain`. If you operate a hosted instance, set that environment's variables in the host, including `CRON_SECRET`. Do not commit those values.
- Run `alembic upgrade head` against the target database before a release that includes schema changes.

## License

MIT — see [LICENSE](LICENSE).

Maintained by [SreeCharan Desu](https://www.sreecharandesu.in).
