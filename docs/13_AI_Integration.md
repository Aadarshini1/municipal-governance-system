# Module 13: AI Integration

Delivers the separate AI Inference Service designed in Module 2 (section 3) and trained on the unified label schema from Module 4 (Part B).

## What was built
- `ai_service/` — standalone FastAPI deployable (own `Dockerfile`, own `requirements.txt`), **not** part of the `backend/` package, matching Module 2's "separate service from day one" decision.
- `ai_service/app/inference.py` — `YOLOClassifier` (real path, loads a `.pt` weights file via `ultralytics`) with a `HeuristicFallbackClassifier` used when no weights file is present.
- `ai_service/app/main.py` — `POST /classify` endpoint: takes an image + description + GPS, returns category, confidence, priority, a short extractive summary, and duplicate-candidate IDs.

## Honesty about what's real vs. placeholder
- **No trained model weights exist in this environment** — there was no network access to download the Kaggle datasets from Module 4 or train a model. `get_classifier()` correctly falls back to `HeuristicFallbackClassifier`, which returns a fixed low-confidence (`0.25`) result rather than faking a convincing-looking prediction. The **code path, API contract, and integration** (backend's `ai_client.py` ↔ this service's `/classify`) are real and working; the **model itself** is a placeholder pending Module 4's training pipeline actually being run against real GPU compute and the real datasets.
- **Duplicate detection is honestly incomplete.** `duplicate_candidate_ids` is returned as an empty list with a code comment explaining why: real duplicate detection needs this service to read the core backend's `complaints` table (GPS proximity + category + time window — logic that already exists as `ComplaintRepository.find_nearby_same_category` in the backend). That cross-service read path (direct read-replica connection, or a callback API) wasn't built — flagged rather than stubbed with fake IDs that would look real but aren't.
- **Priority scoring is a fixed label→priority lookup table** (`LABEL_TO_PRIORITY`), not yet the bounding-box-area severity model described in Module 4 section B.5 — that refinement needs a model that actually returns boxes with meaningful confidence, which requires real training.

## What would make this real
1. Run Module 4's ETL + preprocessing pipeline against the actual Kaggle datasets (requires network access and compute this sandbox doesn't have).
2. Train YOLOv8 on the unified label set, drop the resulting `.pt` file at `MODEL_WEIGHTS_PATH`.
3. Wire the cross-service duplicate-detection read path.
4. Replace the fixed priority lookup with the bounding-box-area severity model once real boxes are available.
