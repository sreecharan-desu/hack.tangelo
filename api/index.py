"""Vercel Python entrypoint re-exporting the FastAPI application.

Vercel detects a Python function only when ``app`` is assigned at module
top level. Keep that assignment unconditional. Application import no longer
depends on DATABASE_URL or JWT_SECRET_KEY being set.
"""

from app.main import app

__all__ = ["app"]
