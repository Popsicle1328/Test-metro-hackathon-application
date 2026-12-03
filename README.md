# SocietyShare — Share More, Own Less

A GitHub-ready, responsive community lending and rental application developed from the supplied Neighbourly HTML prototype. It connects residents to lend, borrow, and rent items in 18 categories without ads or sponsored placements.

> **Core philosophy:** “Why purchase something you need for a few hours when someone in your own community already has it?”

## Features

- Society invite-code registration, password login, signed HTTP-only session cookies.
- 18 fully browsable categories; search, hourly/daily/weekly rental, and free borrowing.
- Create and remove listings; browse stock-photo thumbnails (illustrative images, not actual goods).
- Submit booking requests; only the **owner** may approve, decline, or mark returned. The requester can cancel a pending request.
- Server-backed persistence with SQLite locally, PostgreSQL via `DATABASE_URL` in production.
- Optional Gemini 2.5 Flash listing helper, called **server-side**; local suggestions otherwise.
- Responsive desktop/mobile UI; no advertisements and no paid ranking.
- FastAPI OpenAPI docs at `/api/docs`, Dockerfile, GitHub Actions tests, Cloud Run deployment path.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate              # On Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env                  # set your own secrets for production
export SECRET_KEY='your-long-random-secret-key-at-least-32-chars'
export SOCIETY_INVITE_CODE='SUNRISE24'
uvicorn app.main:app --reload
```

Open http://localhost:8000. Register with invite code `SUNRISE24` for the **local demo**. Demo listings are clearly marked; they have no real registered owner, so they cannot be approved. For a full borrowing test, sign up as Resident A, publish an item, and sign up in a separate browser as Resident B to request it. Return to Resident A to approve and mark it returned.

To disable seeded listings locally set `SEED_DEMO=false`. To activate Gemini set `GEMINI_API_KEY` as an environment variable. Gemini is an optional real API integration, not mocked.

## GitHub repository

```bash
git init
git add .
git commit -m "Build SocietyShare community sharing application"
git branch -M main
gh repo create societyshare --public --source=. --remote=origin --push
```

The final command requires GitHub CLI (`gh`) installed and authenticated. Alternatively create an empty repository on GitHub, then `git remote add origin <your-repo-url>` and `git push -u origin main`.

## Deploy on Google Cloud Run

**Important:** Cloud Run container filesystems are ephemeral. For persistent users, listings, and booking data, provision a managed **PostgreSQL** database such as Cloud SQL and set `DATABASE_URL` accordingly. Do **not** use SQLite in Cloud Run production.

1. Create a Google Cloud project with billing; enable Cloud Run, Artifact Registry, Cloud Build and Cloud SQL APIs.
2. Provision PostgreSQL in Cloud SQL, create a database and user, and configure a secure network connection for Cloud Run (private IP + VPC egress or Cloud SQL integration with a compatible Unix-socket DB URL). Configure `DATABASE_URL` for your exact network route and test connectivity.
3. Store `SECRET_KEY` (32+ random characters), `SOCIETY_INVITE_CODE`, `DATABASE_URL`, and optionally `GEMINI_API_KEY` in Secret Manager. Give the Cloud Run runtime service account access to required secrets and database.
4. Build/deploy from the root of this repository:

```bash
gcloud run deploy societyshare \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --set-env-vars APP_ENV=production,SEED_DEMO=false,SOCIETY_NAME='Sunrise Heights' \
  --set-secrets SECRET_KEY=societyshare-secret:latest,SOCIETY_INVITE_CODE=societyshare-invite:latest,DATABASE_URL=societyshare-db-url:latest,GEMINI_API_KEY=societyshare-gemini:latest
```

Remove the `GEMINI_API_KEY` secret binding if you have not created one. `--allow-unauthenticated` permits the public login page; protected APIs still require authentication. For a public deployment, review production security and compliance before issuing an invitation code.

## API endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/config` | Categories, society name and stock images |
| `POST /api/auth/register`, `/api/auth/login`, `/api/auth/logout` | Member authentication |
| `GET /api/me` | Current member |
| `GET /api/items`, `POST /api/items`, `DELETE /api/items/{id}` | Listings |
| `GET /api/my/items` | Your listings |
| `GET /api/bookings`, `POST /api/bookings`, `PATCH /api/bookings/{id}` | Borrow/approval flow |
| `POST /api/ai/suggest` | Gemini / local fallback listing assistant |
| `GET /api/health` | Health check |

## Current limits / before real launch

- Invite code **does not independently verify residency**. Add administrator approvals, verified society memberships, invite rotation and rate limiting before real launch.
- No payment gateway, deposits, pickup scheduling, escrow, identity verification, notifications, or dispute resolution. All payments and returns must be arranged offline.
- This MVP uses global society configuration and is **single-society**; add society-scoped membership and authorization to support multiple residential communities.
- Add production migrations (Alembic), stronger account recovery and email verification, audit logs, monitoring, CSRF protection for cross-site deployment scenarios, concurrency-safe approval transactions, and image uploads to cloud object storage before scaling.
- Item photographs are third-party illustrative stock images (Unsplash CDN), depend on an external host, and may be imperfect matches. Replace with member-provided original photos with consent for production listings.
- No independently validated sustainability metrics are presented.

## Architecture

`Browser (responsive HTML/CSS/JS)` → `FastAPI` → `SQLAlchemy` → `SQLite (local) / PostgreSQL (Cloud SQL)`; optional `FastAPI` → `Gemini API`. Secrets remain on the server. Cloud Run runs the container.

## Tests

```bash
pytest -q
```

The initial HTML is retained as `original-prototype.html` for reference; the actual app runs from `app/static` and `app/main.py`.
