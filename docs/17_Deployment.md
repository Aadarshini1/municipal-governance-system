# Module 17: Deployment

## What was built
- `deployment/docker-compose.yml` — full stack: PostGIS-enabled Postgres, Redis, MinIO, the FastAPI backend, a Celery worker, Celery beat (running the 15-minute SLA escalation sweep from Module 12), the separate AI service, and Nginx.
- `deployment/nginx/nginx.conf` — reverse proxy with rate limiting at the edge (defense in depth alongside the app-level `slowapi` limiting from Module 7), `client_max_body_size 10M` to accommodate the 8MB complaint-photo cap, and a placeholder location block for the frontend static build.
- `.github/workflows/ci.yml` — lint (`ruff`) + unit test job against real Postgres/Redis service containers, plus separate Docker build-verification jobs for both the backend and AI service images.

## Key decisions
- **`schema.sql` (Module 3) is mounted as a Postgres init script** (`docker-entrypoint-initdb.d`) — a fresh `docker compose up` gives you a fully-schema'd database on first boot, no manual `psql -f schema.sql` step. Alembic migrations (like Module 8's `0002_otp_add_user_id`) still need to be applied afterward via `alembic upgrade head` — the init script only gets you to the Module 3 baseline.
- **No deploy job in CI, on purpose.** Registry credentials, SSH targets, or a Kubernetes context are municipality-specific infrastructure this build can't responsibly guess at. The CI workflow builds and verifies images; wiring an actual deploy step (push to a registry + `docker compose pull && up -d` on a target host, or a k8s rollout) is the one piece intentionally left for whoever operates the real infrastructure.
- **TLS termination is noted but not configured** in the Nginx config — production would add certbot-managed certificates; omitted here since it needs a real domain name, which doesn't exist in this exercise.
- **Frontend is not part of this build.** The original spec calls for a React + TypeScript + Tailwind frontend (Modules covering UI implementation weren't reached — Module 6 delivered the *design*, not the build). `nginx.conf` has the static-serving location block ready and commented, and `docker-compose.yml` has the volume mount commented, so wiring a frontend build in later is a two-line change, not a redesign.

## Deployment sequence (for a real environment)
1. Copy `backend/.env.example` → `backend/.env`, fill in real secrets (never commit `.env`).
2. `docker compose -f deployment/docker-compose.yml up -d postgres redis minio` — bring up stateful services first.
3. `docker compose -f deployment/docker-compose.yml run --rm backend alembic upgrade head` — apply migrations beyond the `schema.sql` baseline.
4. `docker compose -f deployment/docker-compose.yml run --rm backend python -m scripts.seed_permissions` — seed RBAC permissions (Module 8).
5. `docker compose -f deployment/docker-compose.yml up -d` — bring up everything else.
6. Point DNS + Nginx/certbot at a real domain for TLS.
