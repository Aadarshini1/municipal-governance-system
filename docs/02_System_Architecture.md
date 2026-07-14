# Module 2: System Architecture
## Smart Municipal Governance & Civic Complaint Management System

---

## 1. Architectural Style

**Modular monolith at launch, service-boundary-ready for microservices later.**

Rationale: a full microservices deployment (separate deployables + message bus + service mesh) adds operational overhead a municipal IT team likely can't support day one. Instead, the backend is built as a **single FastAPI deployment internally partitioned into bounded-context modules** (Clean Architecture, own repository/service/router per module), so any module can be peeled off into its own service later with minimal rewrite — only the transport layer changes, not business logic.

The **AI inference module** is the one exception: it runs as a **separate service from day one**, because it has different scaling behavior (GPU/CPU burst on image upload) and a different deployment cadence (model updates) than the core API.

---

## 2. High-Level Component Diagram

```
                                   ┌───────────────────────────┐
                                   │        Citizens /          │
                                   │   Councillors / Workers /   │
                                   │  Commissioner / Admin (Web) │
                                   └──────────────┬──────────────┘
                                                  │ HTTPS
                                   ┌──────────────▼──────────────┐
                                   │      Nginx (Reverse Proxy)   │
                                   │   TLS termination, routing,  │
                                   │      static asset serving    │
                                   └──────────────┬──────────────┘
                                                  │
                        ┌─────────────────────────┼─────────────────────────┐
                        │                          │                          │
             ┌──────────▼─────────┐    ┌───────────▼──────────┐   ┌──────────▼─────────┐
             │   React + TS SPA    │    │   FastAPI Core API    │   │   AI Inference Svc  │
             │  (served as static  │    │  (Modular Monolith)   │   │  (FastAPI + Torch/  │
             │   build via Nginx)  │    │                        │   │   YOLOv8/ONNX)      │
             └──────────────────────┘   │ ┌────────────────────┐ │   └──────────┬──────────┘
                                          │ │ Auth & RBAC module │ │              │
                                          │ ├────────────────────┤ │              │
                                          │ │ Complaint module   │◄┼──────────────┘
                                          │ ├────────────────────┤ │  (async job: classify,
                                          │ │ GIS/Ward module    │ │   dedupe, priority)
                                          │ ├────────────────────┤ │
                                          │ │ Assignment module  │ │
                                          │ ├────────────────────┤ │
                                          │ │ Notification module│─┼──► Push / SMS / Email
                                          │ ├────────────────────┤ │    providers
                                          │ │ Escalation module  │ │
                                          │ ├────────────────────┤ │
                                          │ │ Reporting module   │ │
                                          │ ├────────────────────┤ │
                                          │ │ Admin/Audit module │ │
                                          │ └──────────┬─────────┘ │
                                          └─────────────┼──────────┘
                                                        │
                    ┌───────────────────────────────────┼───────────────────────────────────┐
                    │                                   │                                   │
          ┌─────────▼─────────┐              ┌──────────▼──────────┐             ┌──────────▼──────────┐
          │  PostgreSQL 15+    │              │   Object Storage     │             │   Redis              │
          │  + PostGIS ext.    │              │  (S3-compatible /    │             │  (cache, job queue,   │
          │  (all relational + │              │   MinIO) — images,   │             │   rate-limit counters,│
          │   geospatial data) │              │   videos, reports    │             │   OTP store, sessions)│
          └────────────────────┘              └───────────────────────┘             └───────────────────────┘
                                                        │
                                          ┌──────────────▼──────────────┐
                                          │   Background Worker (Celery/  │
                                          │   RQ) — async: AI inference   │
                                          │   trigger, notification send, │
                                          │   SLA sweep, report generation│
                                          └────────────────────────────┘
```

---

## 3. Service / Module Boundaries

| Module | Responsibility | Depends on |
|---|---|---|
| **Auth & RBAC** | Registration, login, JWT issue/refresh, OTP, password hashing, permission checks | PostgreSQL, Redis (OTP/session) |
| **Complaint** | CRUD complaints, status transitions, image/video upload orchestration, status history | PostgreSQL, Object Storage, AI Inference (async) |
| **GIS/Ward** | Reverse geocoding, point-in-polygon ward detection, ward boundary CRUD, heatmap data prep | PostgreSQL+PostGIS, OSM (external) |
| **Assignment** | Worker suggestion/assignment, workload balancing, OTP-gated work-start | PostgreSQL |
| **Notification** | Multi-channel dispatch (push/SMS/email) on lifecycle events | Redis (queue), external providers |
| **Escalation** | SLA timers, breach detection, auto-escalation to Commissioner | PostgreSQL, background worker (scheduled sweep) |
| **Reporting/Analytics** | Dashboard queries, PDF/Excel report generation | PostgreSQL (read replicas later), Object Storage |
| **AI Inference (separate service)** | Image classification, duplicate detection, priority prediction, summary generation | Trained models (YOLOv8/MobileNet/EfficientNet), own GPU/CPU pool |
| **Admin/Audit** | User/role/category/SLA config management, audit log read | PostgreSQL |

Each module = its own `router.py`, `service.py`, `repository.py`, `schemas.py` inside the FastAPI codebase (detailed in Module 7: Backend Setup). This is what makes future extraction into standalone services low-risk.

---

## 4. Key Data Flows

### 4.1 Complaint Submission (Citizen)
```
Citizen (web) → POST /complaints (multipart: images + GPS + description)
   → Complaint module writes "PENDING_CLASSIFICATION" record
   → Image(s) pushed to Object Storage
   → Async task enqueued (Redis) for AI Inference Service
        → AI returns: category, confidence, duplicate-candidate-ids, priority, est. resolution time
   → GIS module resolves ward from GPS (point-in-polygon against ward_boundaries)
   → Complaint updated: category (citizen-confirmable), ward_id, priority, status = "OPEN"
   → Notification module → councillor of that ward notified
   → SLA timer starts (based on category + priority config)
```

### 4.2 Assignment → Resolution
```
Councillor assigns worker → Assignment record created → Notification to worker + citizen
Worker arrives → triggers OTP send to citizen → citizen shares OTP → worker enters it → verified
Worker uploads "before" photo → status = IN_PROGRESS
Worker uploads "after" photo → status = PENDING_APPROVAL
Councillor reviews → approve → status = RESOLVED → notification to citizen
Citizen rates → Rating record → Councillor/Worker aggregate scores updated
```

### 4.3 SLA Escalation (scheduled)
```
Background worker sweep (e.g. every 15 min) → find complaints where
  now() > created_at + sla_hours(category, priority) AND status NOT IN (RESOLVED, CLOSED)
  → create Escalation record → status = ESCALATED → notify Commissioner + original councillor
```

---

## 5. Infrastructure Topology (Deployment View)

```
                          ┌─────────────────────────┐
                          │   GitHub Actions (CI/CD)  │
                          │  build → test → docker    │
                          │  push → deploy             │
                          └────────────┬───────────────┘
                                       │
                          ┌────────────▼───────────────┐
                          │   Docker Compose (or K8s     │
                          │   later) on Linux host        │
                          │                                │
                          │  ┌──────────┐  ┌────────────┐  │
                          │  │  Nginx   │  │  Frontend   │  │
                          │  └──────────┘  │  (static)   │  │
                          │                └────────────┘  │
                          │  ┌──────────┐  ┌────────────┐  │
                          │  │ FastAPI  │  │ AI Service  │  │
                          │  │  Core    │  │ (GPU opt.)  │  │
                          │  └──────────┘  └────────────┘  │
                          │  ┌──────────┐  ┌────────────┐  │
                          │  │ Celery   │  │  Redis      │  │
                          │  │ Worker   │  └────────────┘  │
                          │  └──────────┘                   │
                          │  ┌──────────┐  ┌────────────┐  │
                          │  │PostgreSQL│  │   MinIO     │  │
                          │  │ +PostGIS │  │ (S3-compat) │  │
                          │  └──────────┘  └────────────┘  │
                          └────────────────────────────────┘
```

- **Environments**: dev → staging → prod, each with its own `.env` and isolated DB.
- **Secrets**: never in repo; injected via environment/CI secrets store.
- **Backups**: nightly PostgreSQL dump + object storage versioning.
- **TLS**: terminated at Nginx (Let's Encrypt via certbot).

---

## 6. Cross-Cutting Concerns

| Concern | Approach |
|---|---|
| Authentication | JWT (short-lived access token + rotating refresh token, stored per `refresh_tokens` table) |
| Authorization | RBAC middleware/dependency in FastAPI — permission check per route, not just per role |
| Validation | Pydantic schemas at API boundary; DB constraints as last line of defense |
| Logging | Structured JSON logs (request id, user id, module, latency); shipped to file/stdout for aggregation |
| Rate limiting | Redis-backed, per-IP + per-user, tighter on `/auth/*` and `/complaints` POST |
| Caching | Redis for ward-boundary lookups (rarely change), dashboard aggregates (short TTL) |
| Async/background work | Celery (or RQ) for AI trigger, notifications, SLA sweep, report generation — nothing blocking the request thread |
| API documentation | Auto-generated OpenAPI/Swagger from FastAPI, kept as source of truth |

---

## 7. Why These Choices (brief rationale)

- **PostgreSQL + PostGIS**: native geospatial queries (point-in-polygon for ward detection, distance queries for worker proximity) without a separate GIS engine.
- **Separate AI service**: isolates GPU/model-dependency footprint from the core API; can scale/redeploy independently; core API stays lightweight and fast.
- **Redis for queue + cache + OTP + rate limit**: one well-understood component covering four needs, appropriate for a mid-size municipal deployment (avoids premature infra sprawl like Kafka/RabbitMQ at this scale).
- **Modular monolith over microservices**: matches realistic municipal ops capacity while preserving a clean extraction path per module.

---

## 8. Next Module

**Module 3: Database Design** — full ER diagram, table-by-table schema (PKs, FKs, indexes, constraints, soft delete, timestamps), and SQL scripts for every entity listed in the spec (Users, Roles, Permissions, Citizens, Councillors, Workers, Departments, Wards, Ward Boundaries, Complaints, Categories, Images, Videos, Status History, Assignments, Ratings, Reviews, Notifications, Escalations, Audit Logs, OTP Verification, SLA Configuration, Refresh Tokens).

Say **"approved, proceed to Module 3"** to continue, or tell me what to adjust here first.
