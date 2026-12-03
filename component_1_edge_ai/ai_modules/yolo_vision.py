import time
from typing import Any, Dict, Tuple
import cv2
import numpy as np
from ultralytics import YOLO
from config import EVIDENCE_DIR, MODELS_DIR
from core.schemas import DetectedObjects

# Map raw YOLO training labels to Pydantic DetectedObjects schema keys
CLASS_NAME_MAPPING = {
    "Bottle": "bottle",
    "Coconut-Exocarp": "coconut_exocarp",
    "Drain-Inlet": "drain_inlet",
    "Tire": "tire",
    "Vase": "vase",
}

# Map raw YOLO training labels to clean UI display names
DISPLAY_NAME_MAPPING = {
    "Bottle": "Bottle",
    "Coconut-Exocarp": "Coconut Exocarp",
    "Drain-Inlet": "Drain Inlet",
    "Tire": "Tire",
    "Vase": "Vase",
}

# Assign distinct BGR colors per class for bounding-box annotations
CLASS_COLORS = {
    "Bottle": (60, 180, 75),
    "Tire": (48, 48, 220),
    "Drain Inlet": (180, 110, 40),
    "Coconut Exocarp": (35, 165, 235),
    "Vase": (185, 175, 25),
}


class YOLOVisionEngine:
    # Manage ONNX/PyTorch YOLO model loading, inference, and bounding-box rendering
    def __init__(self, conf_threshold: float = 0.05):
        self.conf_threshold = conf_threshold
        self.onnx_path = MODELS_DIR / "best.onnx"
        self.pt_path = MODELS_DIR / "best.pt"
        self.evidence_path = EVIDENCE_DIR / "latest_evidence.jpg"
        self.model = None
        self._load_model()

    def _load_model(self):
        # Load the ONNX model first for fast Raspberry Pi CPU inference
        if self.onnx_path.exists():
            print(f"[YOLO] Loading optimized ONNX edge model: {self.onnx_path.name}")
            self.model = YOLO(str(self.onnx_path), task="detect")
        elif self.pt_path.exists():
            print(f"[YOLO] ONNX not found. Loading PyTorch model: {self.pt_path.name}")
            self.model = YOLO(str(self.pt_path), task="detect")
        else:
            print("[YOLO Warning] No model file found in /models. Running in dummy zero-count mode.")
            self.model = None

        # Warm up the ONNX runtime session with a blank 960x960 frame to avoid first-cycle lag
        if self.model is not None:
            dummy_warmup = np.zeros((960, 960, 3), dtype=np.uint8)
            self.model.predict(source=dummy_warmup, imgsz=960, device="cpu", verbose=False)
            print("[YOLO] ONNX Runtime session warmed up and ready.")

    def _save_placeholder_frame(self):
        # Write a fallback status image when no physical camera frame is available
        placeholder = np.zeros((480, 640, 3), dtype=np.uint8)
        placeholder[:] = (42, 32, 24)
        cv2.putText(
            placeholder,
            "No Camera Frame Available",
            (130, 240),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (255, 255, 255),
            2,
        )
        cv2.imwrite(str(self.evidence_path), placeholder)

    def detect_and_annotate(self, frame: np.ndarray) -> Tuple[DetectedObjects, Dict[str, Any], float]:
        # Initialize zeroed schema counts and UI class breakdown
        counts_dict = {
            "bottle": 0,
            "coconut_exocarp": 0,
            "drain_inlet": 0,
            "tire": 0,
            "vase": 0,
        }
        per_class_counts = {
            "Bottle": 0,
            "Tire": 0,
            "Drain Inlet": 0,
            "Coconut Exocarp": 0,
            "Vase": 0,
        }
        evidence_url = "/static/evidence/latest_evidence.jpg"

        # Handle missing frames or missing model weights gracefully
        if frame is None:
            self._save_placeholder_frame()
            meta = {
                "total_objects": 0,
                "per_class_counts": per_class_counts,
                "avg_confidence": 0.0,
                "evidence_image_url": evidence_url,
            }
            return DetectedObjects(**counts_dict), meta, 0.0

        annotated = frame.copy()
        if self.model is None:
            cv2.imwrite(str(self.evidence_path), annotated)
            meta = {
                "total_objects": 0,
                "per_class_counts": per_class_counts,
                "avg_confidence": 0.0,
                "evidence_image_url": evidence_url,
            }
            return DetectedObjects(**counts_dict), meta, 0.0

        # Run YOLOv8 inference at 960x960 resolution on CPU
        start_time = time.perf_counter()
        results = self.model.predict(
            source=frame,
            conf=self.conf_threshold,
            imgsz=960,
            device="cpu",
            verbose=False,
        )
        inference_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Draw bounding boxes, confidence tags, and tally per-class detections
        confidences = []
        result = results[0]
        if result.boxes is not None and len(result.boxes) > 0:
            model_names = result.names
            for box in result.boxes:
                cls_id = int(box.cls[0].item())
                conf_pct = round(float(box.conf[0].item()) * 100, 1)
                raw_name = model_names.get(cls_id, "")

                if raw_name in CLASS_NAME_MAPPING:
                    schema_key = CLASS_NAME_MAPPING[raw_name]
                    display_name = DISPLAY_NAME_MAPPING[raw_name]
                    counts_dict[schema_key] += 1
                    per_class_counts[display_name] += 1
                    confidences.append(conf_pct)

                    # Extract box coordinates and draw rectangle + label banner
                    x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                    color = CLASS_COLORS.get(display_name, (54, 116, 181))
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)

                    label = f"{display_name} {int(round(conf_pct))}%"
                    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
                    tag_y = max(y1 - 6, th + 8)
                    cv2.rectangle(annotated, (x1, tag_y - th - 6), (x1 + tw + 8, tag_y + 2), color, -1)
                    cv2.putText(annotated, label, (x1 + 4, tag_y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

        # Save the annotated JPEG frame to static/evidence for HTTP serving
        cv2.imwrite(str(self.evidence_path), annotated)

        total_objects = sum(per_class_counts.values())
        avg_confidence = round(sum(confidences) / len(confidences), 1) if confidences else 0.0
        meta = {
            "total_objects": total_objects,
            "per_class_counts": per_class_counts,
            "avg_confidence": avg_confidence,
            "evidence_image_url": evidence_url,
        }
        return DetectedObjects(**counts_dict), meta, inference_ms

    def detect_and_count(self, frame: np.ndarray) -> Tuple[DetectedObjects, float]:
        # Preserve backward compatibility for existing test scripts
        detected_objects, _, inference_ms = self.detect_and_annotate(frame)
        return detected_objects, inference_ms