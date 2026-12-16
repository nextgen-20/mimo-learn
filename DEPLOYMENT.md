# Mimo deployment

Mimo is a Vite frontend plus a stateful Python API. Deploying only the frontend is
not a working Mimo deployment: the API, persistent database, curriculum metadata,
and server-side AI provider configuration are also required.

## Frontend (Vercel)

- Connect `nextgen-20/mimo-learn`.
- Keep the project root at the repository root.
- The root `vercel.json` builds `frontend/` and publishes `frontend/dist/`.
- Set `VITE_API_BASE_URL` to the public HTTPS origin of the backend, with no
  trailing slash. For example: `https://api.example.com`.
- Redeploy after changing build-time environment variables.

## Backend

Run:

```sh
python -m mimo_curriculum.server
```

The server reads `HOST` and `PORT` from the hosting platform. Set:

- `HOST=0.0.0.0`
- `MIMO_DB_PATH` to a durable, writable database path.
- `MIMO_REQUIRE_AUTH=1` so public visitors cannot use the local development
  student fallback.
- `MIMO_CORS_ORIGINS` to a comma-separated allowlist containing the exact
  production frontend origin(s), such as `https://your-mimo.vercel.app`.
- `MIMO_COOKIE_SAMESITE=None` and `MIMO_COOKIE_SECURE=1` only when the
  frontend and API are on different sites and cross-site cookies are required.
  Prefer a same-site reverse proxy when the hosting setup supports one.

The API rejects browser requests with an Origin outside the configured allowlist.
Do not use wildcard origins with credentialed sessions.

## AI provider secrets

Configure these only in the backend host's secret/environment settings:

- `MIMO_LLM_BASE_URL`
- `MIMO_LLM_API_KEY`
- Optional: `MIMO_LLM_PRIMARY_MODEL`, `MIMO_LLM_LIGHTWEIGHT_MODEL`,
  `MIMO_LLM_FALLBACK_MODELS`

Never put provider keys in `VITE_*` variables, frontend source, GitHub, or
browser-visible configuration.

## Database and curriculum data: launch blocker

The SQLite database and curriculum manifest are intentionally excluded from Git.
A new deployment will run migrations but will not automatically contain the
16-level curriculum catalogue. Do not commit the private PW export, restricted
books, worksheets, transcripts, personal access code, or student records.

Before opening registration, provision a durable database and seed it with a
separately reviewed, permitted metadata-only catalogue (grade, subject, book,
chapter and approved external resource references). Keep PW-hosted protected
resources on PW's own site and let PW enforce its own access checks. Do not
download, proxy, cache, or redistribute protected material.

SQLite is suitable only for a single backend instance on a host with a durable
persistent disk and reliable backups. Do not run multiple backend instances
against one SQLite file. For horizontal scaling, migrate the data layer to a
managed PostgreSQL database before launch.

## Pre-launch verification

- `GET /api/health` responds successfully and reports the expected catalogue
  counts (not zero).
- `GET /api/grades` returns the expected grade list.
- Register, sign in, refresh, sign out, and sign in again.
- Verify profiles, lessons, conversations, and streaks survive a backend restart.
- Verify a disallowed Origin receives HTTP 403.
- Verify AI status and a real tutoring request using backend-only secrets.
- Verify classroom slides, whiteboard, 3D fallback, and voice behavior.
- Confirm no secrets, private exports, personal access codes, or student data are
  tracked by Git.

Do not announce the site as fully launched until these checks pass.
