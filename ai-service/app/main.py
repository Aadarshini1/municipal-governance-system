"""
ai_service/app/main.py

Standalone FastAPI service (Module 2's architecture: a separate deployable
from the core API, since it has different scaling/deployment needs). The
core backend's app/modules/complaints/ai_client.py is the caller-side
counterpart to this /classify endpoint.

Run: uvicorn app.main:app --host 0.0.0.0 --port 8100
"""

from fastapi import FastAPI, File, Form, UploadFile

from app.inference import get_classifier

app = FastAPI(title="Municipal AI Inference Service", version="1.0.0")

_classifier = get_classifier()


@app.get("/health")
async def health():
    return {"status": "ok", "classifier": type(_classifier).__name__}


@app.post("/classify")
async def classify(
    image: UploadFile = File(...),
    description: str = Form(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
):
    """
    Returns category hint, confidence, priority, a short AI-generated
    summary, and duplicate candidate ids.

    NOTE on duplicate_candidate_ids: real duplicate detection needs a
    read path into the core backend's `complaints` table (GPS proximity +
    same category + time window, per Module 4 section B.5 and the backend's
    ComplaintRepository.find_nearby_same_category). That cross-service read
    path (either a direct read replica connection or a callback API) isn't
    wired in this reference implementation — returned as an empty list here,
    honestly, rather than faking a result.
    """
    image_bytes = await image.read()
    result = _classifier.predict(image_bytes)

    summary = _generate_summary(label=result.label, description=description)

    return {
        "category": result.label,
        "confidence": round(result.confidence, 3),
        "priority": result.priority,
        "summary": summary,
        "duplicate_candidate_ids": [],
    }


def _generate_summary(*, label: str, description: str) -> str:
    """
    Lightweight extractive summary (not an LLM call) — takes the first
    sentence of the citizen's description and prefixes it with the detected
    category. Kept simple and dependency-light since the label + first
    sentence already carries the operationally useful signal a councillor
    needs at a glance; swap for a small text-generation model later if
    richer summaries are needed.
    """
    first_sentence = description.strip().split(".")[0][:160]
    label_readable = label.replace("_", " ").capitalize()
    return f"{label_readable} reported: {first_sentence}."
