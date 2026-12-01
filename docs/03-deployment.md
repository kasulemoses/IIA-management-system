# Deployment

| Piece | Host |
|---|---|
| API (`apps/api`) | **Railway**, built from `apps/api/Dockerfile` |
| Database | **Railway Postgres** (or Neon) |
| Web (`apps/web`) | **Vercel** (or a second Railway service) |

The browser only talks to the web app. The web app forwards `/api/v1/*` to the API (`API_URL`), so session cookies stay first-party and no CORS setup is needed.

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

> Railway is moving config files towards "Infrastructure as Code"; existing `railway.json` files keep working until 2027-01-01. Every value above can also be set by hand in the service's Settings if needed.

## 2. Railway: database

**+ Add → Database → PostgreSQL** in the same project. Name the service `Postgres` (the variable reference below uses that name).

## 3. Railway: API variables

In the API service, under **Variables**:

| Variable | Value |
|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (private network; the app adds the driver name itself) |
| `ENVIRONMENT` | `production` |
| `SECRET_KEY` | Output of `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. **Keep it safe and never change it**: it encrypts two-step verification secrets |
| `WEB_BASE_URL` | The web app's public URL, e.g. `https://iia-uganda.vercel.app` (used in email links) |
| `CORS_ORIGINS` | Same as `WEB_BASE_URL` |
| `EMAIL_BACKEND` | `console` until SMTP details are available, then `smtp` |
| `EMAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS` | When email is set up |

The app refuses to start in production without a proper `SECRET_KEY`. That's deliberate.

Then go to **Settings → Networking → Generate Domain** to get the API's public URL, e.g. `https://iia-api-production.up.railway.app`. Check that `https://<that domain>/api/v1/health/ready` reports the database as `ok`.

## 4. Web app (Vercel)

- **Import** the GitHub repository and set **Root Directory** to `apps/web`. The framework is detected as Next.js.
- **Environment variable:** `API_URL` = the Railway API URL from step 3, with no trailing slash.
- After the first deploy, put the Vercel URL into the API's `WEB_BASE_URL` and `CORS_ORIGINS`.

To host the web app on Railway instead, add a second service from the same repo with Root Directory `/apps/web`, and set `API_URL=http://${{IIA-management-system.RAILWAY_PRIVATE_DOMAIN}}:${{IIA-management-system.PORT}}`. The API listens on IPv6 for Railway's private network.

## 5. First administrator

Create it once, from a shell running inside the API service:

```bash
railway ssh --service IIA-management-system
```

```bash
python -m app.cli create-admin --email admin@your-domain --name "Full Name"
```

It prints a one-time link to set the password (valid 72 hours). Open it, set the password, then enrol in two-step verification. Invite all other staff from **Staff & roles**.

## Checks before going live

- [ ] `/api/v1/health/ready` returns `{"status":"ok","database":"ok"}`
- [ ] Signing in sets a cookie marked `Secure` (production does this automatically)
- [ ] Organisation settings filled in (TIN, address, payment instructions)
- [ ] Joining fee confirmed with IIA Uganda (50,000 or 500,000)
- [ ] Railway Postgres backups enabled
