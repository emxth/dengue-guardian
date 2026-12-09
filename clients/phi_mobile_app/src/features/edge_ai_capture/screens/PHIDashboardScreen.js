import React, { useState, useEffect, useCallback } from "react";
import {
  View,
  Text,
  ScrollView,
  TouchableOpacity,
  ActivityIndicator,
  RefreshControl,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { DengueGuardianColors } from "../../../shared/theme/colors";
import {
  fetchLatestRiskAssessment,
  hydrateApiBaseUrl,
  loadCachedTelemetry,
} from "../../../shared/api/edgeApiClient";
import EdgeNodeMapCard from "../components/EdgeNodeMapCard";
import PhiProfileModal from "../components/PhiProfileModal";

// Define the 5 trained YOLOv8s ONNX classes in exact backend display order
const ALIGNED_ONNX_CLASSES = [
  { displayKey: "Bottle", fallbackKey: "bottle" },
  { displayKey: "Tire", fallbackKey: "tire" },
  { displayKey: "Drain Inlet", fallbackKey: "drain_inlet" },
  { displayKey: "Coconut Exocarp", fallbackKey: "coconut_exocarp" },
  { displayKey: "Vase", fallbackKey: "vase" },
];

export default function PHIDashboardScreen({ navigation }) {
  const [telemetry, setTelemetry] = useState(null);
  const [isOnline, setIsOnline] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [profileVisible, setProfileVisible] = useState(false);

  // Format ISO timestamp into a readable local clock string for offline status banners
  const formatSyncTime = (isoString) => {
    if (!isoString) return "";
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) return "";
    return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  };

  // Poll the live Raspberry Pi first and fall back to AsyncStorage cache if offline
  const loadData = useCallback(async () => {
    await hydrateApiBaseUrl();
    const liveData = await fetchLatestRiskAssessment();
    if (liveData) {
      setTelemetry(liveData);
      setIsOnline(true);
      setLastSyncedAt(liveData.timestamp || new Date().toISOString());
    } else {
      setIsOnline(false);
      const cached = await loadCachedTelemetry();
      if (cached?.data) {
        setTelemetry(cached.data);
        setLastSyncedAt(cached.cachedAt || cached.data.timestamp);
      }
    }
    setLoading(false);
    setRefreshing(false);
  }, []);

  useEffect(() => {
    // Hydrate saved endpoint and local cache on launch, then poll the Pi every 5 seconds
    hydrateApiBaseUrl();
    loadCachedTelemetry().then((cached) => {
      if (cached?.data) {
        setTelemetry(cached.data);
        setLastSyncedAt(cached.cachedAt || cached.data.timestamp);
      }
    });

    loadData();
    const interval = setInterval(loadData, 5000);
    return () => clearInterval(interval);
  }, [loadData]);

  const onRefresh = () => {
    setRefreshing(true);
    loadData();
  };

  // Show loading indicator only during the initial connection check
  if (loading) {
    return (
      <View className="flex-1 bg-background justify-center items-center">
        <ActivityIndicator size="large" color={DengueGuardianColors.primary} />
        <Text className="text-sm font-medium text-textMuted mt-3">
          Connecting to Edge Sensor Node...
        </Text>
      </View>
    );
  }

  const hasData = telemetry !== null;
  const temperature = hasData ? Number(telemetry.temperature ?? 0).toFixed(1) : "--";
  const humidity = hasData ? Number(telemetry.humidity ?? 0).toFixed(0) : "--";
  const rainfall = hasData ? Number(telemetry.rainfall_mm ?? 0).toFixed(2) : "--";

  const riskTier = hasData ? (telemetry.risk_level ?? "PENDING").toUpperCase() : "OFFLINE";
  const riskScore = hasData ? (telemetry.environmental_breeding_risk ?? 0.0) : 0.0;
  const weatherSuitability = hasData ? (telemetry.weather_risk_score ?? 0.0) : 0.0;

  const perClassCounts = telemetry?.per_class_counts || {};
  const rawObjects = telemetry?.objects || {};
  const totalObjects = hasData
    ? (telemetry.total_objects ??
      Object.values(rawObjects).reduce((sum, count) => sum + (Number(count) || 0), 0))
    : "--";

  // Return semantic color for Low, Medium, High, or Offline states
  const getRiskColor = (tier) => {
    if (tier === "OFFLINE") return DengueGuardianColors.textMuted;
    if (tier === "HIGH") return DengueGuardianColors.riskHigh;
    if (tier === "MEDIUM") return DengueGuardianColors.riskMedium;
    return DengueGuardianColors.riskCleared;
  };

  // Map Weather AI suitability score to categorical tier label
  const getWeatherTierLabel = (score) => {
    if (score >= 0.65) return "High";
    if (score >= 0.35) return "Medium";
    return "Low";
  };

  const isHighRisk = riskTier === "HIGH";
  const currentRiskColor = getRiskColor(riskTier);

  // Compute dynamic node connectivity badge styling and label
  const statusDotColor = isOnline
    ? DengueGuardianColors.riskCleared
    : hasData
      ? DengueGuardianColors.riskMedium
      : DengueGuardianColors.riskHigh;

  const statusText = isOnline
    ? "System Status: Active (RPi-4)"
    : hasData
      ? `System Status: Offline (Cached ${formatSyncTime(lastSyncedAt)})`
      : "System Status: Offline (Pi Unreachable)";

  return (
    <ScrollView
      className="flex-1 bg-background"
      contentContainerStyle={{ padding: 16, paddingBottom: 110 }}
      showsVerticalScrollIndicator={false}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      {/* Header Profile & Quick Alerts Shortcut */}
      <View className="flex-row items-center justify-between mb-4">
        <View>
          <Text className="text-2xl font-black text-darkBase tracking-tight">
            Good Morning, PHI
          </Text>
          <Text className="text-xs text-textMuted mt-0.5">
            Environmental Surveillance Overview
          </Text>
        </View>
        <View className="flex-row items-center">
          <TouchableOpacity
            onPress={() => navigation?.navigate("RiskAlertsScreen")}
            className="w-10 h-10 rounded-full bg-mintSurface border border-primary/30 items-center justify-center mr-2"
          >
            <Ionicons name="notifications-outline" size={20} color={DengueGuardianColors.primary} />
          </TouchableOpacity>
          <TouchableOpacity
            onPress={() => setProfileVisible(true)}
            className="w-10 h-10 rounded-full bg-mintSurface border border-primary/30 items-center justify-center overflow-hidden"
          >
            <Ionicons name="person" size={20} color={DengueGuardianColors.primary} />
          </TouchableOpacity>
        </View>
      </View>

      {/* Dynamic Edge Node Connectivity Status Pill */}
      <View
        className="flex-row items-center justify-between bg-surface border rounded-xl px-4 py-2.5 mb-4 shadow-sm"
        style={{ borderColor: isOnline ? DengueGuardianColors.borderLight : statusDotColor }}
      >
        <View className="flex-row items-center flex-1 mr-2">
          <View
            className="w-2.5 h-2.5 rounded-full mr-2"
            style={{ backgroundColor: statusDotColor }}
          />
          <Text className="text-xs font-semibold text-darkBase" numberOfLines={1}>
            {statusText}
          </Text>
        </View>
        <Text className="text-[11px] font-mono text-textMuted">
          {telemetry?.latitude
            ? `${Number(telemetry.latitude).toFixed(4)}° N, ${Number(telemetry.longitude).toFixed(4)}° E`
            : "No GPS"}
        </Text>
      </View>

      {/* Main Breeding Risk Banner Card */}
      <View className="bg-surface border border-slate-200 rounded-2xl p-5 mb-4 shadow-sm relative overflow-hidden">
        <View className="flex-row items-center justify-between mb-2">
          <Text className="text-[11px] font-black tracking-wider text-textMuted">
            {isOnline ? "CURRENT BREEDING RISK" : hasData ? "LAST RECORDED BREEDING RISK" : "BREEDING RISK UNAVAILABLE"}
          </Text>
          {isHighRisk && (
            <View className="flex-row items-center bg-rose-50 px-2 py-0.5 rounded-full border border-rose-200">
              <Ionicons name="warning-outline" size={12} color={currentRiskColor} />
              <Text className="text-[10px] font-bold ml-1" style={{ color: currentRiskColor }}>
                Alert
              </Text>
            </View>
          )}
        </View>

        <Text className="text-4xl font-black tracking-tight my-1" style={{ color: currentRiskColor }}>
          {riskTier}
        </Text>

        {/* Horizontal Risk Bar Indicator */}
        <View className="w-full bg-slate-100 h-2.5 rounded-full mt-3 overflow-hidden">
          <View
            className="h-full rounded-full"
            style={{
              width: hasData ? `${Math.min(100, Math.max(5, riskScore * 100))}%` : "0%",
              backgroundColor: currentRiskColor,
            }}
          />
        </View>
      </View>

      {/* Environmental Metrics Grid (Temp, Hum, Rain) */}
      <View className="flex-row justify-between mb-4">
        <View className="flex-1 bg-surface border border-slate-200 rounded-xl p-3 mr-2 items-center shadow-sm">
          <View className="w-7 h-7 rounded-full bg-mintSurface items-center justify-center mb-1">
            <Ionicons name="thermometer-outline" size={15} color={DengueGuardianColors.primary} />
          </View>
          <Text className="text-base font-bold text-darkBase">
            {hasData ? `${temperature}°C` : "--"}
          </Text>
          <Text className="text-[11px] text-textMuted mt-1">Temp</Text>
        </View>

        <View className="flex-1 bg-surface border border-slate-200 rounded-xl p-3 mr-2 items-center shadow-sm">
          <View className="w-7 h-7 rounded-full bg-mintSurface items-center justify-center mb-1">
            <Ionicons name="water-outline" size={15} color={DengueGuardianColors.primary} />
          </View>
          <Text className="text-base font-bold text-darkBase">
            {hasData ? `${humidity}%` : "--"}
          </Text>
          <Text className="text-[11px] text-textMuted mt-1">Humidity</Text>
        </View>

        <View className="flex-1 bg-surface border border-slate-200 rounded-xl p-3 items-center shadow-sm">
          <View className="w-7 h-7 rounded-full bg-mintSurface items-center justify-center mb-1">
            <Ionicons name="rainy-outline" size={15} color={DengueGuardianColors.primary} />
          </View>
          <Text className="text-base font-bold text-darkBase">
            {hasData ? `${rainfall}mm` : "--"}
          </Text>
          <Text className="text-[11px] text-textMuted mt-1">Rainfall</Text>
        </View>
      </View>

      {/* Embedded Component 1 Geospatial Map Card */}
      <EdgeNodeMapCard
        telemetry={telemetry}
        isOnline={isOnline}
        onViewEvidence={() => navigation?.navigate("DetectionEvidenceScreen", { telemetry, isOnline })}
      />

      {/* AI Assessment & Aligned 5-Class Breakdown Card */}
      <View className="bg-surface border border-slate-200 rounded-xl p-4 mb-4 shadow-sm">
        <View className="flex-row items-center mb-3">
          <View className="w-7 h-7 rounded-full bg-mintSurface items-center justify-center mr-2">
            <Ionicons name="hardware-chip-outline" size={15} color={DengueGuardianColors.primary} />
          </View>
          <Text className="text-sm font-bold text-darkBase">AI Assessment</Text>
        </View>

        <View className="flex-row items-center justify-between py-2 border-b border-slate-100">
          <View className="flex-row items-center">
            <Ionicons name="cloudy-outline" size={14} color="#64748B" />
            <Text className="text-xs text-textMuted ml-2">Weather Risk</Text>
          </View>
          <Text className="text-xs font-bold text-darkBase">
            {hasData
              ? `${(weatherSuitability * 100).toFixed(1)}% (${getWeatherTierLabel(weatherSuitability)})`
              : "--"}
          </Text>
        </View>

        <View className="flex-row items-center justify-between py-2 border-b border-slate-100">
          <View className="flex-row items-center">
            <Ionicons name="eye-outline" size={14} color="#64748B" />
            <Text className="text-xs text-textMuted ml-2">Detected Objects</Text>
          </View>
          <Text className="text-xs font-bold text-darkBase">{totalObjects}</Text>
        </View>

        <View className="flex-row items-center justify-between py-2 border-b border-slate-100">
          <View className="flex-row items-center">
            <Ionicons name="shield-checkmark-outline" size={14} color="#64748B" />
            <Text className="text-xs text-textMuted ml-2">Overall Risk</Text>
          </View>
          <Text className="text-xs font-black" style={{ color: currentRiskColor }}>
            {riskTier}
          </Text>
        </View>

        {/* Render aligned 5 ONNX class count pills */}
        <View className="flex-row flex-wrap mt-3">
          {ALIGNED_ONNX_CLASSES.map((cls) => {
            const count = hasData
              ? (perClassCounts[cls.displayKey] ?? rawObjects[cls.fallbackKey] ?? 0)
              : "--";
            return (
              <View
                key={cls.displayKey}
                className="bg-mintSurface/70 border border-primary/20 rounded-lg px-2.5 py-1 mr-2 mb-1.5 flex-row items-center"
              >
                <Text className="text-[11px] font-semibold text-darkBase mr-1.5">{cls.displayKey}:</Text>
                <Text className="text-[11px] font-black text-primary">{count}</Text>
              </View>
            );
          })}
        </View>
      </View>

      {/* Primary Action Button to Decision Fusion Detail Screen */}
      <TouchableOpacity
        disabled={!hasData}
        onPress={() => navigation?.navigate("RiskDetailScreen", { telemetry, isOnline })}
        className={`py-3.5 rounded-xl items-center shadow-sm flex-row justify-center ${
          hasData ? "bg-primary active:bg-secondary" : "bg-slate-300"
        }`}
      >
        <Ionicons name="analytics-outline" size={18} color="#FFFFFF" style={{ marginRight: 8 }} />
        <Text className="text-white font-bold text-sm">
          {hasData ? "Inspect Detection Evidence" : "Awaiting First Edge Connection"}
        </Text>
      </TouchableOpacity>

      {/* PHI Officer & Dynamic Raspberry Pi Endpoint Configuration Modal */}
      <PhiProfileModal
        visible={profileVisible}
        onClose={() => setProfileVisible(false)}
        isOnline={isOnline}
        onEndpointUpdated={loadData}
      />
    </ScrollView>
  );
}