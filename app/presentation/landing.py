"""HTML status page for the API root."""

from __future__ import annotations

from html import escape

from app.core.config import Settings


def render_landing_page(settings: Settings) -> str:
    """Return a self-contained status page for browsers."""
    missing = settings.missing_runtime_settings()
    configured = not missing
    docs_href = "/docs" if settings.docs_enabled else ""
    status_label = "Ready" if configured else "Configuration required"
    status_detail = (
        "The API is configured and accepting requests."
        if configured
        else "Set the missing environment variables, then redeploy."
    )
    missing_items = "".join(f"<li><code>{escape(name)}</code></li>" for name in missing)
    missing_block = (
        f"<p class='note'>Missing settings</p><ul>{missing_items}</ul>" if missing else ""
    )
    docs_link = f'<a class="button" href="{docs_href}">Open API docs</a>' if docs_href else ""
    health_class = "button primary" if not docs_href else "button"
    redis_label = "Configured" if settings.redis_configured else "Optional, not set"
    database_label = "Configured" if settings.database_configured else "Missing"
    jwt_label = "Configured" if settings.jwt_configured else "Missing"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(settings.APP_NAME)} · HR API</title>
  <style>
    :root {{
      color-scheme: light;
      --ink: #122033;
      --muted: #5b6775;
      --line: #d7dee6;
      --paper: #f6f4ef;
      --card: #ffffff;
      --navy: #0b2a47;
      --ok: #1f6b4a;
      --warn: #8a4b12;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Iowan Old Style", "Palatino Linotype", Palatino, "Times New Roman", serif;
      background: var(--paper);
      color: var(--ink);
    }}
    main {{
      max-width: 42rem;
      margin: 0 auto;
      padding: 4.5rem 1.5rem 3rem;
    }}
    .kicker {{
      margin: 0 0 0.75rem;
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.75rem;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--muted);
    }}
    h1 {{
      margin: 0 0 0.75rem;
      font-size: 2.4rem;
      font-weight: 600;
      letter-spacing: -0.03em;
      color: var(--navy);
    }}
    .lede {{
      margin: 0 0 2rem;
      font-size: 1.125rem;
      line-height: 1.55;
      color: var(--muted);
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--line);
      padding: 1.25rem 1.35rem;
      margin-bottom: 1.25rem;
    }}
    .status {{
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.8rem;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: {"var(--ok)" if configured else "var(--warn)"};
      margin: 0 0 0.4rem;
    }}
    .card h2 {{
      margin: 0 0 0.35rem;
      font-size: 1.2rem;
      font-weight: 600;
    }}
    .card p, .card li {{
      margin: 0;
      line-height: 1.5;
      color: var(--muted);
    }}
    dl {{
      display: grid;
      grid-template-columns: 8.5rem 1fr;
      gap: 0.55rem 1rem;
      margin: 0;
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.95rem;
    }}
    dt {{ color: var(--muted); }}
    dd {{ margin: 0; }}
    .note {{
      margin: 1rem 0 0.4rem !important;
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.85rem;
    }}
    ul {{ margin: 0; padding-left: 1.1rem; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.85em;
    }}
    .actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem;
      margin-top: 1.5rem;
    }}
    a.button {{
      display: inline-block;
      padding: 0.65rem 0.95rem;
      border: 1px solid var(--navy);
      color: var(--navy);
      text-decoration: none;
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.92rem;
    }}
    a.button.primary {{
      background: var(--navy);
      color: #fff;
    }}
    footer {{
      margin-top: 2.5rem;
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 0.85rem;
      color: var(--muted);
    }}
  </style>
</head>
<body>
  <main>
    <p class="kicker">Human resources API</p>
    <h1>{escape(settings.APP_NAME)}</h1>
    <p class="lede">
      Tangelo is the HTTP API for employee records, attendance, leave,
      documents, recruitment, and reporting.
    </p>
    <section class="card">
      <p class="status">{escape(status_label)}</p>
      <h2>Service status</h2>
      <p>{escape(status_detail)}</p>
      {missing_block}
    </section>
    <section class="card">
      <h2>Configuration</h2>
      <dl>
        <dt>Database</dt><dd>{escape(database_label)}</dd>
        <dt>JWT secret</dt><dd>{escape(jwt_label)}</dd>
        <dt>Redis</dt><dd>{escape(redis_label)}</dd>
        <dt>API version</dt><dd>{escape(settings.APP_VERSION)}</dd>
      </dl>
    </section>
    <div class="actions">
      {docs_link}
      <a class="{health_class}" href="/health">Health check</a>
      <a class="button" href="/redoc">ReDoc</a>
    </div>
    <footer>
      Business routes live under <code>/api/v1</code>. JSON clients can request
      this page with <code>Accept: application/json</code>.
    </footer>
  </main>
</body>
</html>
"""
