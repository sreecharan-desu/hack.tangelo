# Changelog

All notable changes to this project are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Contributor guide, security policy, code of conduct, and this changelog for the public repository.
- README steps for a local run with Postgres and Redis, without production secrets.

### Changed
- README and CI badge now point at `sreecharan-desu/tangelo`.
- `.env.example` defaults to a local Postgres URL instead of a hosted database host.

### Fixed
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

[Unreleased]: https://github.com/sreecharan-desu/tangelo/compare/main...HEAD
[0.1.0]: https://github.com/sreecharan-desu/tangelo/commit/5b26ccbd04961e4930c9118bcffbf65f71566283
