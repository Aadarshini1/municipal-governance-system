# Module 4: Dataset Analysis & Integration
## Smart Municipal Governance & Civic Complaint Management System

---

## Part A — NYC 311 Service Requests (2010–2019): ETL Plan

### A.1 Role of this dataset

NYC 311 is **not** loaded as "live" municipal complaints — it is used to:
1. **Seed a realistic historical complaint corpus** (volume, category distribution, resolution-time distribution) so dashboards/analytics/heatmaps have meaningful data from day one instead of an empty system.
2. **Derive the initial `complaint_categories` taxonomy** and realistic `sla_configurations` defaults (based on observed category-level resolution times).
3. **Validate the GIS ward-detection pipeline** at scale (millions of lat/lon points against boundary polygons) before go-live.

It is treated as **external, read-only reference data** — imported into a staging schema, transformed, then loaded into the production schema as historical/seed records, never queried live from its raw form.

### A.2 Source Field → Target Schema Mapping

The dataset's "Unique Key" field is a plain-text unique identifier for each service request. Below is the field mapping from the known NYC 311 schema to this system's tables.

| NYC 311 Source Field | Target Table.Column | Transform |
|---|---|---|
| Unique Key | `complaints.legacy_source_id` (staging-only column, dropped after load, or kept as `external_ref` if audit trail desired) | Direct copy, prefixed `NYC311-` |
| Created Date | `complaints.created_at` | Parse to `TIMESTAMPTZ`, assume `America/New_York` |
| Closed Date | `complaints.closed_at` / `complaints.resolved_at` | Parse; NULL if still open in source (excluded from "active" seed set) |
| Complaint Type | `complaint_categories.name` (mapped, not copied verbatim) | Many-to-few mapping — see A.3 below |
| Descriptor | `complaints.description` (appended) | Concatenated with any free-text descriptor field |
| Agency | `departments.name` (mapped) | e.g. `DSNY` → "Sanitation", `DOT` → "Roads & Transport", `DEP` → "Water & Drainage" |
| Location Type | Dropped / logged | Not modeled 1:1; informs category mapping only |
| Incident Address, Street Name, City | `complaints.description` (context only) | Not separately columned — full address not required since lat/lon is authoritative |
| Borough | Used for **validation only** | Cross-checked against resolved `ward_id` during GIS import test, not stored |
| Latitude, Longitude | `complaints.latitude`, `complaints.longitude` | Direct copy; rows with null/zero coordinates are **discarded** (GPS is mandatory in this system) |
| Status | `complaints.status` (mapped) | `Closed`→`CLOSED`, `Open`/`In Progress`→ excluded from historical seed (only closed/complete history is meaningful as "seed"), `Pending`→ excluded |
| Resolution Description | `complaint_status_history.remarks` (final row) | Direct copy as the closing history entry |
| Due Date | Used to **derive** `sla_configurations.sla_hours` per mapped category (median of `Due Date - Created Date` across historical rows) | Statistical input, not stored per-row |

### A.3 Complaint Type → Category Normalization

NYC's `Complaint Type` has 300+ raw values (e.g. "Street Condition", "Sidewalk Condition", "Broken Muni Meter", "UNSANITARY CONDITION"). These are **not** imported verbatim — they're mapped many-to-one onto this system's fixed category taxonomy, which is scoped to what this platform actually handles:

| System Category | Department | NYC 311 Types Mapped In (examples) |
|---|---|---|
| Pothole / Road Damage | Roads & Transport | Street Condition, Highway Condition, Street Light Condition (partial) |
| Garbage / Sanitation | Sanitation | Dirty Conditions, Missed Collection, Sanitation Condition |
| Water Leakage | Water & Drainage | Water System, Sewer, Leak |
| Drainage / Flooding | Water & Drainage | Sewer, Standing Water |
| Broken Street Light | Electrical | Street Light Condition |
| Damaged Public Property | General Infrastructure | Damaged Tree, Broken Muni Meter, Traffic Signal Condition |
| Other / Uncategorized | General Infrastructure | Long-tail catch-all for unmapped types (kept small, reviewed manually) |

This mapping table is itself stored as a **versioned lookup file** (`etl/mappings/nyc311_category_map.csv`) — not hardcoded in code — so it can be audited, corrected, and re-run idempotently.

### A.4 ETL Pipeline Design

```
[NYC 311 CSV/Socrata API]
        │
        ▼
[Extract] → download in yearly chunks (source is large: 2010–2019), store raw in
            /data/raw/nyc311/{year}.csv  (immutable, never modified in place)
        │
        ▼
[Stage]  → load raw into a `staging.nyc311_raw` table (all columns as TEXT — no
            type assumptions at load time), row count + checksum logged
        │
        ▼
[Transform] → Python/Pandas or SQL transform step:
            - parse dates, coerce types
            - apply category mapping lookup (A.3)
            - drop rows with null/invalid lat-lon or unmappable category
            - run each row through the same point-in-polygon ward-resolution
              function the live system uses (reuse, don't reimplement)
            - flag rows where derived ward disagrees with source Borough
              for manual QA sampling
        │
        ▼
[Load]   → bulk insert into `citizens` (synthetic placeholder citizen — see A.5),
            `complaints`, `complaint_status_history` via COPY, batched
            (NOT row-by-row ORM inserts — this is a bulk historical load)
        │
        ▼
[Validate] → row-count reconciliation, category distribution sanity check,
              spot-check N random records against source
```

Idempotency: the whole pipeline is re-runnable — staging table is truncated-and-reloaded per run, production load uses `external_ref` as an upsert key so re-running never duplicates seed data.

### A.5 Synthetic Data Requirement (explicitly allowed by spec)

NYC 311 has **no citizen identity** (by design — it's anonymized). Since `complaints.citizen_id` is `NOT NULL` in our schema, historical seed rows are attached to a small set of **clearly-labeled synthetic "historical-import" citizen records** (e.g. `is_synthetic_seed = true` flag), not real people. This preserves referential integrity without fabricating fake personal citizen accounts as if they were real users. Councillor/worker/rating synthetic data (needed to populate the rest of the workflow for demo/testing) is generated separately in Module 9, seeded from realistic distributions (not random noise) — e.g. rating distributions skewed positive as is typical in real service-rating datasets, resolution times correlated with category/priority the way the NYC data actually shows.

---

## Part B — AI Training Dataset Preprocessing Plan

### B.1 Dataset Roles

| Dataset | Role | Target Classes |
|---|---|---|
| Road Issues Detection Dataset (Kaggle) | Primary pothole/road-damage detector training | pothole, crack, damaged_road, garbage_on_road |
| Urban Issues Dataset (Kaggle) | Broader multi-class urban issue detector | garbage, road_crack, damaged_pole, fallen_tree, infrastructure_damage |
| RAD – Road Anomaly Detection (Kaggle) | Regional fine-tuning for Indian road conditions | road anomalies (India-specific surface/context variation) |

### B.2 Unified Label Schema

The three datasets use different label conventions. Before training, all are normalized to **one unified label set** matching `complaint_categories`:

```
unified_labels = [
  "pothole",
  "road_crack",
  "garbage_dump",
  "broken_streetlight",   # from pole-damage classes
  "damaged_infrastructure", # fallback bucket: broken poles, fallen trees, structural damage
  "water_logging"          # where present in source annotations
]
```

A `label_map.yaml` per source dataset translates its native classes into this unified set — same versioned-lookup principle as A.3, so remapping is a config change, not a retrain-the-pipeline change.

### B.3 Preprocessing Pipeline

```
1. Ingest — download datasets into /data/raw/ai/{dataset_name}/ (images + annotation files,
   whatever format each provides: YOLO txt, COCO json, or folder-per-class)

2. Normalize annotations — convert all three sources into a single COCO-format
   annotation file, using label_map.yaml for class translation

3. Dedup & quality filter — hash-based near-duplicate removal (perceptual hash),
   discard corrupt/unreadable images, discard images below a minimum resolution

4. Split — stratified train/val/test split (e.g. 80/10/10) per unified class,
   stratified so rare classes (e.g. broken_streetlight) aren't starved in val/test

5. Augment (train split only) — standard augmentations appropriate to outdoor/road
   imagery: brightness/contrast jitter, motion blur (simulates phone-camera capture),
   random crop, horizontal flip — NOT augmentations that would distort ground-truth
   geometry needed for detection boxes (no aggressive perspective warp)

6. Export — YOLOv8-format directory structure (images/ + labels/ + data.yaml)
   for the primary detector; a MobileNet/EfficientNet-ready ImageFolder structure
   for the lighter-weight classification-only fallback model (used when the
   YOLO detector is too heavy for a given deployment tier)
```

### B.4 Two-Tier Model Plan (ties to AI Module, Module 13)

| Tier | Model | Task | When Used |
|---|---|---|---|
| Detection | YOLOv8 (fine-tuned on unified dataset) | Bounding-box localization + class, multi-object per image | Primary path — richer signal for priority/severity estimation |
| Classification fallback | MobileNet or EfficientNet-lite | Whole-image single-label classification | Lower-resource deployment tier, or as a fast pre-filter before YOLO |

Both are trained on the **same unified dataset**, just different output heads — avoids maintaining two separate labeled datasets.

### B.5 What This Feeds (forward references)

- **Complaint Image Classification** (Module 13): YOLOv8 inference on citizen-uploaded photo → suggested `category_id` + confidence → stored in `complaints.ai_confidence` and `complaint_images.ai_labels`.
- **Duplicate Detection** (Module 13): combines this classification output with GPS proximity + time window (not purely image-similarity) — feeds `complaint_duplicates`.
- **Priority Prediction**: a lightweight secondary model (or rule-based scorer initially, upgradeable later) combining detected class + bounding-box size (proxy for severity, e.g. pothole area) + historical resolution-time data from the NYC 311 seed.
- **Estimated Resolution Time**: regression against the NYC 311 historical `Created Date`→`Closed Date` deltas, grouped by mapped category — this is why the ETL in Part A must run before this model can be meaningfully trained.

---

## 6. Next Module

**Module 5: GIS Integration** — OpenStreetMap integration for reverse geocoding and road-network context, GeoJSON/KML ward boundary ingestion pipeline, and the point-in-polygon ward-detection service design (the same function referenced in A.4 above).

Say **"approved, proceed to Module 5"**, or flag changes to this ETL/dataset plan first.
