from datetime import datetime
import json
import sqlite3
from typing import Any, Dict, List, Optional
from config import DATABASE_PATH
from core.schemas import TelemetryRecord, default_class_counts


def get_connection():
    # Open a SQLite connection configured with WAL mode for concurrent reads and writes
    conn = sqlite3.connect(DATABASE_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def initialize_schema():
    # Create telemetry_logs, alerts, and detection_feedback tables if they do not exist
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS telemetry_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            temperature REAL NOT NULL,
            humidity REAL NOT NULL,
            rainfall_mm REAL NOT NULL,
            weather_risk_score REAL NOT NULL,
            object_counts TEXT NOT NULL,
            total_objects INTEGER NOT NULL DEFAULT 0,
            per_class_counts TEXT NOT NULL DEFAULT '{}',
            avg_confidence REAL NOT NULL DEFAULT 0.0,
            evidence_image_url TEXT NOT NULL DEFAULT '/static/evidence/latest_evidence.jpg',
            environmental_breeding_risk REAL NOT NULL,
            risk_level TEXT NOT NULL,
            sensor_read_ms REAL NOT NULL DEFAULT 0.0,
            weather_ai_ms REAL NOT NULL DEFAULT 0.0,
            vision_onnx_ms REAL NOT NULL DEFAULT 0.0,
            fusion_ms REAL NOT NULL DEFAULT 0.0,
            total_cycle_ms REAL NOT NULL DEFAULT 0.0,
            synced_to_mongo INTEGER NOT NULL DEFAULT 0
        )
    """)

    # Create alerts table to store Medium and High breeding risk warnings for display
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            zone_name TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            risk_level TEXT NOT NULL,
            risk_score REAL NOT NULL,
            object_count INTEGER NOT NULL DEFAULT 0,
            summary TEXT NOT NULL,
            synced_to_mongo INTEGER NOT NULL DEFAULT 0
        )
    """)

    # Create detection_feedback table to store PHI visual verification reviews
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS detection_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            is_accurate INTEGER NOT NULL,
            false_positive_notes TEXT NOT NULL DEFAULT '',
            phi_id TEXT NOT NULL DEFAULT 'PHI-01'
        )
    """)

    # Apply non-destructive column additions if upgrading an existing database file
    migrations = [
        "ALTER TABLE telemetry_logs ADD COLUMN total_objects INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE telemetry_logs ADD COLUMN per_class_counts TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE telemetry_logs ADD COLUMN avg_confidence REAL NOT NULL DEFAULT 0.0",
        "ALTER TABLE telemetry_logs ADD COLUMN evidence_image_url TEXT NOT NULL DEFAULT '/static/evidence/latest_evidence.jpg'",
        "ALTER TABLE telemetry_logs ADD COLUMN sensor_read_ms REAL NOT NULL DEFAULT 0.0",
        "ALTER TABLE telemetry_logs ADD COLUMN weather_ai_ms REAL NOT NULL DEFAULT 0.0",
        "ALTER TABLE telemetry_logs ADD COLUMN vision_onnx_ms REAL NOT NULL DEFAULT 0.0",
        "ALTER TABLE telemetry_logs ADD COLUMN fusion_ms REAL NOT NULL DEFAULT 0.0",
        "ALTER TABLE telemetry_logs ADD COLUMN total_cycle_ms REAL NOT NULL DEFAULT 0.0",
        "ALTER TABLE telemetry_logs ADD COLUMN synced_to_mongo INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE alerts ADD COLUMN synced_to_mongo INTEGER NOT NULL DEFAULT 0",
    ]
    for stmt in migrations:
        try:
            cursor.execute(stmt)
        except sqlite3.OperationalError:
            pass

    # Mark pre-existing historical rows as synced so initial startup only queues new records
    cursor.execute("UPDATE telemetry_logs SET synced_to_mongo = 1 WHERE id < (SELECT COALESCE(MAX(id), 0) FROM telemetry_logs)")
    cursor.execute("UPDATE alerts SET synced_to_mongo = 1 WHERE id < (SELECT COALESCE(MAX(id), 0) FROM alerts)")

    conn.commit()
    conn.close()


def insert_telemetry(record: TelemetryRecord) -> int:
    # Persist a validated Pydantic telemetry record into SQLite WAL storage and return its row ID
    conn = get_connection()
    cursor = conn.cursor()

    objects_json = record.objects.model_dump_json()
    per_class_json = json.dumps(record.per_class_counts)

    cursor.execute("""
        INSERT INTO telemetry_logs (
            timestamp, latitude, longitude, temperature, humidity,
            rainfall_mm, weather_risk_score, object_counts, total_objects,
            per_class_counts, avg_confidence, evidence_image_url,
            environmental_breeding_risk, risk_level,
            sensor_read_ms, weather_ai_ms, vision_onnx_ms, fusion_ms, total_cycle_ms,
            synced_to_mongo
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
    """, (
        record.timestamp.isoformat(),
        record.latitude,
        record.longitude,
        record.temperature,
        record.humidity,
        record.rainfall_mm,
        record.weather_risk_score,
        objects_json,
        record.total_objects,
        per_class_json,
        record.avg_confidence,
        record.evidence_image_url,
        record.environmental_breeding_risk,
        record.risk_level,
        record.sensor_read_ms,
        record.weather_ai_ms,
        record.vision_onnx_ms,
        record.fusion_ms,
        record.total_cycle_ms,
    ))

    row_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return row_id


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    # Convert a raw SQLite telemetry row into a clean dictionary for API responses and cloud sync
    objects_dict = json.loads(row["object_counts"])
    raw_per_class = json.loads(row["per_class_counts"] or "{}")
    normalized_counts = default_class_counts()
    for key in normalized_counts:
        normalized_counts[key] = int(raw_per_class.get(key, 0))

    total_objs = row["total_objects"] if row["total_objects"] else sum(objects_dict.values())

    return {
        "id": row["id"],
        "node_id": "RPi-4-Node-01",
        "timestamp": row["timestamp"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "temperature": row["temperature"],
        "humidity": row["humidity"],
        "rainfall_mm": row["rainfall_mm"],
        "weather_risk_score": row["weather_risk_score"],
        "objects": objects_dict,
        "total_objects": total_objs,
        "per_class_counts": normalized_counts,
        "avg_confidence": float(row["avg_confidence"] or 0.0),
        "evidence_image_url": row["evidence_image_url"] or "/static/evidence/latest_evidence.jpg",
        "environmental_breeding_risk": row["environmental_breeding_risk"],
        "risk_level": row["risk_level"],
        "sensor_read_ms": float(row["sensor_read_ms"] or 0.0),
        "weather_ai_ms": float(row["weather_ai_ms"] or 0.0),
        "vision_onnx_ms": float(row["vision_onnx_ms"] or 0.0),
        "fusion_ms": float(row["fusion_ms"] or 0.0),
        "total_cycle_ms": float(row["total_cycle_ms"] or 0.0),
    }


def fetch_latest_telemetry() -> Optional[Dict[str, Any]]:
    # Fetch the newest telemetry and risk assessment record
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM telemetry_logs ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    conn.close()

    if row is None:
        return None
    return _row_to_dict(row)


def fetch_telemetry_history(limit: int = 20) -> List[Dict[str, Any]]:
    # Fetch the most recent N telemetry records ordered newest first
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM telemetry_logs ORDER BY id DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()

    return [_row_to_dict(r) for r in rows]


def insert_alert(
    zone_name: str,
    latitude: float,
    longitude: float,
    risk_level: str,
    risk_score: float,
    object_count: int,
    summary: str,
) -> int:
    # Insert a new breeding risk alert into SQLite and return its generated ID
    conn = get_connection()
    cursor = conn.cursor()
    ts = datetime.utcnow().isoformat()
    cursor.execute("""
        INSERT INTO alerts (
            timestamp, zone_name, latitude, longitude,
            risk_level, risk_score, object_count, summary, synced_to_mongo
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
    """, (ts, zone_name, latitude, longitude, risk_level, risk_score, object_count, summary))
    alert_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return alert_id


def fetch_alerts(risk_level: Optional[str] = None) -> List[Dict[str, Any]]:
    # Retrieve breeding risk alerts filtered optionally by High or Medium severity
    conn = get_connection()
    cursor = conn.cursor()

    query = "SELECT * FROM alerts WHERE 1=1"
    params: List[Any] = []

    if risk_level and risk_level.lower() != "all":
        query += " AND LOWER(risk_level) = ?"
        params.append(risk_level.lower())

    query += " ORDER BY id DESC LIMIT 50"
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()

    return [dict(r) for r in rows]


def insert_detection_feedback(is_accurate: bool, false_positive_notes: str, phi_id: str) -> Dict[str, Any]:
    # Persist PHI detection accuracy review into the detection_feedback table
    conn = get_connection()
    cursor = conn.cursor()
    ts = datetime.utcnow().isoformat()
    cursor.execute("""
        INSERT INTO detection_feedback (timestamp, is_accurate, false_positive_notes, phi_id)
        VALUES (?, ?, ?, ?)
    """, (ts, int(is_accurate), false_positive_notes, phi_id))
    feedback_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return {
        "id": feedback_id,
        "timestamp": ts,
        "is_accurate": is_accurate,
        "false_positive_notes": false_positive_notes,
        "phi_id": phi_id,
    }


def fetch_unsynced_telemetry(limit: int = 50) -> List[Dict[str, Any]]:
    # Retrieve telemetry rows waiting in the local SQLite WAL queue for MongoDB upload
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM telemetry_logs WHERE synced_to_mongo = 0 ORDER BY id ASC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def mark_telemetry_synced(record_ids: List[int]):
    # Mark uploaded telemetry rows as synced so they are not re-sent
    if not record_ids:
        return
    conn = get_connection()
    placeholders = ",".join("?" for _ in record_ids)
    conn.execute(f"UPDATE telemetry_logs SET synced_to_mongo = 1 WHERE id IN ({placeholders})", record_ids)
    conn.commit()
    conn.close()


def fetch_unsynced_alerts(limit: int = 50) -> List[Dict[str, Any]]:
    # Retrieve alert rows waiting in the local SQLite WAL queue for MongoDB upload
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM alerts WHERE synced_to_mongo = 0 ORDER BY id ASC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def mark_alerts_synced(alert_ids: List[int]):
    # Mark uploaded alert rows as synced so they are not re-sent
    if not alert_ids:
        return
    conn = get_connection()
    placeholders = ",".join("?" for _ in alert_ids)
    conn.execute(f"UPDATE alerts SET synced_to_mongo = 1 WHERE id IN ({placeholders})", alert_ids)
    conn.commit()
    conn.close()


def get_unsynced_queue_count() -> int:
    # Return the exact count of queued telemetry and alert records awaiting MongoDB sync
    conn = get_connection()
    cursor = conn.cursor()
    t_count = cursor.execute("SELECT COUNT(*) FROM telemetry_logs WHERE synced_to_mongo = 0").fetchone()[0]
    a_count = cursor.execute("SELECT COUNT(*) FROM alerts WHERE synced_to_mongo = 0").fetchone()[0]
    conn.close()
    return int(t_count + a_count)