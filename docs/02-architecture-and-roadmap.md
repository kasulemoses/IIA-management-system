# Architecture & Delivery Roadmap

Companion to [01-requirements-analysis.md](01-requirements-analysis.md).

## 1. Guiding principles

1. **One system of record.** Membership, billing, events and CPD share one identity, one ledger and one notification engine. This is the fix for the *"many small systems"* problem.
2. **Modular monolith.** There is one backend codebase split into modules with clear boundaries. It is simple to run for a 4-person staff and roughly 1,000 members, and it can later grow extra portals (training, student, jobs) without a rewrite.
3. **Configuration over code.** Categories, fees, membership year, grace periods, reminder schedules, ticket types and notification templates are data that staff edit.
4. **Money is immutable.** Issued invoices and confirmed payments are never edited, only corrected with adjustments. Everything is audited.
5. **Approvals and audit are built in from day one.** This covers maker-checker, time-bound delegated access and a full activity log.
6. **Portable deployment.** Docker for the API, standard Postgres, S3-compatible storage. There is no lock-in to one host.

## 2. Tech stack

| Layer | Choice |
|---|---|
| Frontend | Next.js (App Router) · TypeScript · Tailwind CSS · React Hook Form + Zod · TanStack Query (staff tables) |
| Backend | Python 3.12 · **FastAPI** · **SQLAlchemy 2.0** (typed ORM) · **Pydantic v2** · **Alembic** migrations · psycopg 3 |
| Database | PostgreSQL 16 (**Neon** in production, Docker locally) |
| Files | S3-compatible object storage (Cloudflare R2 / AWS S3 / Vercel Blob), with signed URLs |
| Auth | Server-side sessions in httpOnly cookies, Argon2id password hashing, TOTP MFA for staff |
| PDF | ReportLab (invoices, receipts, certificates, letters, cards). It is pure Python, so it is serverless-friendly |
| Email / SMS | Pluggable adapters: email via Resend/SMTP, SMS via **Afro SMS** |
| Payments | Gateway adapter interface, plus manual/offline payments and statement CSV reconciliation |
| Quality | ruff, mypy, pytest (real Postgres), ESLint, `tsc`, Playwright (later), GitHub Actions CI |

## 3. Repository layout

```
IIA-management-system/
├── apps/
│   ├── api/                      # FastAPI service
│   │   ├── app/
│   │   │   ├── core/             # config, db, security, permissions, errors, pagination
│   │   │   ├── modules/
│   │   │   │   ├── identity/     # users, sessions, MFA, roles, delegated grants
│   │   │   │   ├── audit/        # append-only activity log
│   │   │   │   ├── approvals/    # generic maker-checker requests
│   │   │   │   ├── settings/     # org settings, membership year, numbering
│   │   │   │   ├── members/      # people, profiles, memberships, status
│   │   │   │   ├── applications/ # application workflow & documents
│   │   │   │   ├── billing/      # catalog, invoices, payments, receipts, reconciliation
│   │   │   │   ├── events/       # events, sessions, ticket types, registrations
│   │   │   │   ├── checkin/      # tickets, scans, offline sync
│   │   │   │   ├── notifications/# templates, outbox, email/SMS/in-app
│   │   │   │   ├── cpd/          # CPD records, certificates
│   │   │   │   ├── files/        # uploads, storage
│   │   │   │   ├── reports/      # dashboards & exports
│   │   │   │   └── integrations/ # ERP, IIA Global export, payment gateways
│   │   │   └── main.py
│   │   ├── migrations/           # Alembic
│   │   └── tests/
│   └── web/                      # Next.js app
│       └── src/app/
│           ├── (public)/         # website-facing: events, verification, apply
│           ├── (portal)/         # member / applicant portal
│           ├── (staff)/          # staff back-office
│           └── checkin/          # offline-capable scanner (PWA)
├── docs/
├── docker-compose.yml            # local Postgres (+ Mailpit)
└── .github/workflows/
```

Each backend module follows the same pattern: `models.py` (SQLAlchemy), `schemas.py` (Pydantic), `service.py` (business rules, transactions), `router.py` (HTTP) and `permissions.py`. Modules talk to each other through services, never through each other's tables.

## 4. Core domain model (first cut)

```mermaid
erDiagram
    USER ||--o| PERSON : "logs in as"
    USER ||--o{ ROLE_GRANT : has
    ROLE ||--o{ ROLE_GRANT : ""
    ORGANISATION ||--o{ PERSON : employs
    PERSON ||--o{ MEMBERSHIP_PERIOD : holds
    MEMBERSHIP_CATEGORY ||--o{ MEMBERSHIP_PERIOD : ""
    PERSON ||--o{ APPLICATION : submits
    APPLICATION ||--o{ DOCUMENT : attaches
    INVOICE ||--o{ INVOICE_LINE : contains
    CATALOG_ITEM ||--o{ INVOICE_LINE : prices
    PAYMENT ||--o{ ALLOCATION : "allocated via"
    INVOICE ||--o{ ALLOCATION : "settled by"
    PAYMENT ||--o| RECEIPT : produces
    EVENT ||--o{ SESSION : has
    EVENT ||--o{ TICKET_TYPE : offers
    REGISTRATION ||--o{ TICKET : contains
    TICKET ||--o{ CHECKIN_SCAN : scanned
    PERSON ||--o{ CPD_RECORD : earns
```

Key decisions:
- **Person and User are separate.** A person can be a member, an event attendee who never logs in, or a staff user. Migrated members exist before they ever log in.
- **Membership periods** cover the **June–May** year. Status (Active, Grace, Not in Good Standing, Suspended, Resigned, Lapsed > 2 years) is **derived** from periods, payments and dates, so it is never stale.
- **IIA Global member ID** is a staff-entered field. The system never generates it.
- An **invoice can carry many lines**: renewal plus a conference ticket, or 10 employees under one organisation. **Payments are allocated** to invoices, so partial, over-, under- and third-party payments all work.
- **Tickets carry a random, unguessable code** (10 characters, about 50 bits) in a QR code that holds the ticket's web address (`/t/{code}`). Only paid (confirmed) tickets show a QR code; tickets are emailed with a PDF when a booking is confirmed.
- **Check-in is offline-first.** A desk downloads the event's attendee list, decides each scan on the device and queues it in local storage; a service worker lets the page reopen without a connection. Scans are idempotent (each has a device-generated UUID), so desks can sync safely. The server re-decides every scan, locks the attendee row and has a unique index on (attendee, day, session), so two desks can't both admit one ticket. Unpaid tickets are turned away unless an events manager overrides, which is logged.
- **Reports are built once and rendered three ways.** Each report (`app/modules/reports`) is a title, a period, headline figures and tables; the same object is shown on screen (JSON), written to Excel (one sheet per table, openpyxl) or printed to landscape PDF (ReportLab), so the three never disagree. Periods are Kampala calendar dates. Membership standing is derived as of today, so membership reports show standing now, plus who joined, renewed or left good standing in the period. Income by type splits each confirmed payment over the invoice lines it paid, in proportion to their totals; money not yet matched to an invoice is shown on its own. Money columns and finance figures appear only for staff with `reports.finance`, and the member register needs `members.read`. Every download is recorded in the activity log.
- **Every email and SMS goes through an outbox.** Sending code writes an `outbound_messages` row in the same transaction as the action that caused it (so a rolled-back action sends nothing, and a provider outage loses nothing). A background thread in the API process sends due rows one at a time with `SELECT … FOR UPDATE SKIP LOCKED`, retries failures with growing gaps, and marks them failed after the last try. The same thread runs the daily reminder jobs once a day; `job_runs` (unique job + date) stops two servers running them twice and `sent_reminders` (unique kind + subject + occasion) stops anyone getting the same reminder twice. Email transport is pluggable (SMTP, console); SMS is pluggable and log-only until Afro SMS is connected. Reminder wording is stored in `message_templates`; without a row the built-in default is used. Emails carrying sign-in or password links are flagged `sensitive` and staff never see their text.
- **Member portal logins are separate from staff logins.** A member's login is a `users` row of type `member`, linked from `members.user_id`, and always uses the member record's email. Members activate it themselves from the sign-in page (an emailed link, only for an email already on a member record) or staff send the link. Staff routes refuse member logins, and portal routes refuse staff. Members change their contact details directly; changes to name, email, date of birth or ID go to a membership officer for approval. The portal shows invoices billed to the member's record or sent to their email, and only receipts for payments that covered nothing but their own invoices (a company's group payment is left out because its receipt names other people). Portal notices are in-portal only; email/SMS announcements go through Announcements, which management approves.
- **Applications need no account.** An applicant starts with name, email and category and gets a secret link by email (only its hash is stored). The browser keeps it and sends it as a header, so it never appears in page URLs. One open application per email; asking again emails a fresh link and the old one stops working. On first submission the category's joining fee is invoiced as the application fee and the 7-day target starts. Reviewers (membership officers) tick a checklist and can return the application for correction (new link emailed); approvers (management) approve or reject. Approval needs the checklist done and the fee paid, then creates the member, invoices the first subscription (no second joining fee) and sends the portal activation link. A matching existing member (same email or old IIA ID) is flagged and blocks approval, because former members are reactivated, not re-admitted. "Download new and mark as sent" exports approved applicants for IIA Global in one step; staff then enter the IIA Global ID. The CSV columns are a placeholder until IIA Global's upload template is known (open question 13).
- **Uploaded files live in Postgres** (`stored_files`), checked by their content (PDF, PNG, JPEG), 5 MB each. At IIA Uganda's size this needs no extra service and the database backups include them. Only `files/service.py` reads or writes the bytes, so moving to S3/R2 later is a change to one module.
- **Renewals reuse the single membership-billing path.** "Bill a membership year" (staff) and "Renew" (member portal) both call the same function as billing one member, so the reactivation fee for members lapsed over 2 years and the June–May year are handled in one place. Bulk billing runs in batches of 100 so each request stays short, and skips members already billed or paid for that year. Members can renew early for the next year but not two years ahead.
- **Reminders run from a daily job** (`python -m app.cli renewal-reminders`, or "Send now" on the Renewals page). The schedule is a list of days in Settings (default 60, 30, 14, 7, 0 days before the paid-up date and 30 after). Each reminder is recorded, so running the job twice sends nothing new; a reminder missed by up to 6 days is still sent, older ones are skipped rather than sent late.
- **Cards and letters are checked through random codes.** The membership card PDF and each letter of good standing carry a QR code with a random 10-character code (not a record ID). The public check pages show only the name, membership number and current standing (requirements 7.6), or for a letter whether it is genuine and still current. Letters are issued once their fee (catalog item `LETTER-GOOD-STANDING`) is paid, or straight away if that item is free or inactive.
- **Members can suspend or resign themselves** in the portal (requirements 5.8, no refund). Staff are emailed and can reinstate them from the member record. The applicant's photo becomes the member's card photo on approval.
- **Outbox pattern.** Business actions write notification and integration jobs in the same DB transaction. A worker sends them, so nothing is lost if email or SMS is down.

## 5. Deployment

| Piece | Recommended | Notes |
|---|---|---|
| Web (Next.js) | **Vercel** | Natural fit |
| Database | **Neon** Postgres | Use the pooled connection string, SSL |
| API (FastAPI) | **Option A:** Vercel Python Functions · **Option B:** Render / Railway / Fly.io container | See below |
| Scheduled jobs | Vercel Cron (A) or a worker process (B) | Reminders, outbox, expiry status |
| Files | Cloudflare R2 or S3 | Vercel's filesystem is read-only |

**Option A (all on Vercel)** is possible: FastAPI runs as a Python serverless function. It has limits: cold starts, execution time limits, no always-on worker, and minute-level cron requires the Pro plan.
**Option B** runs the API as an always-on container next to a background worker. It suits the scheduled reminders, outbox and statement imports this system needs.

**Decision (Dec 2026):** the API and Postgres run on **Railway** (Dockerfile, pre-deploy migrations); the web app on Vercel. See [03-deployment.md](03-deployment.md). Serving the API under the same site (`/api` via Next.js rewrites, or `api.<domain>`) keeps session cookies first-party.

## 6. Delivery roadmap

The order follows the client's priorities (Section 16), but builds the shared foundations first: events need member pricing, which needs member records and billing.

| Phase | Scope | Main deliverables |
|---|---|---|
| **0. Foundation** | Monorepo, tooling, CI | FastAPI skeleton, DB/Alembic, settings, error model, Next.js shell + Tailwind design system, docker-compose, GitHub Actions |
| **1. Identity & governance** | Auth, RBAC, audit | Login, password reset, staff MFA, roles/permissions, **time-bound delegated grants**, **maker-checker approvals**, audit log, staff user admin |
| **2. Configuration & billing core** | Money engine | Org settings (TIN, logo, numbering), membership categories & fees, catalog, invoices (PDF), payments, allocations, **Finance confirmation → receipt**, offline payments, **MTN/Airtel/bank CSV reconciliation**, exception alerts |
| **3. Members & migration** | Member records | Person/organisation/membership periods, derived status, staff member management, **import from IIA Global / ERP / Hostalite exports** with validation report, account claim for migrated members |
| **4. Events & registration** | Priority 1 | Event builder (sessions, speakers, sponsors, agenda), ticket types (member/non-member/early-bird/free/complimentary/group), public event pages + **website embed**, registration, register-now-pay-later invoices, capacity/waitlist |
| **5. Tickets & check-in** | Priority 1 | QR tickets by email/portal, **offline-first PWA scanner**, multi-desk, search-and-check-in, per-day/session attendance, live counts, badges |
| **6. Member portal** | Priority 1 | Dashboard (status first), profile + approval-gated changes, payment history, invoices/receipts, tickets, notices, support requests |
| **7. Applications** | Priority 2 | Save-and-resume wizard, PDF uploads, declarations, invoice on application, staff email alert, reviewer checklist, return for correction, approve/reject, IIA Global ID entry, **IIA Global export**, 7-day SLA tracking |
| **8. Renewals & standing** | Priority 2 | Renewal invoices for the June–May year, reminder schedule, grace → Not in Good Standing, reactivation fee (>2 yrs), self-suspend/cancel, digital card + **public QR verification**, good-standing letters |
| **9. Notifications** | Cross-cutting | Template editor, email + **Afro SMS** + in-app, announcements with management approval, event reminder schedule, birthday emails |
| **10. Dashboards & reports** | Priority 1 (grows with each phase) | Staff dashboard, member/finance/event reports, monthly & per-event packs, Excel/PDF export |
| **11. CPD & certificates** | Priority 3 | CPD from paid attendance, external CPD submissions, targets & warnings, attendance certificates (paid attendees only) |
| **12. Integrations** | | Payment gateway / mobile money (USSD where offered), **EMiCros ERP sync**, IIA Global |
| **Later** | Future portals | Training & certification portal, student portal, job adverts, procurement, AFFIA 2029 |

Notifications (9) and reports (10) are started as infrastructure in Phases 1–2, and each later phase adds its own templates and reports.

### Open follow-ups

**Phase 9 (Notifications)**: live, with these left for later:

- [ ] **Email provider.** Choose one (Brevo recommended; Amazon SES for volume), add its SPF, DKIM and DMARC records to the IIA Uganda domain, then set `EMAIL_BACKEND=smtp` and the `SMTP_*` variables on Railway. Until then emails are only written to the server log ("Log only" under Messages).
- [ ] **From and reply-to addresses** (`EMAIL_FROM`, `EMAIL_REPLY_TO`).
- [ ] **Afro SMS adapter.** Needs Afro SMS's API documentation and keys, and a sender ID registered with the UCC. The outbox, phone formatting and SMS texts are ready; only the call to Afro SMS is missing. Until then SMS are recorded, not sent.
- [x] **Removed the Firebase (Firestore) email option.** Google is retiring Firebase Extensions (shutdown 31 March 2027); email goes through SMTP only.
- [ ] **Live check once email works:** a test email (inbox, not spam), and one announcement approved end to end by a second person.
- [x] **In-app notifications for members.** A bell in the member portal lists new invoices, payments received, certificates, CPD decisions, letters, profile-change decisions and support replies (`member_notifications`), plus a link to unread notices. Emails still go out as before.

**Phase 11 (CPD & certificates)**: built, with these left for later:

- [ ] **Yearly CPD target.** IIA Uganda to confirm the number of hours (requirements question 10). Until then the target is 0: hours are recorded, nobody is reminded.
- [ ] **Different targets per membership category**, if IIA Uganda wants them (e.g. students). Today one target applies to everyone.

**Before go-live**: move the site to IIA Uganda's own domain (e.g. `portal.iia-uganda.org`) so links and card QR codes don't depend on `vercel.app`, then clear the test data and work through the checklist in `03-deployment.md`.

## 7. Definition of done (every phase)

- Alembic migration plus seed data
- Pydantic schemas and OpenAPI docs
- Service-level tests against a real Postgres, covering permission checks
- Audit entries for state changes
- Typed API client in the web app, with UI screens and empty, loading and error states
- CI green: lint, type-check, tests
