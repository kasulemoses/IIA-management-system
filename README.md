# IIA Uganda Management System

Membership, billing, events, check-in and CPD for the Institute of Internal Auditors Uganda.

- **Requirements:** [docs/01-requirements-analysis.md](docs/01-requirements-analysis.md)
- **Architecture & roadmap:** [docs/02-architecture-and-roadmap.md](docs/02-architecture-and-roadmap.md)

## Stack

| | |
|---|---|
| `apps/api` | Python · FastAPI · SQLAlchemy 2 · Pydantic v2 · Alembic · PostgreSQL |
| `apps/web` | Next.js (App Router) · TypeScript · Tailwind CSS |
| Hosting | Vercel (web) · Neon (Postgres) · API host TBD (see roadmap §5) |

## Prerequisites

- Python 3.12+
- Node 22+ (see `apps/web/.nvmrc`)
- PostgreSQL 16+, either a local install (Postgres.app, Homebrew) or `docker compose up -d`

## Getting started

```bash
make setup
```

Create the databases (skip this if you use docker compose, which creates both):

```bash
createdb iia_dev && createdb iia_test
```

Check `apps/api/.env` points at your database. Then:

```bash
make migrate
```

```bash
make api
```

Create the first administrator (once per environment). It prints a link to set their password:

```bash
cd apps/api && .venv/bin/python -m app.cli create-admin --email you@example.org --name "Your Name"
```

Run the web app in another terminal:

```bash
make web
```

- Web: http://localhost:3000 (staff area at `/staff`)
- API docs: http://localhost:8000/api/v1/docs

The web app proxies `/api/v1/*` to the API (`API_URL` in `apps/web/.env.local`), so the browser only ever talks to one origin.

## Everyday commands

| Command | What it does |
|---|---|
| `make check` | Lint, type-check and test everything (what CI runs) |
| `make test` | Backend and frontend tests |
| `make migration m="add members"` | Autogenerate an Alembic migration |
| `make migrate` | Apply migrations |

## Conventions

- **Backend modules** live in `apps/api/app/modules/<name>/` with `models.py`, `schemas.py`, `service.py` and `router.py`. Register new models in `app/models.py`.
- **Errors:** services raise `AppError` subclasses (`NotFoundError`, `ConflictError`, ...). Every error response has the shape `{"error": {"code", "message", "details", "request_id"}}`.
- **Tests** run against a real Postgres. Each test runs in a transaction that is rolled back.
- **Frontend API calls** go through `apiFetch` in `src/lib/api/client.ts`, which throws a typed `ApiError`.

## Security model (Phase 1)

- **Sessions:** opaque random tokens in an `HttpOnly`, `SameSite=Lax` cookie. Only a SHA-256 hash is stored. Sessions have absolute and idle timeouts.
- **CSRF:** every request that changes data must send `X-Requested-With`. `apiFetch` adds it automatically.
- **Passwords:** Argon2id hashing, a 12-character minimum, and lockout after repeated failures. Reset and invitation links are single-use and expire.
- **Two-step verification:** authenticator-app (TOTP) codes are required for all staff. Codes can't be replayed, and staff get 10 single-use recovery codes. Secrets are encrypted with `SECRET_KEY`.
- **Roles:** permissions are defined in code (`app/core/permissions.py`). A grant can have an end date (*delegation*) and then expires automatically.
- **Maker-checker:** granting System administrator, Management or Finance officer creates an approval request. Nobody can approve their own request, or one that affects their own account.
- **Activity log:** every security-relevant action is recorded with the actor, IP address and request ID. The database rejects updates and deletes on that table.
