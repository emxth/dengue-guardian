// clients/phi_mobile_app/src/shared/api/edgeApiClient.js

// API_BASE_URL targets the local VS Code port forward for the Pi's FastAPI server.
// Update to the Pi's Wi-Fi IP (e.g., 'http://192.168.1.100:8000') for physical field testing.
export const API_BASE_URL = "http://192.168.1.137:8000";

// Build full HTTP URL with cache-busting timestamp for the latest annotated YOLO frame
export const getEvidenceImageUrl = (relativePath = "/static/evidence/latest_evidence.jpg") => {
  const cleanPath = relativePath.startsWith("/") ? relativePath : `/${relativePath}`;
  return `${API_BASE_URL}${cleanPath}?t=${Date.now()}`;
};

// Fetch the latest localized environmental breeding risk record from the Edge AI node
export const fetchLatestRiskAssessment = async () => {
  try {
    const response = await fetch(`${API_BASE_URL}/api/v1/telemetry/latest`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!response.ok) {
      throw new Error(`Edge API error: ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    console.warn("[EdgeAPI] Telemetry fetch failed:", error.message);
    return null;
  }
};

// Fetch live Raspberry Pi 4 hardware diagnostics and sensor health metrics
export const fetchNodeHealth = async () => {
  try {
    const response = await fetch(`${API_BASE_URL}/api/v1/health`, {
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

// Fetch active and historical breeding risk alerts filtered by severity tier
export const fetchRiskAlerts = async (riskLevel = "All") => {
  try {
    const query = riskLevel && riskLevel !== "All" ? `?risk_level=${encodeURIComponent(riskLevel)}` : "";
    const response = await fetch(`${API_BASE_URL}/api/v1/alerts${query}`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!response.ok) {
      throw new Error(`Alerts API error: ${response.status}`);
    }
    const data = await response.json();
    return data.alerts || [];
  } catch (error) {
    console.warn("[EdgeAPI] Alerts fetch failed:", error.message);
    return [];
  }
};

// Submit PHI visual verification feedback for detected breeding containers
export const submitEvidenceFeedback = async ({ is_accurate, false_positive_notes = "", phi_id = "PHI-01" }) => {
  const response = await fetch(`${API_BASE_URL}/api/v1/evidence/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ is_accurate, false_positive_notes, phi_id }),
  });
  if (!response.ok) {
    throw new Error(`Feedback submission failed: ${response.status}`);
  }
  return await response.json();
};