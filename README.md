# Tangelo

Tangelo is an HR API for employees, attendance, leave, documents, recruitment, and reports. This is a college project.

## Run

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), Postgres, and Redis. Use a local database.

```bash
git clone https://github.com/sreecharan-desu/tangelo.git
cd tangelo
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

The API listens on [http://localhost:8000](http://localhost:8000). Docs are at [http://localhost:8000/docs](http://localhost:8000/docs). The seed creates `admin@example.com` with the password in `DEV_ADMIN_PASSWORD`.

Redis and MinIO:

```bash
docker compose up -d redis minio
```

Anyone with `admin.manage` can assign roles, including `HR_ADMIN`, through `PUT /api/v1/users/{id}/roles`.

Client contract: [docs/FRONTEND.md](docs/FRONTEND.md).

## Layout

```
app/        API, domain, and database models
alembic/    migrations
tests/      unit and integration tests
scripts/    local seed
docs/       client notes
```

## Test

```bash
ruff check app tests
mypy app
pytest -q
```

## License

[MIT](LICENSE)
