# Runbook: From Zero to Running

**Important, upfront:** this project has **no frontend** (see `frontend/README.md`).
"Opening the website" here means opening the backend's interactive API
documentation (Swagger UI) at the end of this runbook — there's no
citizen-facing web page to click through yet. Every step below has been
verified for **syntax correctness only** (`python -m py_compile`, `docker
build` was not run) — this environment has no network access, so none of
this was actually executed end-to-end. Follow it carefully and expect to
debug the first run.

---

## 0. Prerequisites

- Docker + Docker Compose v2 (`docker compose version` should work)
- ~4GB free RAM for the stack (Postgres, Redis, MinIO, backend, AI service, Nginx, 2 Celery processes)
- Ports free on your machine: `80, 8000, 8100, 5432, 6379, 9000, 9001`

If you don't have Docker, see **Appendix B** for a manual (no-Docker) local setup instead.

---

## 1. Unzip and enter the project

```bash
unzip municipal-governance-system.zip
cd municipal-governance-system
```

## 2. Configure environment variables

```bash
cp backend/.env.example backend/.env
```

Open `backend/.env` and set at minimum:

```
JWT_SECRET_KEY=<any random string, 32+ characters>
OBJECT_STORAGE_ACCESS_KEY=<pick a value, e.g. minio_admin>
OBJECT_STORAGE_SECRET_KEY=<pick a value, e.g. a long random password>
```

`DATABASE_URL` and `REDIS_URL` in `.env.example` already point at the
Docker Compose service names (`postgres`, `redis`) — leave those as-is if
you're using Docker Compose.

Now create `deployment/.env` (docker-compose reads this for the values it
needs directly, separate from the app's own `backend/.env`):

```bash
cat > deployment/.env << 'EOF'
POSTGRES_PASSWORD=changeme_use_a_real_password
MINIO_ROOT_USER=minio_admin
MINIO_ROOT_PASSWORD=changeme_use_a_real_password_too
EOF
```

**Make sure `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD` here match
`OBJECT_STORAGE_ACCESS_KEY`/`OBJECT_STORAGE_SECRET_KEY` in `backend/.env`** —
they're the same credentials, just read by two different files. A mismatch
here is the single most likely first-run failure (uploads will fail with an
auth error).

Also update `backend/.env`'s `DATABASE_URL` password segment to match
`POSTGRES_PASSWORD` above if you changed it from the placeholder.

## 3. Bring up stateful services first

```bash
docker compose -f deployment/docker-compose.yml up -d postgres redis minio minio_init
```

Wait ~15 seconds, then check everything is healthy:

```bash
docker compose -f deployment/docker-compose.yml ps
```

All four should show `healthy` or `exited (0)` (the `minio_init` job exits
after creating the bucket — that's expected, not a crash).

## 4. Apply database migrations

`schema.sql` is auto-loaded by Postgres on first boot (mounted as a
Docker `docker-entrypoint-initdb.d` init script — see step 3). Confirm it
actually loaded, then apply the one migration on top of it:

```bash
docker compose -f deployment/docker-compose.yml exec postgres \
  psql -U municipal_user -d municipal_db -c "\dt" | head -20
# You should see complaints, users, wards, etc. If this list is empty,
# schema.sql did NOT auto-load — see Troubleshooting below.

docker compose -f deployment/docker-compose.yml run --rm backend \
  alembic stamp 0001_baseline

docker compose -f deployment/docker-compose.yml run --rm backend \
  alembic upgrade head
```

## 5. Seed RBAC permissions

Module 3's `schema.sql` seeds the 5 role *names* (CITIZEN, COUNCILLOR, etc.)
but not permission codes — that's a separate, idempotent script (Module 8):

```bash
docker compose -f deployment/docker-compose.yml run --rm backend \
  python -m scripts.seed_permissions
```

You should see: `Seeded 16 permission definitions and role grants for 5 roles.`

## 6. Bring up everything else

```bash
docker compose -f deployment/docker-compose.yml up -d --build
```

`--build` is important the first time — it builds the `backend` and
`ai-service` images from their Dockerfiles rather than trying to pull
nonexistent prebuilt images.

Watch the logs for the backend specifically until it's ready:

```bash
docker compose -f deployment/docker-compose.yml logs -f backend
```

Look for `app_startup` in the structured JSON logs, or press Ctrl+C once
you stop seeing errors.

## 7. Verify it's alive

```bash
curl http://localhost:8000/health
# {"status":"ok","environment":"development"}

curl http://localhost:8100/health
# {"status":"ok","classifier":"HeuristicFallbackClassifier"}   <- expected;
# see docs/13_AI_Integration.md for why there's no trained model
```

## 8. Open the interactive API docs

This is the "open the website" step — there's no separate frontend, so the
Swagger UI **is** the interface for now:

**Direct to the backend:**
```
http://localhost:8000/api/docs
```

**Through Nginx** (the production-shaped path, port 80, with the rate
limiting from `deployment/nginx/nginx.conf` in front of it):
```
http://localhost/api/docs
```

From here you can actually exercise the whole system:
1. `POST /api/v1/auth/register` — create a citizen account
2. `POST /api/v1/auth/login` — get an access token, click "Authorize" in Swagger UI and paste it in as `Bearer <token>`
3. `POST /api/v1/complaints` — file a complaint (multipart form: description, latitude, longitude, image file)
4. `GET /api/v1/complaints/me` — see it come back

Note: creating an ADMIN/COUNCILLOR/WORKER account isn't exposed via
`/auth/register` on purpose (Module 8) — you'll need to insert one directly
for now:

```bash
docker compose -f deployment/docker-compose.yml exec postgres \
  psql -U municipal_user -d municipal_db -c "
    INSERT INTO users (email, password_hash, role_id, status)
    SELECT 'admin@example.com', '\$2b\$12\$replace_with_a_real_bcrypt_hash', id, 'ACTIVE'
    FROM roles WHERE name = 'ADMIN';
  "
```

Generate a real bcrypt hash for that placeholder with:
```bash
docker compose -f deployment/docker-compose.yml run --rm backend \
  python -c "from app.core.security import hash_password; print(hash_password('your-admin-password'))"
```

## 9. Tear down

```bash
docker compose -f deployment/docker-compose.yml down          # stop, keep data
docker compose -f deployment/docker-compose.yml down -v        # stop, wipe volumes too
```

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `\dt` shows no tables after step 4 | Postgres volume already existed from a previous run — init scripts only run on a *fresh* volume | `docker compose down -v` then redo from step 3 |
| Upload endpoints return a 403/auth error from MinIO | `backend/.env`'s object storage credentials don't match `deployment/.env`'s `MINIO_ROOT_*` | Make them identical, `docker compose up -d --build backend` |
| `alembic upgrade head` fails with "table already exists" | You ran `alembic upgrade head` without `alembic stamp 0001_baseline` first | Run the stamp command from step 4 first |
| Backend container exits immediately | Check `docker compose logs backend` — almost always a missing/invalid `.env` value (`JWT_SECRET_KEY` too short is a common one — needs 32+ chars) | Fix `backend/.env`, `docker compose up -d --build backend` |
| `ai_service` fails to build | `ultralytics` is a heavy dependency; if the build times out or fails on a slow connection, it's a network/environment issue, not a code issue | Retry, or temporarily remove `ultralytics` from `ai-service/requirements.txt` — `HeuristicFallbackClassifier` doesn't need it |

---

## Appendix A: Running tests

```bash
docker compose -f deployment/docker-compose.yml run --rm backend pytest -v
```

(Or locally: `cd backend && pip install -r requirements.txt && pytest -v` —
no Docker needed for the unit tests specifically, since they run against
fake in-memory repositories, not a real database. See `docs/16_Testing.md`.)

---

## Appendix B: Manual (no-Docker) local setup

If you'd rather run things directly:

```bash
# 1. Install and start Postgres 15 + PostGIS, and Redis, locally (varies by OS).
# 2. Load the schema:
psql -U youruser -d municipal_db -f database/schema.sql

# 3. Backend:
cd backend
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements.txt --break-system-packages   # or drop the flag inside a venv
cp .env.example .env   # edit DATABASE_URL/REDIS_URL to point at localhost instead of docker service names
alembic stamp 0001_baseline
alembic upgrade head
python -m scripts.seed_permissions
uvicorn app.main:app --reload --port 8000

# 4. AI service, in a second terminal:
cd ai-service
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements.txt --break-system-packages
uvicorn app.main:app --reload --port 8100

# 5. Object storage: install MinIO locally, or point OBJECT_STORAGE_ENDPOINT
#    at a real S3 bucket instead — object_storage.py is S3-API-compatible
#    either way.

# 6. Open http://localhost:8000/api/docs
```
