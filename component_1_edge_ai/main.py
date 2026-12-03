import argparse
import threading
import time
import uvicorn
from ai_modules.risk_fusion import DecisionFusionEngine
from ai_modules.weather_ai import WeatherAIEngine
from ai_modules.yolo_vision import YOLOVisionEngine
from config import CAMERA_CAPTURE_INTERVAL, MOCK_HARDWARE
from core.api_client import app, export_shared_contract
from core.db_manager import initialize_schema, insert_telemetry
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

    # Initialize SQLite WAL schema and export updated JSON contract
    initialize_schema()
    export_shared_contract()

    # Load and warm up all three Edge AI modules
    yolo_engine = YOLOVisionEngine(conf_threshold=0.25)
    weather_engine = WeatherAIEngine()
    fusion_engine = DecisionFusionEngine()

    # Launch FastAPI server in background thread
    api_thread = threading.Thread(target=start_api_server, daemon=True)
    api_thread.start()
    print("[API Server] FastAPI running at http://127.0.0.1:8000 (Docs: http://127.0.0.1:8000/docs)\n")

    # Track cached YOLO detections and evidence metadata between vision cycles
    last_camera_capture_time = 0.0
    cached_detected_objects = None
    cached_vision_meta = {
        "total_objects": 0,
        "per_class_counts": default_class_counts(),
        "avg_confidence": 0.0,
        "evidence_image_url": "/static/evidence/latest_evidence.jpg",
    }
    cached_yolo_ms = 0.0

    cycle = 0
    try:
        while True:
            cycle += 1
            cycle_start = time.perf_counter()
            current_time = time.time()
            print(f"--- [Edge Cycle #{cycle}] ---")

            # Read local DHT22, GPS, and external rainfall via HAL
            temp, hum = read_dht22()
            lat, lon = get_location()
            rainfall = fetch_rainfall(lat, lon)

            # Skip cycle safely if DHT22 experiences a transient read dropout
            if temp is None or hum is None:
                print("[Warning] DHT22 read failed this cycle. Retrying next cycle...")
                time.sleep(2.5)
                continue

            # Run Module 1 Weather AI suitability prediction
            weather_score, weather_ms = weather_engine.predict_suitability(temp, hum, rainfall)

            # Run Module 2 YOLO ONNX inference and save annotated evidence image every 60s
            if current_time - last_camera_capture_time >= CAMERA_CAPTURE_INTERVAL:
                print("  [Vision] Interval reached. Capturing frame and running YOLO inference...")
                frame = capture_frame()
                cached_detected_objects, cached_vision_meta, cached_yolo_ms = yolo_engine.detect_and_annotate(frame)
                last_camera_capture_time = current_time
                vision_status = "Fresh Inference"
            else:
                vision_status = "Cached"

            # Run Module 3 Multi-Modal Decision Fusion
            fused_risk, risk_level, fusion_ms = fusion_engine.evaluate_risk(
                weather_risk_score=weather_score,
                objects=cached_detected_objects,
                mode="fusion",
            )

            # Validate payload with Pydantic and persist to SQLite WAL database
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
            )
            insert_telemetry(record)

            total_cycle_ms = round((time.perf_counter() - cycle_start) * 1000, 2)

            # Print concise field telemetry log
            print(f"  Location   : ({lat}, {lon})")
            print(f"  Environment: Temp={temp}°C | Humidity={hum}% | Rainfall={rainfall}mm")
            print(f"  Weather AI : Suitability={weather_score:.4f} ({weather_ms} ms)")
            print(
                f"  YOLO Vision: {cached_vision_meta['per_class_counts']} | "
                f"AvgConf={cached_vision_meta['avg_confidence']}% ({cached_yolo_ms} ms) [{vision_status}]"
            )
            print(f"  Final Risk : Score={fused_risk:.4f} | Tier=[{risk_level}] (Total Cycle: {total_cycle_ms} ms)\n")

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