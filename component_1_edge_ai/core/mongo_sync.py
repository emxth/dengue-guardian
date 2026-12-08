import threading
import time
from typing import Any, Dict, Optional
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from config import MONGODB_DB_NAME, MONGODB_URI
from core.db_manager import (
    fetch_unsynced_alerts,
    fetch_unsynced_telemetry,
    mark_alerts_synced,
    mark_telemetry_synced,
)


class MongoEdgePublisher:
    # Singleton MongoDB Atlas publisher with 5s timeout and SQLite store-and-forward queue
    _instance: Optional["MongoEdgePublisher"] = None
    _lock = threading.Lock()

    def __new__(cls):
        # Ensure only one MongoClient connection pool exists across the edge process
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        # Initialize PyMongo client with 5000ms timeout so network drops never block the 10s loop
        if self._initialized:
            return
        self._initialized = True
        self.client: Optional[MongoClient] = None
        self.db = None
        self._worker_started = False

        if not MONGODB_URI:
            print("[MongoSync Warning] MONGODB_URI not set in .env. Running in local SQLite-only mode.")
            return

        try:
            self.client = MongoClient(
                MONGODB_URI,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
                socketTimeoutMS=5000,
            )
            self.db = self.client[MONGODB_DB_NAME]
            print(f"[MongoSync] Singleton client configured for database '{MONGODB_DB_NAME}'.")
        except Exception as exc:
            print(f"[MongoSync Warning] Failed to initialize MongoClient: {exc}")
            self.client = None
            self.db = None

    def _prepare_telemetry_doc(self, row: Dict[str, Any]) -> Dict[str, Any]:
        # Format SQLite telemetry dictionary for BSON insertion into telemetry_records
        doc = dict(row)
        sqlite_id = doc.pop("id", None)
        doc.pop("synced_to_mongo", None)
        doc["edge_sqlite_id"] = sqlite_id
        doc["node_id"] = doc.get("node_id", "RPi-4-Node-01")
        return doc

    def _prepare_alert_doc(self, row: Dict[str, Any]) -> Dict[str, Any]:
        # Format SQLite alert dictionary for BSON insertion into risk_alerts
        doc = dict(row)
        sqlite_id = doc.pop("id", None)
        doc.pop("synced_to_mongo", None)
        doc["edge_sqlite_id"] = sqlite_id
        doc["node_id"] = "RPi-4-Node-01"
        return doc

    def push_telemetry(self, telemetry_dict: Dict[str, Any], sqlite_id: int) -> bool:
        # Attempt immediate single-document upload; leave queued in SQLite if offline
        if self.db is None:
            return False
        try:
            payload = dict(telemetry_dict)
            payload["id"] = sqlite_id
            doc = self._prepare_telemetry_doc(payload)
            self.db["telemetry_records"].insert_one(doc)
            mark_telemetry_synced([sqlite_id])
            return True
        except PyMongoError as exc:
            print(f"[MongoSync] Offline/timeout pushing telemetry #{sqlite_id}; queued in SQLite ({exc.__class__.__name__}).")
            return False

    def push_alert(self, alert_dict: Dict[str, Any], sqlite_id: int) -> bool:
        # Attempt immediate single-alert upload; leave queued in SQLite if offline
        if self.db is None:
            return False
        try:
            payload = dict(alert_dict)
            payload["id"] = sqlite_id
            doc = self._prepare_alert_doc(payload)
            self.db["risk_alerts"].insert_one(doc)
            mark_alerts_synced([sqlite_id])
            return True
        except PyMongoError as exc:
            print(f"[MongoSync] Offline/timeout pushing alert #{sqlite_id}; queued in SQLite ({exc.__class__.__name__}).")
            return False

    def flush_offline_queue(self) -> int:
        # Batch-upload queued SQLite telemetry and alert rows via insert_many when online
        if self.db is None:
            return 0

        flushed_total = 0

        # Flush queued telemetry_logs rows
        pending_telemetry = fetch_unsynced_telemetry(limit=50)
        if pending_telemetry:
            try:
                ids = [row["id"] for row in pending_telemetry]
                docs = [self._prepare_telemetry_doc(row) for row in pending_telemetry]
                self.db["telemetry_records"].insert_many(docs, ordered=False)
                mark_telemetry_synced(ids)
                flushed_total += len(ids)
                print(f"[MongoSync] Flushed {len(ids)} queued telemetry records to MongoDB Atlas.")
            except PyMongoError:
                return flushed_total

        # Flush queued alerts rows
        pending_alerts = fetch_unsynced_alerts(limit=50)
        if pending_alerts:
            try:
                alert_ids = [row["id"] for row in pending_alerts]
                alert_docs = [self._prepare_alert_doc(row) for row in pending_alerts]
                self.db["risk_alerts"].insert_many(alert_docs, ordered=False)
                mark_alerts_synced(alert_ids)
                flushed_total += len(alert_ids)
                print(f"[MongoSync] Flushed {len(alert_ids)} queued risk alerts to MongoDB Atlas.")
            except PyMongoError:
                return flushed_total

        return flushed_total

    def start_background_worker(self, interval_sec: float = 15.0):
        # Launch daemon thread that periodically flushes queued offline records to Atlas
        if self._worker_started or self.db is None:
            return
        self._worker_started = True

        def _worker_loop():
            while True:
                time.sleep(interval_sec)
                self.flush_offline_queue()

        thread = threading.Thread(target=_worker_loop, daemon=True)
        thread.start()
        print(f"[MongoSync] Background store-and-forward worker active (every {interval_sec}s).")