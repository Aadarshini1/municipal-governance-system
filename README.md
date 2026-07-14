# Smart Municipal Governance & Civic Complaint Management System

A civic complaint management platform: citizens report issues (photo + GPS),
AI classifies them, GIS routes them to the correct ward councillor, a field
worker resolves them with OTP-verified proof, and SLA breaches auto-escalate
to the Commissioner. Built module-by-module per the original spec; see `docs/`
for the full design rationale behind every decision below.

## Project structure

```
municipal-governance-system/
├── backend/              # FastAPI core API — the main deliverable (13 domain modules)
│   ├── app/
│   │   ├── core/           # config, DB, security, logging, exceptions, DI
│   │   ├── common/          # generic base repository/schema/pagination
│   │   ├── modules/          # one folder per bounded context:
│   │   │   ├── departments/    #   Module 7 reference implementation
│   │   │   ├── auth/            #   Module 8 — login/JWT/OTP/RBAC
│   │   │   ├── citizens/         #   Module 9 — citizen profiles
│   │   │   ├── complaints/        #   Module 9 — core complaint lifecycle
│   │   │   ├── admin/              #   Module 10 — wards/categories/users
│   │   │   ├── assignments/         #   Module 11 — worker assignment workflow
│   │   │   ├── notifications/        #  Module 12 — notification dispatch
│   │   │   ├── analytics/             # Module 14 — dashboard queries
│   │   │   ├── reports/                # Module 15 — PDF/Excel export
│   │   │   └── gis/                     # Module 10 — singleton wiring for gis_module below
│   │   ├── workers/         # Celery app + SLA escalation sweep (Module 12)
│   │   └── main.py           # app entrypoint — mounts every router above
│   ├── gis_module/             # Module 5's GIS engine, vendored here (sibling of app/, so
│   │                             `from gis_module...` resolves when running uvicorn from backend/).
│   │                             Canonical documented copy also at /gis at repo root.
│   ├── alembic/              # migrations (0001 baseline stamp, 0002 otp_verifications.user_id)
│   ├── scripts/                # seed_permissions.py (RBAC bootstrap)
│   ├── tests/                   # unit tests — see docs/16_Testing.md for coverage + gaps
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── alembic.ini / pytest.ini
│   └── .env.example
│
├── ai-service/            # Separate FastAPI deployable — Module 13
│   ├── app/
│   │   ├── main.py          # POST /classify
│   │   └── inference.py      # YOLOv8 wrapper + heuristic fallback (no trained weights — see docs/13)
│   ├── requirements.txt
│   └── Dockerfile
│
├── gis/                    # Module 5's GIS engine — documentation/reference copy
│   ├── boundary_importer.py    # (the copy actually imported at runtime lives in backend/gis_module/)
│   └── ward_detection_service.py
│
├── database/
│   └── schema.sql           # Module 3 — full 24-table PostgreSQL + PostGIS DDL, the schema baseline
│
├── frontend/                # NOT built — placeholder + pointer to docs/06_UI_UX_Design.md
│   └── README.md
│
├── deployment/
│   ├── docker-compose.yml   # full stack: postgres+postgis, redis, minio, backend, ai-service,
│   │                          celery worker+beat, nginx
│   └── nginx/nginx.conf
│
├── .github/workflows/ci.yml # lint + unit tests (real Postgres/Redis service containers) + image builds
│
└── docs/                    # every module's design doc, 01 through 17, in build order
    ├── 01_Requirement_Analysis.md
    ├── 02_System_Architecture.md
    ├── 03_Database_Design.md
    ├── 04_Dataset_Analysis_Integration.md
    ├── 05_GIS_Integration.md
    ├── 06_UI_UX_Design.md
    ├── 07_Backend_Setup.md
    ├── 08_Authentication_RBAC.md
    ├── 09_Complaint_Module.md
    ├── 10_Ward_Routing_Admin.md
    ├── 11_Worker_Assignment.md
    ├── 12_Notifications.md
    ├── 13_AI_Integration.md
    ├── 14_Dashboards.md
    ├── 15_Reports.md
    ├── 16_Testing.md
    └── 17_Deployment.md
```

## Why `gis_module` appears in two places

Module 5 was designed and delivered as a standalone GIS engine before the
backend's package layout existed. `backend/gis_module/` is the copy
Python actually imports at runtime (`from gis_module.ward_detection_service
import WardDetectionService`, used by `complaints/router.py` and
`admin/router.py`). The top-level `gis/` folder is kept as the
documentation-oriented reference copy matching Module 5's own doc. They're
identical files — not a fork — duplicated for import-path reasons, not
drift. If you want a single source of truth, delete `backend/gis_module/`
and instead add `gis/` to `PYTHONPATH`, or turn `gis/` into an installable
local package (`pip install -e ./gis`) that `backend/` depends on.

## Quickstart

```bash
cp backend/.env.example backend/.env   # fill in real secrets

docker compose -f deployment/docker-compose.yml up -d postgres redis minio
docker compose -f deployment/docker-compose.yml run --rm backend alembic upgrade head
docker compose -f deployment/docker-compose.yml run --rm backend python -m scripts.seed_permissions
docker compose -f deployment/docker-compose.yml up -d

# API docs: http://localhost/api/docs
```

## What's real vs. flagged as a placeholder

See the end of each module's doc in `docs/` for specifics. The two biggest:
- **`ai-service/` has no trained model** — real API contract, heuristic fallback in place of an actual YOLOv8 model (no network access in this environment to fetch datasets or train). Details: `docs/13_AI_Integration.md`.
- **Nothing here was executed.** No network access meant `pip install`/`pytest` never ran. Every `.py` file was verified with `python -m py_compile` (all pass) — that's syntax correctness, not proof of runtime correctness. Run the test suite yourself before deploying. Details: `docs/16_Testing.md`.

Full accounting of scope, decisions, and gaps for every module is in the corresponding `docs/NN_*.md` file.
