"""
ai_service/app/inference.py

Wraps the YOLOv8 detector trained per Module 4's unified label schema
(pothole, road_crack, garbage_dump, broken_streetlight, damaged_infrastructure,
water_logging). Falls back to a lightweight heuristic classifier if model
weights aren't present — this lets the service boot and the API contract
stay usable in any environment (including this one, which has neither
network access nor trained weights), rather than crashing on import.

Swap in real trained weights by setting MODEL_WEIGHTS_PATH to a .pt file
produced by the training pipeline described in Module 4, Part B.
"""

import os
from pathlib import Path

MODEL_WEIGHTS_PATH = os.environ.get("MODEL_WEIGHTS_PATH", "/models/road_issues_yolov8.pt")

UNIFIED_LABELS = [
    "pothole", "road_crack", "garbage_dump",
    "broken_streetlight", "damaged_infrastructure", "water_logging",
]

# Maps a detected label to a priority hint — a real deployment would refine
# this using the bounding-box-area severity proxy described in Module 4,
# section B.5, once a trained model actually returns boxes.
LABEL_TO_PRIORITY = {
    "pothole": "HIGH",
    "road_crack": "MEDIUM",
    "garbage_dump": "MEDIUM",
    "broken_streetlight": "MEDIUM",
    "damaged_infrastructure": "HIGH",
    "water_logging": "CRITICAL",
}


class InferenceResult:
    def __init__(self, label: str, confidence: float):
        self.label = label
        self.confidence = confidence

    @property
    def priority(self) -> str:
        return LABEL_TO_PRIORITY.get(self.label, "MEDIUM")


class YOLOClassifier:
    """Real path: loads a YOLOv8 model via ultralytics. Used when weights exist."""

    def __init__(self, weights_path: str):
        from ultralytics import YOLO  # imported lazily — heavy dependency, only needed on this path

        self.model = YOLO(weights_path)

    def predict(self, image_bytes: bytes) -> InferenceResult:
        import io

        from PIL import Image

        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        results = self.model.predict(image, verbose=False)
        if not results or len(results[0].boxes) == 0:
            return InferenceResult(label="damaged_infrastructure", confidence=0.3)

        best_box = max(results[0].boxes, key=lambda b: float(b.conf[0]))
        label_idx = int(best_box.cls[0])
        label = self.model.names.get(label_idx, "damaged_infrastructure")
        confidence = float(best_box.conf[0])
        return InferenceResult(label=label, confidence=confidence)


class HeuristicFallbackClassifier:
    """
    No-weights fallback: NOT a real classifier — returns a low-confidence
    default so the pipeline (and the graceful-degradation path in the
    backend's ai_client.py) is exercised honestly rather than faking
    high-confidence results. This is what runs in this sandbox and in any
    fresh deployment before a trained model is dropped in.
    """

    def predict(self, image_bytes: bytes) -> InferenceResult:
        return InferenceResult(label="damaged_infrastructure", confidence=0.25)


def get_classifier():
    if Path(MODEL_WEIGHTS_PATH).exists():
        try:
            return YOLOClassifier(MODEL_WEIGHTS_PATH)
        except Exception:
            # Corrupt/incompatible weights file — degrade rather than crash the service.
            return HeuristicFallbackClassifier()
    return HeuristicFallbackClassifier()
