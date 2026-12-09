const EDGE_URL_STORAGE_KEY = "dengue_web_edge_api_url_v1";
const TELEMETRY_CACHE_STORAGE_KEY = "dengue_web_edge_telemetry_cache_v1";

// Default to localhost port-forward or VITE_EDGE_API_URL environment variable
export const DEFAULT_EDGE_API_URL =
  import.meta.env.VITE_EDGE_API_URL || "http://127.0.0.1:8000";

// Strip trailing slashes and ensure http:// prefix is present
export const normalizeEdgeUrl = (rawUrl) => {
  const trimmed = String(rawUrl || "").trim().replace(/\/+$/, "");
  if (!trimmed) return DEFAULT_EDGE_API_URL;
  return /^https?:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
};

// Retrieve saved Raspberry Pi API URL from browser localStorage
export const getStoredEdgeApiUrl = () => {
  try {
    const saved = localStorage.getItem(EDGE_URL_STORAGE_KEY);
    return saved ? normalizeEdgeUrl(saved) : DEFAULT_EDGE_API_URL;
  } catch {
    return DEFAULT_EDGE_API_URL;
  }
};

// Persist updated Raspberry Pi API URL in browser localStorage
export const setStoredEdgeApiUrl = (newUrl) => {
  const normalized = normalizeEdgeUrl(newUrl);
  try {
    localStorage.setItem(EDGE_URL_STORAGE_KEY, normalized);
  } catch {
    // Ignore storage quota errors in restricted browser contexts
  }
  return normalized;
};

// Load last known valid health and telemetry snapshot when the Pi is offline
export const loadCachedWebTelemetry = () => {
  try {
    const raw = localStorage.getItem(TELEMETRY_CACHE_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
};

// Save latest valid health and telemetry snapshot for offline reference
const saveCachedWebTelemetry = (payload) => {
  try {
    localStorage.setItem(
      TELEMETRY_CACHE_STORAGE_KEY,
      JSON.stringify({ ...payload, cachedAt: new Date().toISOString() })
    );
  } catch {
    // Ignore storage errors if private browsing blocks localStorage
  }
};

// Execute fetch with a 3.5-second AbortController timeout so offline checks fail fast
const fetchWithTimeout = async (url, timeoutMs = 3500) => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, {
      headers: { "Cache-Control": "no-cache" },
      signal: controller.signal,
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
};

// Poll /api/v1/health and /api/v1/telemetry/latest concurrently with offline cache fallback
export const fetchLiveEdgeTelemetry = async (baseUrl) => {
  const targetUrl = normalizeEdgeUrl(baseUrl);
  const [healthResult, telemetryResult] = await Promise.allSettled([
    fetchWithTimeout(`${targetUrl}/api/v1/health`),
    fetchWithTimeout(`${targetUrl}/api/v1/telemetry/latest`),
  ]);

  const health = healthResult.status === "fulfilled" ? healthResult.value : null;
  const telemetry = telemetryResult.status === "fulfilled" ? telemetryResult.value : null;

  if (health || telemetry) {
    const snapshot = { health, telemetry };
    saveCachedWebTelemetry(snapshot);
    return {
      isOnline: true,
      health,
      telemetry,
      cachedAt: new Date().toISOString(),
    };
  }

  const cached = loadCachedWebTelemetry();
  return {
    isOnline: false,
    health: cached?.health || null,
    telemetry: cached?.telemetry || null,
    cachedAt: cached?.cachedAt || null,
  };
};