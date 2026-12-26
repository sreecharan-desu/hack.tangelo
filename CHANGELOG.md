# Changelog

All notable changes to this project are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security
- Login lockout and the reset-code attempt limit now apply without Redis, counted in the database. Both were previously off when `REDIS_URL` was empty.

### Fixed
- SMTP delivery and password hashing no longer block the event loop.

### Added
- Status page at `/` and a public `/health` route.
- Deployment notes for Vercel environment variables and project settings.
- Contributor guide, security policy, code of conduct, and this changelog for the public repository.
- README steps for a local run with Postgres and Redis, without production secrets.

### Changed
- README clone URL and repository links now point at `sreecharan-desu/hack.tangelo`.
- `.env.example` defaults to a local Postgres URL instead of a hosted database host.
- Redis is optional. Login lockout is skipped when `REDIS_URL` is empty.
- On Vercel, and when using a Neon pooler host, the database engine uses `NullPool`.
- A missing `DATABASE_URL` or `JWT_SECRET_KEY` returns a configuration response instead of crashing startup.

### Fixed
- `GET /` returns the status page instead of `404`.
- Vercel preview builds install from `uv.lock` and keep `api/index.py` as the Python function.
- `api/index.py` assigns `app` at module top level so Vercel registers the Python function.
- A short `JWT_SECRET_KEY` no longer crashes settings import. Routes that need a usable secret still return `CONFIGURATION_ERROR`.
- Refresh-token rotation, password-reset consume, login lockout peer handling, leave-balance reservation, and document upload confirmation are atomic. See the auth hardening merge on `main`.

## [0.1.0] - 2026-12-22

First public tree of the HR API.

### Added
- FastAPI service for authentication, employees, departments, attendance, leave, documents, recruitment, performance, notifications, audit logs, and reports.
- Argon2 passwords, HS256 access tokens, and rotating refresh tokens.
- Role permissions plus resource checks for self, manager, and HR callers.
- Async SQLAlchemy 2, Alembic migrations, Postgres, Redis cache and login lockout, and presigned S3-compatible uploads.
- Local seed script that refuses to run when `APP_ENV=production`.
- Docker image, Compose file for Redis and MinIO, and a Vercel Python entrypoint.
- Pytest suite, ruff, mypy, and GitHub Actions CI with coverage.

### Fixed
- Cron job drain accepts GET as well as POST.
- Password reset flow is stricter about unused tokens and OTP checks.
- Authorization and self-service routes reject callers who should not see another person's records.

### Security
- `PUT /api/v1/users/{id}/roles` still lets any caller with `admin.manage` assign `HR_ADMIN`. That grant policy is unchanged.

[Unreleased]: https://github.com/sreecharan-desu/hack.tangelo/compare/main...HEAD
[0.1.0]: https://github.com/sreecharan-desu/hack.tangelo/commit/5b26ccbd04961e4930c9118bcffbf65f71566283
