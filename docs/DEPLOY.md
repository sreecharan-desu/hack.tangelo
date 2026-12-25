# Deploy Tangelo on Vercel

This guide covers the Vercel project settings and environment variables required to run the API.

## Project settings

| Setting | Value |
|---|---|
| Framework Preset | Other |
| Root Directory | repository root |
| Install Command | default (Vercel detects `uv.lock` and `pyproject.toml`) |
| Dependency files | `uv.lock` and `pyproject.toml` only. Do not add `requirements.txt`. |
| Build Command | default |
| Output Directory | leave empty |
| Python version | 3.12, from `.python-version` |
| Function entrypoint | `api/index.py`, re-exported as `app` |

`vercel.json` rewrites every path to the Python function and schedules `GET /internal/jobs/drain` once a day. Vercel sends `Authorization: Bearer $CRON_SECRET` on cron requests when `CRON_SECRET` is set. The `api/index.py` function may run for 60 seconds.

Do not add a second rewrite that bypasses `api/index.py`. Do not commit `.env` or database passwords.

Install from `uv.lock` and `pyproject.toml`. `api/index.py` must import `app` at module top level. Vercel does not treat a name defined only inside `try` as a function handler, and `vercel.json` then fails with `unused_function` for `api/index.py`.

## Required environment variables

Set these on the Vercel project for Production, Preview, and Development as needed.

| Variable | Notes |
|---|---|
| `DATABASE_URL` | Neon pooled connection string. The hostname should contain `-pooler`. `postgresql://` and `postgres://` schemes are accepted and rewritten for asyncpg. |
| `JWT_SECRET_KEY` | Random secret of at least 32 bytes. |
| `APP_ENV` | Use `production` on the production deployment. |
| `DOCS_ENABLED` | Set `true` if `/docs` should stay public in production. |
| `CORS_ORIGINS` | Browser origins that may call the API, for example `["https://portal.example.com"]`. |
| `CRON_SECRET` | Required for the scheduled job drain. |
| `INTERNAL_API_TOKEN` | Required for `/internal/ready`. |

## Optional environment variables

| Variable | Notes |
|---|---|
| `DATABASE_URL_UNPOOLED` | Direct Neon URL for Alembic. Runtime traffic should use the pooled `DATABASE_URL`. |
| `REDIS_URL` | Upstash or another Redis URL. Optional. Without it, permission cache and OTP helpers use Postgres, and login lockout is skipped. |
| `STORAGE_BUCKET`, `STORAGE_REGION`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`, `STORAGE_ENDPOINT` | Needed for document upload. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` | Needed to send password-reset mail. |
| `TRUSTED_PROXIES` | Leave empty unless you terminate TLS on a proxy whose address you control. |
| `APP_NAME`, `APP_VERSION`, `APP_TIMEZONE` | Defaults are `Tangelo`, `0.1.0`, and `Asia/Kolkata`. |

Vercel's Neon integration may also inject `POSTGRES_URL` and related names. This API reads `DATABASE_URL` and `DATABASE_URL_UNPOOLED`. Map the pooled URL to `DATABASE_URL` if the integration uses a different name.

## Database

1. Create a Neon database, or connect an existing one.
2. Copy the pooled URL into `DATABASE_URL`.
3. Copy the direct URL into `DATABASE_URL_UNPOOLED`.
4. From a trusted machine, export the unpooled URL and run `alembic upgrade head`.
5. Seed roles only in a non-production environment. `scripts/seed.py` refuses to run when `APP_ENV=production`.

The runtime engine uses `NullPool` on Vercel and whenever the host is a Neon pooler. That keeps each serverless instance from opening a private QueuePool, and leaves connection multiplexing to PgBouncer. Prepared-statement caching is disabled for the same reason.

## Redis

Redis is optional. The function starts without `REDIS_URL`. Set it in production if you want login lockout, a shared permission cache, and Redis-backed OTP attempt counters.

When `REDIS_URL` is set and Redis is unreachable, login returns `503` rather than skipping lockout.

## Missing configuration

A missing `DATABASE_URL` or `JWT_SECRET_KEY` does not fail the Vercel build. After deploy:

- `GET /` returns the status page and lists the missing settings
- `GET /health` reports `unconfigured`
- other routes return HTTP 503 with `CONFIGURATION_ERROR`

## Neon identifiers

`.neon` contains the Neon organisation id, project id, and branch name. Those values identify the linked project. They are not passwords. Database credentials belong in Vercel environment variables, never in the repository.

## After deploy

- Status page: `/` after this change is in production. Until then, production `GET /` returns `404`.
- Liveness: `/health` after this change is in production.
- API reference, when enabled: `/docs`
- API: `/api/v1`

Production URL: [https://hrms-backend-silk.vercel.app](https://hrms-backend-silk.vercel.app). `/docs` is the API reference.

Verified preview: [https://hrms-backend-git-cursor-vercel-5f7623-sreecharan-desus-projects.vercel.app](https://hrms-backend-git-cursor-vercel-5f7623-sreecharan-desus-projects.vercel.app). Checked deployment: [https://hrms-backend-j26kke57d-sreecharan-desus-projects.vercel.app](https://hrms-backend-j26kke57d-sreecharan-desus-projects.vercel.app). Preview URLs require Vercel Authentication.
