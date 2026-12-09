import threading
import time
from typing import Any, Dict
import psutil
from config import MOCK_HARDWARE
from core.db_manager import fetch_latest_telemetry, get_connection, get_unsynced_queue_count

# Store live sensor states and latest per-stage pipeline timings across threads
_state_lock = threading.Lock()
_runtime_metrics: Dict[str, Any] = {
    "dht22_status": "Simulated" if MOCK_HARDWARE else "Initializing",
    "gps_status": "Simulated" if MOCK_HARDWARE else "Initializing",
    "camera_status": "Simulated" if MOCK_HARDWARE else "Ready",
    "sensor_read_ms": 0.0,
    "weather_ai_ms": 0.0,
    "vision_onnx_ms": 0.0,
    "fusion_ms": 0.0,
    "total_cycle_ms": 0.0,
}


def update_runtime_diagnostics(
    dht22_status: str,
    gps_status: str,
    camera_status: str,
    sensor_read_ms: float,
    weather_ai_ms: float,
    vision_onnx_ms: float,
    fusion_ms: float,
    total_cycle_ms: float,
):
    # Update thread-safe runtime metrics after each edge orchestrator cycle
    with _state_lock:
        _runtime_metrics["dht22_status"] = dht22_status
        _runtime_metrics["gps_status"] = gps_status
        _runtime_metrics["camera_status"] = camera_status
        _runtime_metrics["sensor_read_ms"] = round(sensor_read_ms, 2)
        _runtime_metrics["weather_ai_ms"] = round(weather_ai_ms, 3)
        _runtime_metrics["vision_onnx_ms"] = round(vision_onnx_ms, 2)
        _runtime_metrics["fusion_ms"] = round(fusion_ms, 3)
        _runtime_metrics["total_cycle_ms"] = round(total_cycle_ms, 2)


def get_cpu_temperature_c() -> float:
    # Read Raspberry Pi SoC temperature from Linux thermal sysfs with safe Windows fallback
    try:
        with open("/sys/class/thermal/thermal_zone0/temp", "r", encoding="utf-8") as f:
            return round(float(f.read().strip()) / 1000.0, 1)
    except Exception:
        try:
            temps = psutil.sensors_temperatures()
            if temps:
                for entries in temps.values():
                    if entries:
                        return round(float(entries[0].current), 1)
        except Exception:
            pass
        return 46.5 if MOCK_HARDWARE else 0.0


def measure_db_heartbeat_ms() -> float:
    # Measure SQLite WAL read responsiveness in milliseconds
    start = time.perf_counter()
    try:
        conn = get_connection()
        conn.execute("SELECT 1").fetchone()
        conn.close()
    except Exception:
        return -1.0
    return round((time.perf_counter() - start) * 1000, 2)


def collect_system_health() -> Dict[str, Any]:
    # Gather Raspberry Pi hardware metrics, sensor states, queue count, and stage latencies
    with _state_lock:
        snapshot = dict(_runtime_metrics)

    # Hydrate initial startup health from the last saved SQLite row before Cycle 1 finishes
    if snapshot["total_cycle_ms"] == 0.0:
        latest = fetch_latest_telemetry()
        if latest:
            snapshot["sensor_read_ms"] = latest.get("sensor_read_ms", 0.0)
            snapshot["weather_ai_ms"] = latest.get("weather_ai_ms", 0.0)
            snapshot["vision_onnx_ms"] = latest.get("vision_onnx_ms", 0.0)
            snapshot["fusion_ms"] = latest.get("fusion_ms", 0.0)
            snapshot["total_cycle_ms"] = latest.get("total_cycle_ms", 0.0)
            if not MOCK_HARDWARE:
                snapshot["dht22_status"] = "Online"
                has_fix = latest.get("latitude", 0.0) != 0.0 or latest.get("longitude", 0.0) != 0.0
                snapshot["gps_status"] = "Locked" if has_fix else "No Satellite Fix"

    cpu_temp = get_cpu_temperature_c()
    ram_percent = round(float(psutil.virtual_memory().percent), 1)
    cpu_percent = round(float(psutil.cpu_percent(interval=None)), 1)
    uptime_sec = round(time.time() - psutil.boot_time(), 1)
    heartbeat_ms = measure_db_heartbeat_ms()
    queue_count = get_unsynced_queue_count()

    return {
        "component": "Component 1: Edge AI Mosquito Breeding Risk Assessment System",
        "node_id": "RPi-4-Node-01",
        "status": "online",
        "hardware_mode": "MOCK_SIMULATION" if MOCK_HARDWARE else "PHYSICAL_RASPBERRY_PI",
        "cpu_temp_c": cpu_temp,
        "cpu_usage_percent": cpu_percent,
        "ram_usage_percent": ram_percent,
        "uptime_seconds": uptime_sec,
        "heartbeat_ms": heartbeat_ms,
        "dht22_status": snapshot["dht22_status"],
        "gps_status": snapshot["gps_status"],
        "camera_status": snapshot["camera_status"],
        "sqlite_wal_queue_count": queue_count,
        "latest_latencies": {
            "sensor_read_ms": snapshot["sensor_read_ms"],
            "weather_ai_ms": snapshot["weather_ai_ms"],
            "vision_onnx_ms": snapshot["vision_onnx_ms"],
            "fusion_ms": snapshot["fusion_ms"],
            "total_cycle_ms": snapshot["total_cycle_ms"],
        },
    }