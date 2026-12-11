# ComplyDrive GH

Transport compliance assistant for Ghana driving schools: **FastAPI**, multi-tenant auth, fleet CRUD + Excel import, Gradio lab, SQLAlchemy, RAG assistant, late-renewal risk ML, reminders/billing stubs, compliance score, digests, and audit trail.

> **Disclaimer:** Sample fees and procedures are indicative only. Verify with DVLA, NRSA, and licensed insurers. Not legal or insurance advice. Demo school names are fictional samples for product demos — not affiliated with real brands.

## Quick start

```powershell
cd complydrive-gh
pip install -e ".[dev]"
python scripts/train_risk_model.py
$env:COMPLYDRIVE_SEED_DEMO="1"
python scripts/seed_demo_tenants.py
python -m uvicorn complydrive.api.main:app --host 0.0.0.0 --port 8080
```

Or: `.\scripts\run-local.ps1`

| URL | Purpose |
|-----|---------|
| http://localhost:8080/login | Sign in |
| http://localhost:8080/ | School app (drivers, vehicles, Excel, team) |
| http://localhost:8080/admin | Super-admin console |
| http://localhost:8080/docs | OpenAPI |
| http://localhost:8080/app | Gradio lab UI |

### Demo accounts

| Role | Email | Password |
|------|-------|----------|
| Super admin | `admin@complydrive.local` | `ChangeMe123!` |
| MST Driving School admin | `admin@mstdriving.gh` | `SchoolAdmin1!` |
| Allied Motors admin | `admin@alliedmotors.gh` | `SchoolAdmin1!` |
| Prestige Drive admin | `admin@prestigedrive.gh` | `SchoolAdmin1!` |
| Highway Academy admin | `admin@highwayacademy.gh` | `SchoolAdmin1!` |

Staff users are also seeded per school (same password). Change the super-admin password after first login.

## Production checklist

1. Copy [`.env.example`](.env.example) → `.env` and set secrets.
2. Set `COMPLYDRIVE_ENV=production`.
3. Set a strong `COMPLYDRIVE_SUPER_PASSWORD` **before** first boot (or change it immediately via `/auth/change-password`).
4. Set `COMPLYDRIVE_AUTH_DISABLED=0` and optionally `COMPLYDRIVE_API_KEY` for machine clients.
5. Use Postgres. On Supabase (free tier) paste the Database connection string into `COMPLYDRIVE_DATABASE_URL`. A `postgresql://` URI is rewritten to the psycopg 3 driver. Include `sslmode=require`. The app creates its tables on first boot.
6. Set `COMPLYDRIVE_SEED_DEMO=0` on real deployments.
7. Put TLS in front (nginx/Caddy) and set `COMPLYDRIVE_COOKIE_SECURE=1`.
8. Restrict `COMPLYDRIVE_CORS_ORIGINS` to your web origin(s).
9. Confirm `/health/ready` returns `ready` with empty `warnings`.

```bash
docker compose up --build
```

## Free public URL (GitHub + Supabase + Render)

Vercel cannot run this server. Render’s free web service sleeps after about 15 minutes with no visitors and takes about a minute to wake, so the morning jobs run on Prefect Cloud instead of inside that website. Supabase’s free database pauses after about a week of no traffic. The morning Prefect run also wakes it. The first visit after a pause can fail once, then succeed. Render has no disk that survives sleep, so the database stays on Supabase. The risk model and the model-lab report are built into the image.

Do not commit `.env`, `data/*.db`, or `data/models/`.

1. On GitHub, create an empty repository (no README, no licence).
2. In this folder:

```powershell
git init
git add .
git status
git commit -m "Initial ComplyDrive GH"
git branch -M main
git remote add origin https://github.com/YOUR_USER/YOUR_REPO.git
git push -u origin main
```

Stop if `git status` shows `.env` or a file under `data/models/`.

3. On [Supabase](https://supabase.com), create a free project. Save the database password.
4. Open **Connect** and copy the **Session pooler** URI. The host looks like `aws-0-....pooler.supabase.com` and the port is `5432`. The username is `postgres.your-project-ref`. Leave the direct host `db.your-project-ref.supabase.co` unused: it is IPv6-only, and Render cannot reach it. If the password contains `&`, `#`, `?`, `@`, or a space, percent-encode that character. Keep or add `?sslmode=require`.
5. On [Render](https://render.com), **New → Blueprint**, pick the GitHub repo, and apply `render.yaml`. Instance type **Free**.
6. When Render asks for the two secrets, paste the pooler URI as `COMPLYDRIVE_DATABASE_URL` and a unique password of at least 12 characters as `COMPLYDRIVE_SUPER_PASSWORD`. `ChangeMe123!` and `SchoolAdmin1!` are refused.
7. Wait for the Docker build. Open `https://<your-service>.onrender.com/health/ready`, then `/login`. Sign in with `admin@complydrive.local` and the password from step 6. The sample school from the CSV is created on first boot. The extra demo schools stay off (`COMPLYDRIVE_SEED_DEMO=0`). Set that to `1` only for a private walkthrough, then set it back to `0`. Push the Prefect flows in the next section before you expect a morning run. Until the first run, the school page says the morning run has not started.

## Prefect Cloud (free Hobby tier)

Ghana is on GMT all year, so these cron times are Accra time. The free Hobby tier allows 5 deployments and 500 serverless minutes a month, and it keeps run history for 7 days. These three jobs use three of the five deployments. Do not paste the database password into the deploy command. Create a Secret block instead.

8. Create a free workspace at [Prefect Cloud](https://app.prefect.cloud). In the UI, add a Secret block named `complydrive-database-url`. The value is the same Session pooler URI you gave Render.
9. Install uv if you do not have it (`pip install uv`), then sign in and connect GitHub. Push this repo first, because Prefect reads the code from GitHub.

```powershell
uvx prefect-cloud login
uvx prefect-cloud github setup
```

10. From this folder, deploy the three flows. Replace `YOUR_USER/YOUR_REPO` with the GitHub repo.

```powershell
uvx prefect-cloud deploy flows/morning_outreach.py:morning_outreach --from YOUR_USER/YOUR_REPO --name daily --with-python 3.12 --with-requirements requirements-ops.txt --secret COMPLYDRIVE_DATABASE_URL="{complydrive-database-url}"
uvx prefect-cloud deploy flows/monday_yard_note.py:monday_yard_note --from YOUR_USER/YOUR_REPO --name monday --with-python 3.12 --with-requirements requirements-ops.txt --secret COMPLYDRIVE_DATABASE_URL="{complydrive-database-url}"
uvx prefect-cloud deploy flows/official_source_watch.py:official_source_watch --from YOUR_USER/YOUR_REPO --name weekly --with-python 3.12 --with-requirements requirements-ops.txt --secret COMPLYDRIVE_DATABASE_URL="{complydrive-database-url}"
```

11. Schedule them.

```powershell
uvx prefect-cloud schedule morning_outreach/daily "0 6 * * *"
uvx prefect-cloud schedule monday_yard_note/monday "30 6 * * 1"
uvx prefect-cloud schedule official_source_watch/weekly "0 7 * * 1"
```

12. Run the morning job once so you do not have to wait until 06:00.

```powershell
uvx prefect-cloud run morning_outreach/daily --follow
```

In Prefect Cloud you should see one task per school. A school that fails is red, and the next school still runs. On the school page the green line shows the last successful morning run. A changed DVLA, NRSA, NIC, or other official page is emailed to `admin@complydrive.local` and stays unapproved until you review it. The Monday note goes out at 06:30. The official-page check runs at 07:00 on Mondays.

## Offline on a phone

After one online visit, the school page keeps a copy in the browser:

- Drivers, vehicles, overdue items, and the compliance score. Dates are recalculated on the phone with the same calendar rule the server uses (`score_open_days`).
- Approved official extracts only. The assistant quotes those while offline and refuses a fee or legal step that is not in the copy.
- Yard inspections and offences still queue in the outbox and upload through `POST /sync/events` when the network returns.

Install the page from the browser (Add to Home Screen). The shared record stays on the server, so a second staff member sees the same fleet after sync.

## Mobile (Android & iOS)

1. **PWA** — open the site on a phone and install (Chrome / Safari Add to Home Screen).
2. **Expo** — see [`mobile/README.md`](mobile/README.md).

## Tests

```powershell
$env:COMPLYDRIVE_REFERENCE_DATE="2026-11-10"
python -m pytest
```

## Framing

See [docs/framing_brief.md](docs/framing_brief.md).
