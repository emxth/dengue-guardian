// clients/phi_mobile_app/src/shared/api/edgeApiClient.js
import AsyncStorage from "@react-native-async-storage/async-storage";
// API_BASE_URL targets the local VS Code port forward for the Pi's FastAPI server.
// Update to the Pi's Wi-Fi IP (e.g., 'http://192.168.1.100:8000') for physical field testing.
export const API_BASE_URL = "http://192.168.1.137:8000";

const TELEMETRY_CACHE_KEY = "dengue_guardian_latest_telemetry_v1";
const ALERTS_CACHE_KEY = "dengue_guardian_risk_alerts_v1";

// Wrap fetch with an AbortController timeout so offline Pi checks fail fast in 3.5s
const fetchWithTimeout = async (url, options = {}, timeoutMs = 3500) => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
};

// Save the latest valid telemetry payload and sync timestamp to local device storage
export const saveCachedTelemetry = async (telemetryData) => {
  try {
    const cacheEntry = {
      data: telemetryData,
      cachedAt: new Date().toISOString(),
    };
    await AsyncStorage.setItem(TELEMETRY_CACHE_KEY, JSON.stringify(cacheEntry));
  } catch (error) {
    console.warn("[EdgeCache] Failed to write telemetry cache:", error.message);
  }
};

// Load the last known valid telemetry payload when the Raspberry Pi is offline
export const loadCachedTelemetry = async () => {
  try {
    const raw = await AsyncStorage.getItem(TELEMETRY_CACHE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (error) {
    console.warn("[EdgeCache] Failed to read telemetry cache:", error.message);
    return null;
  }
};

// Save the latest fetched alerts list to AsyncStorage for offline field reference
export const saveCachedAlerts = async (alertsList) => {
  try {
    const cacheEntry = {
      alerts: alertsList,
      cachedAt: new Date().toISOString(),
    };
    await AsyncStorage.setItem(ALERTS_CACHE_KEY, JSON.stringify(cacheEntry));
  } catch (error) {
    console.warn("[EdgeCache] Failed to write alerts cache:", error.message);
  }
};

// Load locally cached alerts when the Raspberry Pi node is unreachable
export const loadCachedAlerts = async () => {
  try {
    const raw = await AsyncStorage.getItem(ALERTS_CACHE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (error) {
    console.warn("[EdgeCache] Failed to read alerts cache:", error.message);
    return null;
  }
};

// Build full HTTP URL with cache-busting timestamp for the latest annotated YOLO frame
export const getEvidenceImageUrl = (relativePath = "/static/evidence/latest_evidence.jpg") => {
  const cleanPath = relativePath.startsWith("/") ? relativePath : `/${relativePath}`;
  return `${API_BASE_URL}${cleanPath}?t=${Date.now()}`;
};

// Fetch the latest telemetry record and persist it locally on success
export const fetchLatestRiskAssessment = async () => {
  try {
    const response = await fetchWithTimeout(`${API_BASE_URL}/api/v1/telemetry/latest`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!response.ok) {
      throw new Error(`Edge API error: ${response.status}`);
    }
    const data = await response.json();
    await saveCachedTelemetry(data);
    return data;
  } catch (error) {
    console.warn("[EdgeAPI] Pi unreachable, falling back to local cache:", error.message);
    return null;
  }
};

// Fetch live Raspberry Pi 4 hardware diagnostics and sensor health metrics
export const fetchNodeHealth = async () => {
  try {
    const response = await fetchWithTimeout(`${API_BASE_URL}/api/v1/health`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!response.ok) {
      throw new Error(`Health API error: ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    console.warn("[EdgeAPI] Health fetch failed:", error.message);
    return null;
  }
};

// Fetch active and historical breeding risk alerts and cache full list locally
export const fetchRiskAlerts = async (riskLevel = "All") => {
  try {
    const query = riskLevel && riskLevel !== "All" ? `?risk_level=${encodeURIComponent(riskLevel)}` : "";
    const response = await fetchWithTimeout(`${API_BASE_URL}/api/v1/alerts${query}`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!response.ok) {
      throw new Error(`Alerts API error: ${response.status}`);
    }
    const data = await response.json();
    const alerts = data.alerts || [];
    if (!riskLevel || riskLevel === "All") {
      await saveCachedAlerts(alerts);
    }
    return { alerts, isOnline: true };
  } catch (error) {
    console.warn("[EdgeAPI] Alerts fetch failed, checking local cache:", error.message);
    const cached = await loadCachedAlerts();
    const allCached = cached?.alerts || [];
    const filtered =
      !riskLevel || riskLevel === "All"
        ? allCached
        : allCached.filter((item) => String(item.risk_level).toLowerCase() === riskLevel.toLowerCase());
    return {
      alerts: filtered,
      isOnline: false,
      cachedAt: cached?.cachedAt || null,
    };
  }
};

// Submit PHI visual verification feedback for detected breeding containers
export const submitEvidenceFeedback = async ({ is_accurate, false_positive_notes = "", phi_id = "PHI-01" }) => {
  const response = await fetchWithTimeout(
    `${API_BASE_URL}/api/v1/evidence/feedback`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_accurate, false_positive_notes, phi_id }),
    },
    5000
  );
  if (!response.ok) {
    throw new Error(`Feedback submission failed: ${response.status}`);
  }
  return await response.json();
};