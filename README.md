# IIA Uganda Management System

Membership, billing, events, check-in and CPD for the Institute of Internal Auditors Uganda.

- **Requirements:** [docs/01-requirements-analysis.md](docs/01-requirements-analysis.md)
- **Architecture & roadmap:** [docs/02-architecture-and-roadmap.md](docs/02-architecture-and-roadmap.md)
- **Deployment (Railway + Vercel):** [docs/03-deployment.md](docs/03-deployment.md)

## Stack

| | |
|---|---|
| `apps/api` | Python · FastAPI · SQLAlchemy 2 · Pydantic v2 · Alembic · PostgreSQL |
| `apps/web` | Next.js (App Router) · TypeScript · Tailwind CSS |
| Hosting | Railway (API + Postgres) · Vercel (web) |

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

## Billing model (Phase 2)

- **Fee catalog:** every chargeable item has one current price. New items, price changes and new membership categories only take effect after a second person approves them.
- **Invoices:** draft, then issued (gap-free number such as `INV-2026-000001`, PDF emailed), then part-paid or paid. Catalog prices can't be overridden; donations take any amount. Voiding needs approval and is blocked while payments exist.
- **Payments:** a recorded payment can be split across several invoices. It counts only once Finance confirms it, and confirming issues a numbered receipt (PDF emailed). Optionally, the person confirming must differ from the one who recorded it. Money not allocated stays as credit to apply later. Reversals need approval. A transaction ID can't be recorded twice.
- **Statements:** import MTN, Airtel or bank CSVs. Column suggestions are automatic. Re-imports skip transactions already seen. Known transaction IDs match automatically, and invoice numbers quoted in the narration are suggested.
- **Membership year:** configurable start month (June by default, so June–May).

## Members (Phase 3)

- **Members and organisations** are separate from staff logins. The IIA Global member ID is entered by staff and never generated here.
- **Membership periods:** one per membership year (June–May). A period is paid by its invoice (automatically once Finance confirms payment), by import, or by an approved manual record for years paid outside the system.
- **Standing is derived, never stored:** `paid_through` plus today's date plus settings give Active, Grace, Not in good standing, or Lapsed (more than N years, so the reactivation fee applies). Suspended, Resigned and Deceased are set by staff.
- **Bill membership year:** creates the invoice for the year due, with the joining fee for first-time members and the reactivation fee when lapsed, optionally billed to the employer. Paying it makes the member Active; a reversal or void undoes it.
- **Import:** a CSV with column matching, a dry-run report, then commit. Members are matched by IIA Global ID, then email, so re-importing updates them. "Paid until" accepts a date or a year label such as `2025/26`.

## Events (Phase 4)

- **Events:** draft, then published (public, or unlisted for invitation-only), then registration closed, or cancelled. Each event has its programme sessions, speakers, sponsors and ticket types. Dates are entered and shown in Kampala time.
- **Ticket types:** each has an audience (member, non-member, student, anyone, or complimentary for staff only), a price, an optional capacity and a sales window (early-bird). Once a ticket has sold, its price and audience are locked.
- **Member prices:** only for members in good standing, matched by email or IIA Global ID. A public "check membership" call answers yes or no and reveals nothing else.
- **Registration:** a booking covers one or more attendees, each with their own ticket code, and can be billed to an organisation (with LPO number). Paid bookings get an issued invoice and are held as "awaiting payment"; confirming the payment confirms the booking, and voiding the invoice cancels it. Free bookings are confirmed at once. Capacity is checked with the event row locked.
- **Public pages:** `/events`, `/events/<slug>` and `/events/<slug>/register`. The JSON feed for the IIA website is at `/api/v1/public/events`. The online meeting link is never public.
