# Deployment

| Piece | Host |
|---|---|
| API (`apps/api`) | **Railway**, built from `apps/api/Dockerfile` |
| Database | **Railway Postgres** (or Neon) |
| Web (`apps/web`) | **Vercel** (or a second Railway service) |

The browser only talks to the web app. The web app forwards `/api/v1/*` to the API (`API_URL`), so session cookies stay first-party and no CORS setup is needed.

## Current deployment

| Piece | Address |
|---|---|
| Web app (Vercel) | https://iia-management-system.vercel.app |
| API through the web app | https://iia-management-system.vercel.app/api/v1/health |
| API's own Railway domain | Railway → API service → **Settings → Networking** (the web app's `API_URL` points at it) |

Use the web app's address for checks: it goes through the same path as real users.

## 1. Railway: API service

The repository is a monorepo, so Railway must be told where the API lives. Without this, the build fails because the repo root has no app.

In the project, open the **IIA-management-system** service, then **Settings**:

| Setting | Value |
|---|---|
| **Root Directory** | `/apps/api` |
| **Config file path** (Config-as-code) | `/apps/api/railway.json`. Railway needs the absolute path; it does not follow the Root Directory |

`apps/api/railway.json` then sets:
- **Builder:** Dockerfile.
- **Pre-deploy command:** `alembic upgrade head`, so migrations run before each release, and a failed migration stops the deploy.
- **Health check:** `GET /api/v1/health`.
- **Restart policy:** restart on failure.
- **Watch paths:** only changes under `apps/api/**` redeploy the API.

**Also set these by hand** in **Settings → Deploy**. In practice Railway did not pick them up from `railway.json`, and without the pre-deploy step the database stays empty (`relation "users" does not exist`):

| Setting | Value |
|---|---|
| **Pre-deploy step** | `alembic upgrade head` |
| **Healthcheck Path** | `/api/v1/health` |

A successful deployment then shows a **Pre-deploy** step whose log lists `Running upgrade …` lines.

> Railway is moving config files towards "Infrastructure as Code"; existing `railway.json` files keep working until 2027-01-01.

## 2. Railway: database

**+ Add → Database → PostgreSQL** in the same project. Name the service `Postgres` (the variable reference below uses that name).

## 3. Railway: API variables

In the API service, under **Variables**:

| Variable | Value |
|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (private network; the app adds the driver name itself) |
| `PORT` | `8080`: must match the port shown under the service's public domain |
| `ENVIRONMENT` | `production` |
| `SECRET_KEY` | Output of `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. **Keep it safe and never change it**: it encrypts two-step verification secrets |
| `WEB_BASE_URL` | The web app's public URL, e.g. `https://<project>.vercel.app` (used in email links) |
| `CORS_ORIGINS` | Same as `WEB_BASE_URL` |
| `EMAIL_BACKEND` | `console` (emails only written to the log) until email is set up, then `smtp` or `firestore` (see "Email and SMS" below) |
| `EMAIL_FROM` | Sender shown to recipients, e.g. `IIA Uganda <no-reply@iia-uganda.org>` |
| `EMAIL_REPLY_TO` | Optional: where replies go, e.g. the office address |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS` | Only with `EMAIL_BACKEND=smtp` |
| `FIREBASE_SERVICE_ACCOUNT_JSON`, `FIRESTORE_MAIL_COLLECTION` | Only with `EMAIL_BACKEND=firestore` |
| `SMS_BACKEND` | `console` (SMS recorded, not sent) until the SMS provider is connected |
| `SMS_SENDER_ID` | Optional: the sender name approved by the SMS provider |

The app refuses to start in production without a proper `SECRET_KEY`. That's deliberate.

Then go to **Settings → Networking → Generate Domain** to get the API's public URL, such as `https://<service>-production.up.railway.app`. Check that `https://<that domain>/api/v1/health/ready` reports the database as `ok`.

## 4. Web app (Vercel)

- **Import** the GitHub repository and set **Root Directory** to `apps/web`. The framework is detected as Next.js.
- **Environment variable:** `API_URL` = the Railway API URL from step 3, with no trailing slash.
- After the first deploy, put the Vercel URL into the API's `WEB_BASE_URL` and `CORS_ORIGINS`.

To host the web app on Railway instead, add a second service from the same repo with Root Directory `/apps/web`, and set `API_URL=http://${{IIA-management-system.RAILWAY_PRIVATE_DOMAIN}}:${{IIA-management-system.PORT}}`.

## 5. First administrator

Create it once, from a shell running inside the API service:

```bash
railway ssh --service IIA-management-system
```

```bash
python -m app.cli create-admin --email admin@your-domain --name "Full Name"
```

Set `WEB_BASE_URL` first, so the link points at the web app rather than `localhost`. The command prints a one-time link to set the password (valid 72 hours). Lost the link, or it expired? Run `python -m app.cli invite-link --email admin@your-domain` for a new one. Open it, set the password, then enrol in two-step verification. Invite all other staff from **Staff & roles**.

**Create a second administrator the same way** (run `create-admin` again with another person's email). Approvals follow the two-person rule: nobody can approve their own request. Finance officer, Management and administrator roles, price changes and invoice voids all need approval, so with only one administrator they can never be granted or done. Staff & roles shows a warning while fewer than two people can approve.

## Email and SMS

Every email and SMS is first saved in the database (the outbox) together with the action that caused it, then sent by a background sender inside the API service. If the email service is down, messages wait and are retried for several hours (after 1, 5 and 15 minutes, then 1, 3 and 6 hours), so nothing is lost. Staff see every message, its status and any error under **Messages**; administrators can send a failed message again or cancel one that is waiting. Messages containing a sign-in or password link are listed without their text.

**Email options** (`EMAIL_BACKEND`):

- `smtp`: send through any SMTP server (Google Workspace, Microsoft 365, Brevo, Mailgun, ...). Set the `SMTP_*` variables.
- `firestore`: hand each email to the Firebase **Trigger Email** extension, which sends it with the SMTP account configured in the extension. Install the extension in the Firebase project, then create a service account with the *Cloud Datastore User* role (Google Cloud console → IAM → Service accounts → Keys → Add key → JSON). Paste the whole JSON file as `FIREBASE_SERVICE_ACCOUNT_JSON` (it is a secret: put it only in Railway's variables, never in the repository). `FIRESTORE_MAIL_COLLECTION` must match the extension's collection (default `mail`). Attachments over about 700 KB can't go this way; such emails are marked failed with that reason.
- `console`: nothing is delivered; emails are written to the server log and marked **Log only** under Messages.

**SMS**: until the SMS provider (Afro SMS) gives API access, `SMS_BACKEND=console` records each SMS under Messages without sending it. Phone numbers are stored as `+256…`; numbers that can't be read as a phone number are skipped.

## Daily reminders

The background sender also runs the daily reminders once a day, from the hour set in **Settings → Reminders and greetings** (Kampala time):

- renewal reminders (days set under Membership standing),
- event reminders to confirmed attendees, with their ticket link,
- payment reminders for event bookings still waiting for payment,
- birthday greetings,
- certificates of attendance for events that have ended (emailed with the PDF; members get the event's CPD hours at the same time),
- CPD reminders, once a year from the month set under **Settings → CPD**, to members in good standing below the yearly target.

Each person gets each reminder once, however often the job runs, and two API servers never run it twice on the same day. **No Railway cron service is needed any more**; if one was set up for `renewal-reminders`, it can be deleted (leaving it does no harm). The wording of each reminder can be changed under **Messages → Message wording**, and **Messages → Daily reminders** shows when each last ran, with a **Run now** button for administrators.

Commands, for a one-off shell on Railway:

```bash
python -m app.cli daily-jobs
```

```bash
python -m app.cli send-messages
```

To stop the background sender on a server (for example a second copy used only for maintenance), set `BACKGROUND_WORKER=false`.

## CPD and certificates

- **Who gets a certificate.** Attendees who were checked in at the event and whose ticket is fully paid (or free). The certificate is issued the morning after the event ends, or straight away with **Issue certificates now** on the event page. Online attendees need to be checked in from the desk (search by name) to count.
- **Attended but not paid.** The event page lists them. **Ask to clear** sends a request to management under Approvals; once approved, the certificate is issued and emailed. If they pay instead, the next morning's run issues it.
- **CPD hours.** The event's CPD hours (set when editing the event) are credited to the member when the certificate is issued. Attendees are matched to members by the membership number given at registration, or by email address.
- **Other CPD.** Members add courses and webinars with evidence under **CPD & certificates** in the portal. The membership office reviews them under **CPD** in the staff menu and can credit fewer hours than claimed, with a note.
- **Yearly target.** Set under **Settings → CPD**. It is 0 (no target) until IIA Uganda confirms one; hours are still recorded. The **CPD compliance** report shows every member in good standing against the target.
- **Checking a certificate.** The QR code on each certificate opens `/verify/certificate/<code>`.

## Before go-live: clear the test data

Production was tested end to end with records named **TEST** (a member, an invoice, a payment, an event, a booking, a notice and a support request). Invoice, receipt, booking and support numbers can't be reused and the activity log can't be edited, so start real use from an empty database:

1. Railway → **Postgres** → **Data** (or `railway connect Postgres`), and run:
   ```sql
   DROP SCHEMA public CASCADE;
   CREATE SCHEMA public;
   ```
   This deletes **everything**, including staff accounts. Only do it before real data exists.
2. Railway → API service → **Redeploy** the active deployment. The pre-deploy step (`alembic upgrade head`) rebuilds the tables and the built-in roles, the Professional category and the fee catalog.
3. Create the first administrator again (section 5) and set up two-step verification. Your authenticator app's old "IIA Uganda" entry stops working; delete it.
4. Fill in **Settings** again: TIN, address, phone, the email that receives member profile changes and support requests, and payment instructions (shown to members on invoices and in the portal).
5. Numbering then starts at `INV-<year>-000001`, `RCT-…`, `REG-…` and `SUP-…`.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Build log says "Railpack could not determine how to build the app" | Root Directory isn't `/apps/api`, so Railway can't see the Dockerfile |
| Login or any data request returns 500, and the log says `relation "users" does not exist` | Migrations haven't run. Add the pre-deploy step `alembic upgrade head` (Settings → Deploy) and redeploy |
| Domain returns **502 "Application failed to respond"** and the deploy log shows no requests | The app listens on a different port or address than the domain expects. The deploy log line `Uvicorn running on http://0.0.0.0:8080` must show `0.0.0.0` and the domain's port |
| Browser says "site can't be reached" right after generating a domain | Your computer cached the "not found" answer from before the domain existed. Wait about 15 minutes, or flush the DNS cache |

## Checks before going live

- [ ] `/api/v1/health/ready` returns `{"status":"ok","database":"ok"}`
- [ ] Signing in sets a cookie marked `Secure` (production does this automatically)
- [ ] Organisation settings filled in (TIN, address, payment instructions, and the email that receives member profile changes and support requests)
- [ ] Joining fee confirmed with IIA Uganda (50,000 or 500,000)
- [ ] Railway Postgres backups enabled
- [ ] At least two people can approve requests (no warning on Staff & roles)
- [ ] Email set up (`EMAIL_BACKEND` is `smtp` or `firestore`), a test email received, and no **Log only** banner under Messages
- [ ] Reminder days, payment reminders and birthday greetings checked in Settings, and the wording read under Messages → Message wording
- [ ] Letter of good standing: fee set and activated in Fees & categories, signatory set in Settings
- [ ] Test data cleared (see "Before go-live: clear the test data")
