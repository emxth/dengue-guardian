import argparse
from datetime import datetime
import threading
import time
import psutil
import uvicorn
from ai_modules.risk_fusion import DecisionFusionEngine
from ai_modules.weather_ai import WeatherAIEngine
from ai_modules.yolo_vision import YOLOVisionEngine
from config import CAMERA_CAPTURE_INTERVAL, MOCK_HARDWARE
from core.api_client import app, export_shared_contract
from core.db_manager import initialize_schema, insert_alert, insert_telemetry
from core.diagnostics import update_runtime_diagnostics
from core.mongo_sync import MongoEdgePublisher
from core.schemas import TelemetryRecord, default_class_counts
from core.weather_api import fetch_rainfall
from hal.camera_driver import capture_frame
from hal.dht22_driver import read_dht22
from hal.gps_driver import get_location


def start_api_server(host: str = "0.0.0.0", port: int = 8000):
    # Run the FastAPI telemetry server in a background daemon thread
    uvicorn.run(app, host=host, port=port, log_level="warning")


def run_edge_orchestrator(max_cycles: int = 0, interval_sec: float = 10.0):
    # Main dual-interval execution loop for Component 1 on the Raspberry Pi 4
    print("======================================================================")
    print("  DENGUE GUARDIAN - COMPONENT 1: EDGE AI RISK ASSESSMENT SYSTEM")
    print(f"  Mode: {'MOCK HARDWARE (Workstation)' if MOCK_HARDWARE else 'PHYSICAL RASPBERRY PI 4'}")
    print("======================================================================\n")

    # Prime psutil CPU baseline, initialize SQLite WAL schema, and start MongoDB sync worker
    psutil.cpu_percent(interval=None)
    initialize_schema()
    export_shared_contract()
    mongo_publisher = MongoEdgePublisher()
    mongo_publisher.start_background_worker(interval_sec=15.0)

    # Load and warm up all three Edge AI modules with 0.50 confidence threshold
    yolo_engine = YOLOVisionEngine(conf_threshold=0.50)
    weather_engine = WeatherAIEngine()
    fusion_engine = DecisionFusionEngine()

    # Launch FastAPI server in background thread
    api_thread = threading.Thread(target=start_api_server, daemon=True)
    api_thread.start()
    print("[API Server] FastAPI running at http://127.0.0.1:8000 (Docs: http://127.0.0.1:8000/docs)\n")

    # Track cached YOLO detections and last alerted tier across cycles
    last_camera_capture_time = 0.0
    cached_detected_objects = None
    cached_vision_meta = {
        "total_objects": 0,
        "per_class_counts": default_class_counts(),
        "avg_confidence": 0.0,
        "evidence_image_url": "/static/evidence/latest_evidence.jpg",
    }
    cached_yolo_ms = 0.0
    last_alert_tier = "Low"

    cycle = 0
    try:
        while True:
            cycle += 1
            cycle_start = time.perf_counter()
            current_time = time.time()
            print(f"--- [Edge Cycle #{cycle}] ---")

            # Step A: Measure sensor polling duration across DHT22, GPS, and OpenWeather API
            sensor_start = time.perf_counter()
            temp, hum = read_dht22()
            lat, lon = get_location()
            rainfall = fetch_rainfall(lat, lon)
            sensor_read_ms = round((time.perf_counter() - sensor_start) * 1000, 2)

            # Determine live hardware health status labels for each peripheral
            dht22_status = "Simulated" if MOCK_HARDWARE else ("Online" if temp is not None and hum is not None else "Read Error")
            gps_status = "Simulated" if MOCK_HARDWARE else ("Locked" if (lat != 0.0 or lon != 0.0) else "No Satellite Fix")
            camera_status = "Simulated" if MOCK_HARDWARE else "Active"

            # Skip cycle safely if DHT22 experiences a transient read dropout
            if temp is None or hum is None:
                update_runtime_diagnostics(
                    dht22_status=dht22_status,
                    gps_status=gps_status,
                    camera_status=camera_status,
                    sensor_read_ms=sensor_read_ms,
                    weather_ai_ms=0.0,
                    vision_onnx_ms=cached_yolo_ms,
                    fusion_ms=0.0,
                    total_cycle_ms=round((time.perf_counter() - cycle_start) * 1000, 2),
                )
                print("[Warning] DHT22 read failed this cycle. Retrying next cycle...")
                time.sleep(2.5)
                continue

            # Step B: Run Module 1 Weather AI suitability prediction
            weather_score, weather_ms = weather_engine.predict_suitability(temp, hum, rainfall)

            # Step C: Run Module 2 YOLO ONNX inference and save annotated evidence image every 60s
            if current_time - last_camera_capture_time >= CAMERA_CAPTURE_INTERVAL:
                print("  [Vision] Interval reached. Capturing frame and running YOLO inference...")
                frame = capture_frame()
                cached_detected_objects, cached_vision_meta, cached_yolo_ms = yolo_engine.detect_and_annotate(frame)
                last_camera_capture_time = current_time
                vision_status = "Fresh Inference"
            else:
                vision_status = "Cached"

            # Step D: Run Module 3 Multi-Modal Decision Fusion
            fused_risk, risk_level, fusion_ms = fusion_engine.evaluate_risk(
                weather_risk_score=weather_score,
                objects=cached_detected_objects,
                mode="fusion",
            )

            total_cycle_ms = round((time.perf_counter() - cycle_start) * 1000, 2)

            # Update shared runtime diagnostics for /api/v1/health
            update_runtime_diagnostics(
                dht22_status=dht22_status,
                gps_status=gps_status,
                camera_status=camera_status,
                sensor_read_ms=sensor_read_ms,
                weather_ai_ms=weather_ms,
                vision_onnx_ms=cached_yolo_ms,
                fusion_ms=fusion_ms,
                total_cycle_ms=total_cycle_ms,
            )

            # Step E: Validate payload with Pydantic, persist to SQLite WAL, and push to MongoDB
            record = TelemetryRecord(
                latitude=lat,
                longitude=lon,
                temperature=temp,
                humidity=hum,
                rainfall_mm=rainfall,
                weather_risk_score=weather_score,
                objects=cached_detected_objects,
                total_objects=cached_vision_meta["total_objects"],
                per_class_counts=cached_vision_meta["per_class_counts"],
                avg_confidence=cached_vision_meta["avg_confidence"],
                evidence_image_url=cached_vision_meta["evidence_image_url"],
                environmental_breeding_risk=fused_risk,
                risk_level=risk_level,
                sensor_read_ms=sensor_read_ms,
                weather_ai_ms=weather_ms,
                vision_onnx_ms=cached_yolo_ms,
                fusion_ms=fusion_ms,
                total_cycle_ms=total_cycle_ms,
            )
            telemetry_id = insert_telemetry(record)

            telemetry_payload = record.model_dump()
            telemetry_payload["timestamp"] = record.timestamp.isoformat()
            telemetry_payload["node_id"] = "RPi-4-Node-01"
            cloud_synced = mongo_publisher.push_telemetry(telemetry_payload, telemetry_id)

            # Generate an alert automatically on Medium/High risk and push to MongoDB risk_alerts
            if risk_level.lower() in ("medium", "high") and (
                vision_status == "Fresh Inference" or risk_level != last_alert_tier
            ):
                total_objs = cached_vision_meta["total_objects"]
                summary = (
                    f"{risk_level} suitability ({round(weather_score * 100)}%) + "
                    f"{total_objs} potential breeding containers identified in Kaduwela Zone."
                )
                alert_id = insert_alert(
                    zone_name="Kaduwela MOH Zone",
                    latitude=lat,
                    longitude=lon,
                    risk_level=risk_level,
                    risk_score=round(fused_risk * 100, 1),
                    object_count=total_objs,
                    summary=summary,
                )
                alert_payload = {
                    "timestamp": datetime.utcnow().isoformat(),
                    "zone_name": "Kaduwela MOH Zone",
                    "latitude": lat,
                    "longitude": lon,
                    "risk_level": risk_level,
                    "risk_score": round(fused_risk * 100, 1),
                    "object_count": total_objs,
                    "summary": summary,
                }
                mongo_publisher.push_alert(alert_payload, alert_id)
                print(f"  [Alert] Generated #{alert_id} ({risk_level} Breeding Risk)")
            last_alert_tier = risk_level

            # Print concise field telemetry and cloud sync status log
            sync_label = "MongoDB Synced" if cloud_synced else "Queued in SQLite WAL"
            print(f"  Location   : ({lat}, {lon}) [{gps_status}]")
            print(f"  Environment: Temp={temp}°C | Humidity={hum}% | Rainfall={rainfall}mm (Sensors: {sensor_read_ms} ms)")
            print(f"  Weather AI : Suitability={weather_score:.4f} ({weather_ms} ms)")
            print(
                f"  YOLO Vision: {cached_vision_meta['per_class_counts']} | "
                f"AvgConf={cached_vision_meta['avg_confidence']}% ({cached_yolo_ms} ms) [{vision_status}]"
            )
            print(f"  Final Risk : Score={fused_risk:.4f} | Tier=[{risk_level}] | Cloud=[{sync_label}] (Total: {total_cycle_ms} ms)\n")

            if max_cycles > 0 and cycle >= max_cycles:
                print(f"[Orchestrator] Completed {max_cycles} target cycles. Exiting cleanly.")
                break

            time.sleep(interval_sec)

    except KeyboardInterrupt:
        print("\n[Orchestrator] Shutdown signal received. Stopping Component 1 cleanly.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Component 1 Edge AI Orchestrator")
    parser.add_argument("--cycles", type=int, default=0, help="Number of cycles to run (0 for infinite)")
    parser.add_argument("--interval", type=float, default=10.0, help="Seconds between cycles")
    args = parser.parse_args()

    run_edge_orchestrator(max_cycles=args.cycles, interval_sec=args.interval)