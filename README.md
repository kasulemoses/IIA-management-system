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

Run the web app in another terminal:

```bash
make web
```

- Web: http://localhost:3000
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
