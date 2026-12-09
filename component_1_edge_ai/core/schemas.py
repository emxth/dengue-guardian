from datetime import datetime
from typing import Dict
from pydantic import BaseModel, Field


def default_class_counts() -> Dict[str, int]:
    # Return zeroed counts using clean display labels for the 5 trained classes
    return {
        "Bottle": 0,
        "Tire": 0,
        "Drain Inlet": 0,
        "Coconut Exocarp": 0,
        "Vase": 0,
    }


class DetectedObjects(BaseModel):
    # Store container counts mapped to the 5 trained YOLOv8s classes
    bottle: int = Field(default=0, ge=0, description="Plastic or glass bottles")
    coconut_exocarp: int = Field(default=0, ge=0, description="Discarded coconut shells or husks")
    drain_inlet: int = Field(default=0, ge=0, description="Open or blocked surface drains")
    tire: int = Field(default=0, ge=0, description="Discarded vehicle tires")
    vase: int = Field(default=0, ge=0, description="Flower pots or vases")


class TelemetryRecord(BaseModel):
    # Master Component 1 telemetry contract combining sensors, AI outputs, evidence, and stage timings
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    temperature: float = Field(description="Ambient temperature in Celsius from DHT22")
    humidity: float = Field(description="Relative humidity percentage from DHT22")
    rainfall_mm: float = Field(default=0.0, description="Recent rainfall in mm from Weather API")
    weather_risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    objects: DetectedObjects = Field(default_factory=DetectedObjects)
    total_objects: int = Field(default=0, ge=0)
    per_class_counts: Dict[str, int] = Field(default_factory=default_class_counts)
    avg_confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    evidence_image_url: str = Field(default="/static/evidence/latest_evidence.jpg")
    environmental_breeding_risk: float = Field(default=0.0, ge=0.0, le=1.0)
    risk_level: str = Field(default="Pending")
    sensor_read_ms: float = Field(default=0.0, ge=0.0)
    weather_ai_ms: float = Field(default=0.0, ge=0.0)
    vision_onnx_ms: float = Field(default=0.0, ge=0.0)
    fusion_ms: float = Field(default=0.0, ge=0.0)
    total_cycle_ms: float = Field(default=0.0, ge=0.0)


class FeedbackCreate(BaseModel):
    # Validate PHI field verification feedback submitted from the Detection Evidence modal
    is_accurate: bool = Field(description="True if detections match reality, False if false positives exist")
    false_positive_notes: str = Field(default="", max_length=500)
    phi_id: str = Field(default="PHI-01", max_length=64)