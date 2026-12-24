# hrms-backend

[![ci](https://github.com/sreecharan-desu/hrms-backend/actions/workflows/ci.yml/badge.svg)](https://github.com/sreecharan-desu/hrms-backend/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

FastAPI service for HR operations: authentication, employees, departments, attendance, leave, documents, recruitment, performance, notifications, audit logs, and reports.

Production API: https://hrms-backend-silk.vercel.app  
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

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Postgres 15+, Redis 7+. MinIO or S3 is needed for document upload.

```bash
cp .env.example .env
# set DATABASE_URL, JWT_SECRET_KEY, and REDIS_URL
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --no-proxy-headers
```

The API listens on http://localhost:8000. Interactive docs: http://localhost:8000/docs.

Docker:

```bash
docker compose up -d
# optional local Postgres on 5433
docker compose --profile test up -d postgres-test
```

### Environment

Copy `.env.example` and fill in real values. Important settings:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Async SQLAlchemy URL (`postgresql+asyncpg://...`) |
| `DATABASE_URL_UNPOOLED` | Direct URL used by Alembic |
| `REDIS_URL` | Cache, login lockout, OTP attempt limits |
| `JWT_SECRET_KEY` | HS256 secret, at least 32 bytes |
| `CORS_ORIGINS` | Allowed browser origins |
| `TRUSTED_PROXIES` | TCP peers allowed to supply `X-Forwarded-For`. Empty means lockout uses the direct peer |
| `STORAGE_*` | Bucket and credentials for presigned URLs |
| `SMTP_*` | Outbound mail for password reset |
| `INTERNAL_API_TOKEN` | Header for `/internal/ready` and cache clear |
| `CRON_SECRET` | Bearer or `X-Cron-Secret` for job drain |
| `DOCS_ENABLED` | Force-enable OpenAPI in production |

`scripts/seed.py` refuses to run when `APP_ENV=production`. It creates roles, permissions, leave types, and a local admin from `DEV_ADMIN_EMAIL` / `DEV_ADMIN_PASSWORD`.

## Tests

```bash
pytest -q --cov=app --cov-report=term-missing
ruff check app tests
mypy app
```

API tests use in-memory SQLite. CI also starts Postgres and Redis, runs migrations, then the same pytest suite.

The live uvicorn lockout regression needs local Postgres and Redis. Set `POSTGRES_TEST_URL` to a local database; the test fails if that variable is missing or unreachable:

```bash
POSTGRES_TEST_URL=postgresql+asyncpg://USER:PASSWORD@localhost:5432/DBNAME \
  pytest -q tests/integration/test_uvicorn_lockout.py tests/unit/test_client_ip.py
```

Local load-test notes: [benchmarks/README.md](benchmarks/README.md).

## Deployment

- **Docker:** build the image from the included `Dockerfile` and run migrations before serving traffic.
- **Vercel:** `api/index.py` exports the FastAPI app. `vercel.json` rewrites all paths to that function and schedules a daily drain of `/internal/jobs/drain`. Set the production environment variables in the Vercel project, including `CRON_SECRET`.
- Run `alembic upgrade head` against the target database before a release that includes schema changes.

## License

MIT — see [LICENSE](LICENSE).

Maintained by [SreeCharan Desu](https://www.sreecharandesu.in).
