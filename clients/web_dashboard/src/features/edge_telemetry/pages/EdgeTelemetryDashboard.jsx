import React, { useState, useEffect, useCallback } from "react";
import {
  Cpu,
  Wifi,
  Thermometer,
  Activity,
  Navigation,
  Database,
  RefreshCw,
  Zap,
  Server,
} from "lucide-react";
import {
  DEFAULT_EDGE_API_URL,
  fetchLiveEdgeTelemetry,
  getStoredEdgeApiUrl,
  loadCachedWebTelemetry,
  setStoredEdgeApiUrl,
} from "../services/edgeTelemetryApi";

export default function EdgeTelemetryDashboard() {
  const [apiUrl, setApiUrl] = useState(() => getStoredEdgeApiUrl());
  const [urlInput, setUrlInput] = useState(() => getStoredEdgeApiUrl());
  const [health, setHealth] = useState(null);
  const [telemetry, setTelemetry] = useState(null);
  const [isOnline, setIsOnline] = useState(false);
  const [cachedAt, setCachedAt] = useState(null);
  const [isRefreshing, setIsRefreshing] = useState(false);

  // Format ISO timestamp into a concise local clock string
  const formatClockTime = (isoString) => {
    if (!isoString) return "";
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) return "";
    return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  };

  // Poll live Raspberry Pi diagnostics and latest telemetry every 5 seconds
  const loadTelemetry = useCallback(
    async (targetUrl = apiUrl) => {
      setIsRefreshing(true);
      const result = await fetchLiveEdgeTelemetry(targetUrl);
      setIsOnline(result.isOnline);
      setHealth(result.health);
      setTelemetry(result.telemetry);
      setCachedAt(result.cachedAt);
      setTimeout(() => setIsRefreshing(false), 300);
    },
    [apiUrl]
  );

  useEffect(() => {
    // Hydrate from browser cache immediately on mount before first live request completes
    const cached = loadCachedWebTelemetry();
    if (cached) {
      setHealth(cached.health || null);
      setTelemetry(cached.telemetry || null);
      setCachedAt(cached.cachedAt || null);
    }

    loadTelemetry(apiUrl);
    const interval = setInterval(() => loadTelemetry(apiUrl), 5000);
    return () => clearInterval(interval);
  }, [apiUrl, loadTelemetry]);

  // Save updated Raspberry Pi endpoint URL from the inline toolbar input
  const handleApplyEndpoint = (e) => {
    e.preventDefault();
    const saved = setStoredEdgeApiUrl(urlInput);
    setApiUrl(saved);
    setUrlInput(saved);
    loadTelemetry(saved);
  };

  const hasData = Boolean(health || telemetry);
  const cpuTemp = health?.cpu_temp_c ?? 0;
  const ramPercent = health?.ram_usage_percent ?? 0;
  const heartbeatMs = health?.heartbeat_ms ?? 0;
  const walQueueCount = health?.sqlite_wal_queue_count ?? 0;

  const dhtStatus = health?.dht22_status || (isOnline ? "Online" : "Offline");
  const gpsStatus = health?.gps_status || (isOnline ? "Locked" : "Offline");
  const tempVal = telemetry?.temperature;
  const humVal = telemetry?.humidity;
  const latVal = telemetry?.latitude;
  const lngVal = telemetry?.longitude;

  // Read per-stage execution latencies from live health snapshot or latest telemetry row
  const latencies = health?.latest_latencies || telemetry || {};
  const sensorReadMs = Number(latencies.sensor_read_ms ?? 0);
  const weatherAiMs = Number(latencies.weather_ai_ms ?? 0);
  const visionOnnxMs = Number(latencies.vision_onnx_ms ?? 0);
  const fusionMs = Number(latencies.fusion_ms ?? 0);
  const totalCycleMs = Number(latencies.total_cycle_ms ?? 0);

  return (
    <div className="space-y-6">
      {/* Highlighted AI Insight & Endpoint Control Banner */}
      <div className="bg-mintSurface border-l-4 border-primary p-5 rounded-xl space-y-4">
        <div className="flex flex-wrap gap-4 justify-between items-center">
          <div>
            <h3 className="text-lg font-bold text-darkBase">
              Component 1: Edge AI & Raspberry Pi Telemetry
            </h3>
            <p className="text-sm text-textMuted mt-0.5">
              Live Raspberry Pi 4 health, sensor diagnostics, and YOLO ONNX model accuracy
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span
              className={`border px-3.5 py-1.5 rounded-full text-xs font-bold flex items-center gap-1.5 ${
                isOnline
                  ? "bg-surface text-riskCleared border-riskCleared"
                  : hasData
                    ? "bg-amber-50 text-amber-700 border-amber-300"
                    : "bg-rose-50 text-riskHigh border-rose-200"
              }`}
            >
              <Wifi size={14} />
              {isOnline
                ? `Pi Node Online (${health?.node_id || "RPi-4-Node-01"})`
                : hasData
                  ? `Pi Node Offline (Cached ${formatClockTime(cachedAt)})`
                  : "Pi Node Offline"}
            </span>

            <button
              onClick={() => loadTelemetry(apiUrl)}
              className={`bg-primary hover:bg-secondary text-surface px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 transition ${
                isRefreshing ? "opacity-75 cursor-wait" : ""
              }`}
            >
              <RefreshCw size={14} className={isRefreshing ? "animate-spin" : ""} />
              {isRefreshing ? "Syncing..." : "Refresh Telemetry"}
            </button>
          </div>
        </div>

        {/* Inline Edge Node Endpoint Switcher for Localhost Port-Forward vs LAN IP */}
        <form
          onSubmit={handleApplyEndpoint}
          className="flex flex-wrap items-center gap-2 pt-3 border-t border-primary/15"
        >
          <div className="flex items-center gap-1.5 text-xs font-bold text-darkBase mr-1">
            <Server size={14} className="text-primary" />
            <span>Edge API Endpoint:</span>
          </div>
          <input
            type="text"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            placeholder="http://127.0.0.1:8000"
            className="bg-surface border border-borderLight rounded-lg px-3 py-1.5 text-xs font-mono text-darkBase w-64 focus:outline-none focus:border-primary"
          />
          <button
            type="submit"
            className="bg-surface hover:bg-accent/30 text-primary border border-primary/40 px-3 py-1.5 rounded-lg text-xs font-bold transition"
          >
            Connect
          </button>
          <button
            type="button"
            onClick={() => {
              setUrlInput(DEFAULT_EDGE_API_URL);
              const saved = setStoredEdgeApiUrl(DEFAULT_EDGE_API_URL);
              setApiUrl(saved);
              loadTelemetry(saved);
            }}
            className="text-[11px] font-semibold text-textMuted hover:text-primary px-2 py-1"
          >
            Localhost (:8000)
          </button>
          <button
            type="button"
            onClick={() => {
              const lanUrl = "http://192.168.1.137:8000";
              setUrlInput(lanUrl);
              const saved = setStoredEdgeApiUrl(lanUrl);
              setApiUrl(saved);
              loadTelemetry(saved);
            }}
            className="text-[11px] font-semibold text-textMuted hover:text-primary px-2 py-1"
          >
            Pi LAN (.137)
          </button>
        </form>
      </div>

      {/* 4 Core KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
        {/* Card 1: Pi Connection */}
        <div className="bg-surface p-5 rounded-xl border border-borderLight shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <span className="text-xs font-bold uppercase text-textMuted">Pi Connection</span>
            <div className="w-9 h-9 rounded-full bg-mintSurface text-primary flex items-center justify-center">
              <Wifi size={18} />
            </div>
          </div>
          <p className="text-2xl font-extrabold text-darkBase">
            {isOnline ? "Online" : hasData ? "Offline (Cached)" : "Offline"}
          </p>
          <p
            className={`text-xs font-semibold mt-1 ${
              isOnline ? "text-riskCleared" : "text-textMuted"
            }`}
          >
            {hasData ? `DB Heartbeat: ${Number(heartbeatMs).toFixed(2)}ms • ${isOnline ? "Active" : "Cached"}` : "Awaiting Edge Node"}
          </p>
        </div>

        {/* Card 2: Raspberry Pi Health */}
        <div className="bg-surface p-5 rounded-xl border border-borderLight shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-bold uppercase text-textMuted">Raspberry Pi Health</span>
              <div className="w-9 h-9 rounded-full bg-accent/40 text-primary flex items-center justify-center">
                <Cpu size={18} />
              </div>
            </div>
            <div className="flex items-baseline gap-1.5">
              <p className="text-2xl font-extrabold text-darkBase">
                {health ? `${Number(cpuTemp).toFixed(1)}°C` : "--"}
              </p>
              <p className="text-xl font-bold text-slate-300">/</p>
              <p className="text-2xl font-extrabold text-darkBase">
                {health ? `${Number(ramPercent).toFixed(1)}%` : "--"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 mt-3">
            <span className="bg-blue-50 text-blue-600 border border-blue-100 px-2 py-0.5 rounded text-[10px] font-black tracking-wider uppercase">
              CPU Temp
            </span>
            <span className="bg-purple-50 text-purple-600 border border-purple-100 px-2 py-0.5 rounded text-[10px] font-black tracking-wider uppercase">
              RAM
            </span>
            <span className="text-[10px] text-slate-400 font-bold ml-auto border-b border-dashed border-slate-300">
              Pi 4B
            </span>
          </div>
        </div>

        {/* Card 3: Sensor Status */}
        <div className="bg-surface p-5 rounded-xl border border-borderLight shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-bold uppercase text-textMuted">Sensor Status</span>
              <div className="w-9 h-9 rounded-full bg-mintSurface text-primary flex items-center justify-center">
                <Thermometer size={18} />
              </div>
            </div>
            <p className="text-2xl font-extrabold text-darkBase">
              {telemetry
                ? `${Number(tempVal ?? 0).toFixed(1)}°C • ${Number(humVal ?? 0).toFixed(0)}%`
                : "-- • --"}
            </p>
          </div>
          <p className="text-xs font-semibold text-riskCleared mt-3">
            DHT22 ({dhtStatus}) & NEO-6M ({gpsStatus})
          </p>
        </div>

        {/* Card 4: AI Model Accuracy (Static Benchmark) */}
        <div className="bg-surface p-5 rounded-xl border border-borderLight shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-bold uppercase text-textMuted">Vision Accuracy</span>
              <div className="w-9 h-9 rounded-full bg-accent/40 text-primary flex items-center justify-center">
                <Activity size={18} />
              </div>
            </div>
            <p className="text-2xl font-extrabold text-darkBase">91.9% mAP</p>
          </div>
          <p className="text-xs font-semibold text-secondary mt-3">
            YOLOv8s ONNX Format (5 Classes)
          </p>
        </div>
      </div>

      {/* Detailed Diagnostics Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Hardware & Peripheral Diagnostics */}
        <div className="bg-surface p-6 rounded-xl border border-borderLight shadow-sm">
          <h4 className="text-base font-bold text-darkBase mb-4">
            Edge Sensor & Storage Diagnostics
          </h4>
          <div className="space-y-3">
            <div className="flex items-center justify-between p-3 bg-background rounded-lg border border-borderLight">
              <div className="flex items-center gap-3">
                <Thermometer size={18} className="text-primary" />
                <div>
                  <p className="text-sm font-bold text-darkBase">DHT22 Microclimate Sensor</p>
                  <p className="text-xs text-textMuted">GPIO Telemetry Stream</p>
                </div>
              </div>
              <span className="bg-mintSurface text-riskCleared px-2.5 py-1 rounded-full text-xs font-bold">
                {telemetry
                  ? `${dhtStatus} (${Number(tempVal ?? 0).toFixed(1)}°C / ${Number(humVal ?? 0).toFixed(1)}% RH)`
                  : dhtStatus}
              </span>
            </div>

            <div className="flex items-center justify-between p-3 bg-background rounded-lg border border-borderLight">
              <div className="flex items-center gap-3">
                <Navigation size={18} className="text-primary" />
                <div>
                  <p className="text-sm font-bold text-darkBase">NEO-6M GPS / GLONASS Module</p>
                  <p className="text-xs text-textMuted">NMEA Sentence Stream ({gpsStatus})</p>
                </div>
              </div>
              <span className="bg-mintSurface text-riskCleared px-2.5 py-1 rounded-full text-xs font-bold">
                {telemetry && (latVal || lngVal)
                  ? `${Number(latVal).toFixed(4)}° N, ${Number(lngVal).toFixed(4)}° E`
                  : gpsStatus}
              </span>
            </div>

            <div className="flex items-center justify-between p-3 bg-background rounded-lg border border-borderLight">
              <div className="flex items-center gap-3">
                <Database size={18} className="text-primary" />
                <div>
                  <p className="text-sm font-bold text-darkBase">Local SQLite Edge Buffer</p>
                  <p className="text-xs text-textMuted">Write-Ahead Logging (WAL Mode) • MongoDB Atlas</p>
                </div>
              </div>
              <span
                className={`px-2.5 py-1 rounded-full text-xs font-bold ${
                  walQueueCount === 0
                    ? "bg-accent/40 text-primary"
                    : "bg-amber-100 text-amber-800"
                }`}
              >
                {walQueueCount === 0
                  ? "Synced (0 Queued)"
                  : `${walQueueCount} Queued Offline`}
              </span>
            </div>
          </div>
        </div>

        {/* YOLO Validation Metrics (Static Benchmark) */}
        <div className="bg-surface p-6 rounded-xl border border-borderLight shadow-sm">
          <div className="flex justify-between items-center mb-4">
            <h4 className="text-base font-bold text-darkBase">YOLO Static Validation Metrics</h4>
            <span className="text-[10px] bg-slate-100 text-textMuted px-2 py-1 rounded font-bold border border-slate-200">
              11.1M Params • 28.4 GFLOPs
            </span>
          </div>

          <div className="space-y-4 mt-2">
            <div>
              <div className="flex justify-between text-xs font-bold mb-1">
                <span className="text-darkBase">Detection Precision (Box P)</span>
                <span className="text-primary">95.0%</span>
              </div>
              <div className="w-full bg-background h-2.5 rounded-full overflow-hidden border border-borderLight">
                <div className="bg-primary h-full rounded-full" style={{ width: "95.0%" }} />
              </div>
            </div>

            <div>
              <div className="flex justify-between text-xs font-bold mb-1">
                <span className="text-darkBase">Detection Recall (Box R)</span>
                <span className="text-secondary">84.0%</span>
              </div>
              <div className="w-full bg-background h-2.5 rounded-full overflow-hidden border border-borderLight">
                <div className="bg-secondary h-full rounded-full" style={{ width: "84.0%" }} />
              </div>
            </div>

            <div>
              <div className="flex justify-between text-xs font-bold mb-1">
                <span className="text-darkBase">Strict Accuracy (mAP@50-95)</span>
                <span className="text-riskCleared">71.5%</span>
              </div>
              <div className="w-full bg-background h-2.5 rounded-full overflow-hidden border border-borderLight">
                <div className="bg-riskCleared h-full rounded-full" style={{ width: "71.5%" }} />
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Live Edge Cycle & Per-Stage Latency Profiling */}
      <div className="bg-surface p-6 rounded-xl border border-borderLight shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Zap size={18} className="text-secondary" />
            <h4 className="text-base font-bold text-darkBase">
              Live Edge Cycle & Latency Profiling
            </h4>
          </div>
          {telemetry?.risk_level && (
            <span className="text-xs font-bold text-primary bg-mintSurface px-3 py-1 rounded-full">
              Latest Risk: {telemetry.risk_level} ({telemetry.total_objects ?? 0} Containers)
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-4 bg-background rounded-lg border border-borderLight text-center">
            <p className="text-xs font-bold text-textMuted uppercase tracking-wide mb-1">
              Sensors & Weather API
            </p>
            <p className="text-xl font-black text-darkBase">
              {hasData ? `${sensorReadMs.toFixed(0)} ms` : "--"}
            </p>
            <p className="text-[10px] text-textMuted mt-1">DHT22 + NEO-6M + OpenWeather</p>
          </div>

          <div className="p-4 bg-background rounded-lg border border-borderLight text-center">
            <p className="text-xs font-bold text-textMuted uppercase tracking-wide mb-1">
              Weather AI Execution
            </p>
            <p className="text-xl font-black text-primary">
              {hasData ? `${weatherAiMs.toFixed(1)} ms` : "--"}
            </p>
            <p className="text-[10px] text-textMuted mt-1">HistGradientBoostingRegressor</p>
          </div>

          <div className="p-4 bg-background rounded-lg border border-borderLight text-center">
            <p className="text-xs font-bold text-textMuted uppercase tracking-wide mb-1">
              YOLOv8s ONNX Inference
            </p>
            <p className="text-xl font-black text-secondary">
              {hasData ? `${visionOnnxMs.toFixed(0)} ms` : "--"}
            </p>
            <p className="text-[10px] text-textMuted mt-1">
              960×960 CPU (Fusion: {fusionMs.toFixed(2)} ms)
            </p>
          </div>

          <div className="p-4 bg-background rounded-lg border border-borderLight text-center">
            <p className="text-xs font-bold text-textMuted uppercase tracking-wide mb-1">
              Total Edge Loop Duration
            </p>
            <p className="text-xl font-black text-darkBase">
              {hasData ? `${(totalCycleMs / 1000).toFixed(2)} s` : "--"}
            </p>
            <p className="text-[10px] text-textMuted mt-1">Sensor read + AI + SQLite/Cloud</p>
          </div>
        </div>
      </div>
    </div>
  );
}