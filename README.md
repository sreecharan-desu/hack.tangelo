# Tangelo

Tangelo is an HR API for authentication, employees, departments, attendance, leave, documents, recruitment, performance, and reports.

The service runs locally with Uvicorn, or on Vercel as a Python function. Interactive docs are served at `/docs` when documentation is enabled.

Production deployment: [https://hrms-backend-silk.vercel.app](https://hrms-backend-silk.vercel.app)

`/docs` is the API reference: [https://hrms-backend-silk.vercel.app/docs](https://hrms-backend-silk.vercel.app/docs).

Until this change is deployed to production, `GET /` on that host returns `404` `{"detail":"Not Found"}`. After the production deploy, `/` is the status page.

Verified preview for this branch: [https://hrms-backend-git-cursor-vercel-5f7623-sreecharan-desus-projects.vercel.app](https://hrms-backend-git-cursor-vercel-5f7623-sreecharan-desus-projects.vercel.app). A checked deployment of this branch is [https://hrms-backend-j26kke57d-sreecharan-desus-projects.vercel.app](https://hrms-backend-j26kke57d-sreecharan-desus-projects.vercel.app). Both preview URLs require Vercel Authentication. On that preview, `/` returns the Tangelo status page and `/docs` returns the Swagger UI.

## Requirements

- Python 3.12 or later
- [uv](https://docs.astral.sh/uv/)
- Postgres 15 or later
- Redis 7, optional locally and on Vercel

Document upload also needs MinIO or another S3-compatible store.

## Run locally

```bash
git clone https://github.com/sreecharan-desu/hack.tangelo.git
cd hack.tangelo
cp .env.example .env
```

Set `JWT_SECRET_KEY` in `.env` to a random string of at least 32 bytes. Create a local database, then:

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
export DATABASE_URL=postgresql+asyncpg://tangelo:tangelo@localhost:5432/tangelo
export DATABASE_URL_UNPOOLED="$DATABASE_URL"
alembic upgrade head
python scripts/seed.py
uvicorn app.main:app --reload --no-proxy-headers
```

Alembic reads `DATABASE_URL` from the shell, not from `.env`. Do not `source .env`.

The API listens on [http://localhost:8000](http://localhost:8000). The status page is at `/`. Docs are at [http://localhost:8000/docs](http://localhost:8000/docs). The seed creates `admin@example.com` with the password in `DEV_ADMIN_PASSWORD`.

Redis and MinIO:

```bash
docker compose up -d redis minio
```

Anyone with `admin.manage` can assign roles, including `HR_ADMIN`, through `PUT /api/v1/users/{id}/roles`.

Client contract: [docs/FRONTEND.md](docs/FRONTEND.md).  
Vercel settings: [docs/DEPLOY.md](docs/DEPLOY.md).

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes, at runtime | Async Postgres URL. On Vercel, use the Neon pooled host (`-pooler`). |
| `DATABASE_URL_UNPOOLED` | For migrations | Direct Postgres URL used by Alembic. |
| `JWT_SECRET_KEY` | Yes, at runtime | HS256 secret, at least 32 bytes. |
| `REDIS_URL` | No | Cache, OTP helpers, and login lockout. Leave empty to run without Redis. |
| `APP_ENV` | Recommended | `development`, `staging`, or `production`. |
| `DOCS_ENABLED` | No | Set `true` to keep `/docs` available when `APP_ENV=production`. |
| `CORS_ORIGINS` | For browser clients | JSON array or comma-separated origins. |
| `CRON_SECRET` | For the drain cron | Shared secret for `/internal/jobs/drain`. |
| `INTERNAL_API_TOKEN` | For internal probes | Token for `/internal/ready` and cache administration. |
| `STORAGE_*` | For uploads | S3-compatible bucket, region, and credentials. |
| `SMTP_*` | For email | Outbound mail. Empty `SMTP_HOST` logs messages instead of sending. |

If `DATABASE_URL` or `JWT_SECRET_KEY` is missing, the process still starts. `/`, `/health`, and `/docs` remain available. Other routes return `503` with code `CONFIGURATION_ERROR`.

## Deploy on Vercel

1. Import `sreecharan-desu/hack.tangelo`.
2. Leave the framework preset as Other. The Python entrypoint is `api/index.py`. Install dependencies from `uv.lock` and `pyproject.toml`. Do not add `requirements.txt`.
3. Set the environment variables listed in [docs/DEPLOY.md](docs/DEPLOY.md). Do not commit secrets.
4. Run Alembic against `DATABASE_URL_UNPOOLED` before the first production request.
5. After deploy, open `/` for the status page and `/docs` for the API reference.

On Vercel the SQLAlchemy engine uses `NullPool` so each instance does not hold a private connection pool. Redis is optional: cache and OTP helpers fall back to Postgres. Login lockout is skipped when `REDIS_URL` is empty, and fails closed when `REDIS_URL` is set but Redis cannot be reached.

`.neon` stores Neon organisation and project identifiers only. It does not contain credentials.

## Layout

```
app/        API, domain, and database models
api/        Vercel entrypoint
alembic/    migrations
tests/      unit and integration tests
scripts/    local seed
docs/       client notes and deployment
```

## Test

```bash
ruff check app tests
mypy app
pytest -q
```

## License

[MIT](LICENSE)
