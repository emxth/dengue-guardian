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
  fetchRiskAlerts,
  loadCachedAlerts,
  loadCachedTelemetry,
} from "../../../shared/api/edgeApiClient";

// Define read-only severity filter tabs matching backend risk_level values
const SEVERITY_FILTERS = [
  { key: "All", label: "All Alerts" },
  { key: "High", label: "High Risk" },
  { key: "Medium", label: "Medium Risk" },
];

export default function RiskAlertsScreen({ navigation }) {
  const [selectedFilter, setSelectedFilter] = useState("All");
  const [alerts, setAlerts] = useState([]);
  const [isOnline, setIsOnline] = useState(false);
  const [cachedAt, setCachedAt] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  // Format ISO timestamp into a readable date and clock label
  const formatAlertTime = (isoString) => {
    if (!isoString) return "Recent";
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) return isoString;
    return parsed.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  };

  // Load breeding risk alerts from the Raspberry Pi or fall back to cached alerts
  const loadAlerts = useCallback(async (filterKey) => {
    const result = await fetchRiskAlerts(filterKey);
    setAlerts(result.alerts || []);
    setIsOnline(result.isOnline);
    setCachedAt(result.cachedAt || null);
    setLoading(false);
    setRefreshing(false);
  }, []);

  useEffect(() => {
    // Hydrate cached alerts immediately on first mount before live poll finishes
    loadCachedAlerts().then((cached) => {
      if (cached?.alerts?.length) {
        setAlerts(cached.alerts);
        setCachedAt(cached.cachedAt || null);
      }
    });
  }, []);

  useEffect(() => {
    // Poll alerts every 10 seconds whenever the active severity filter changes
    loadAlerts(selectedFilter);
    const interval = setInterval(() => loadAlerts(selectedFilter), 10000);
    return () => clearInterval(interval);
  }, [selectedFilter, loadAlerts]);

  // Trigger manual pull-to-refresh
  const onRefresh = () => {
    setRefreshing(true);
    loadAlerts(selectedFilter);
  };

  // Navigate to Camera Detection Evidence while passing latest cached telemetry context
  const handleViewDetails = async (alertItem) => {
    const cached = await loadCachedTelemetry();
    navigation?.navigate("DetectionEvidenceScreen", {
      telemetry: cached?.data || {
        latitude: alertItem.latitude,
        longitude: alertItem.longitude,
        risk_level: alertItem.risk_level,
        total_objects: alertItem.object_count,
      },
      isOnline,
    });
  };

  // Return Oceanic & Eco-Clinical styling tokens for High vs Medium alert cards
  const getSeverityBadge = (level = "Medium") => {
    const normalized = String(level).toLowerCase();
    if (normalized === "high") {
      return {
        label: "HIGH BREEDING RISK",
        color: DengueGuardianColors.riskHigh,
        borderClass: "border-l-4 border-rose-600",
        pillClass: "bg-rose-50 border-rose-200",
        icon: "alert-circle",
      };
    }
    return {
      label: "MEDIUM BREEDING RISK",
      color: DengueGuardianColors.riskMedium,
      borderClass: "border-l-4 border-amber-500",
      pillClass: "bg-amber-50 border-amber-200",
      icon: "warning",
    };
  };

  if (loading) {
    return (
      <View className="flex-1 bg-background justify-center items-center">
        <ActivityIndicator size="large" color={DengueGuardianColors.primary} />
        <Text className="text-sm font-medium text-textMuted mt-3">
          Loading Breeding Risk Alerts...
        </Text>
      </View>
    );
  }

  return (
    <View className="flex-1 bg-background">
      <ScrollView
        contentContainerStyle={{ padding: 16, paddingBottom: 40 }}
        showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
      >
        {/* Top Connectivity & Feed Mode Banner */}
        <View className="flex-row items-center justify-between bg-surface border border-slate-200 rounded-xl px-4 py-2.5 mb-4 shadow-sm">
          <View className="flex-row items-center flex-1 mr-2">
            <View
              className="w-2.5 h-2.5 rounded-full mr-2"
              style={{
                backgroundColor: isOnline
                  ? DengueGuardianColors.riskCleared
                  : DengueGuardianColors.riskMedium,
              }}
            />
            <Text className="text-xs font-bold text-darkBase" numberOfLines={1}>
              {isOnline
                ? "Live Edge Alert Stream (RPi-4)"
                : cachedAt
                  ? `Offline (Cached ${formatAlertTime(cachedAt)})`
                  : "Offline (Edge Node Unreachable)"}
            </Text>
          </View>
          <View className="bg-mintSurface px-2.5 py-0.5 rounded-full">
            <Text className="text-[11px] font-extrabold text-primary">
              {alerts.length} {alerts.length === 1 ? "Alert" : "Alerts"}
            </Text>
          </View>
        </View>

        {/* Read-Only Severity Filter Pills */}
        <View className="flex-row items-center mb-4">
          {SEVERITY_FILTERS.map((filter) => {
            const active = selectedFilter === filter.key;
            return (
              <TouchableOpacity
                key={filter.key}
                onPress={() => setSelectedFilter(filter.key)}
                className={`px-3.5 py-2 rounded-full mr-2 border ${
                  active
                    ? "bg-primary border-primary"
                    : "bg-surface border-slate-200"
                }`}
              >
                <Text
                  className={`text-xs font-bold ${
                    active ? "text-white" : "text-textMuted"
                  }`}
                >
                  {filter.label}
                </Text>
              </TouchableOpacity>
            );
          })}
        </View>

        {/* Render Read-Only Alert Cards or Nominal/Offline Empty State */}
        {alerts.length > 0 ? (
          alerts.map((item) => {
            const badge = getSeverityBadge(item.risk_level);
            return (
              <View
                key={String(item.id)}
                className={`bg-surface border border-slate-200 rounded-2xl p-4 mb-3.5 shadow-sm ${badge.borderClass}`}
              >
                {/* Card Top Row: Severity Pill & Timestamp */}
                <View className="flex-row items-center justify-between mb-2.5">
                  <View className={`flex-row items-center px-2.5 py-1 rounded-full border ${badge.pillClass}`}>
                    <Ionicons name={badge.icon} size={13} color={badge.color} />
                    <Text className="text-[10px] font-black ml-1" style={{ color: badge.color }}>
                      {badge.label}
                    </Text>
                  </View>
                  <Text className="text-[11px] text-textMuted font-medium">
                    {formatAlertTime(item.timestamp)}
                  </Text>
                </View>

                {/* Zone Name & Risk Score */}
                <View className="flex-row items-center justify-between mb-1.5">
                  <Text className="text-base font-extrabold text-darkBase flex-1 mr-2">
                    {item.zone_name || "Kaduwela MOH Zone"}
                  </Text>
                  <View className="bg-slate-100 px-2.5 py-1 rounded-lg">
                    <Text className="text-xs font-black text-darkBase">
                      Score: {Number(item.risk_score ?? 0).toFixed(1)}
                    </Text>
                  </View>
                </View>

                {/* AI Summary Text */}
                <Text className="text-xs text-textMuted leading-relaxed mb-3">
                  {item.summary}
                </Text>

                {/* Bottom Metadata & Read-Only View Details Action */}
                <View className="flex-row items-center justify-between pt-2.5 border-t border-slate-100">
                  <View className="flex-row items-center">
                    <Ionicons name="cube-outline" size={14} color={DengueGuardianColors.primary} />
                    <Text className="text-xs font-bold text-darkBase ml-1 mr-3">
                      {item.object_count ?? 0} Containers
                    </Text>
                    <Ionicons name="location-outline" size={14} color={DengueGuardianColors.textMuted} />
                    <Text className="text-[11px] font-mono text-textMuted ml-1">
                      {Number(item.latitude ?? 0).toFixed(4)}° N
                    </Text>
                  </View>

                  <TouchableOpacity
                    onPress={() => handleViewDetails(item)}
                    className="bg-mintSurface border border-primary/30 px-3 py-1.5 rounded-lg flex-row items-center"
                  >
                    <Text className="text-xs font-bold text-primary mr-1">View Details</Text>
                    <Ionicons name="arrow-forward" size={13} color={DengueGuardianColors.primary} />
                  </TouchableOpacity>
                </View>
              </View>
            );
          })
        ) : isOnline ? (
          /* System Nominal Status Card when Pi is Online with Zero Matching Warnings */
          <View className="bg-surface border border-emerald-200 rounded-2xl p-6 items-center mt-2 shadow-sm">
            <View className="w-14 h-14 rounded-full bg-emerald-50 items-center justify-center mb-3">
              <Ionicons name="shield-checkmark" size={30} color={DengueGuardianColors.riskCleared} />
            </View>
            <Text className="text-base font-extrabold text-darkBase">
              System Nominal
            </Text>
            <Text className="text-xs text-textMuted text-center mt-1.5 leading-relaxed">
              No {selectedFilter === "All" ? "High or Medium" : selectedFilter} breeding risk alerts are currently active in Kaduwela MOH Zone.
            </Text>
          </View>
        ) : (
          /* Offline Unreachable Card when Pi is Powered Off and No Cached Alerts Exist */
          <View className="bg-surface border border-slate-200 rounded-2xl p-6 items-center mt-2 shadow-sm">
            <View className="w-14 h-14 rounded-full bg-slate-100 items-center justify-center mb-3">
              <Ionicons name="cloud-offline-outline" size={28} color={DengueGuardianColors.textMuted} />
            </View>
            <Text className="text-base font-extrabold text-darkBase">
              No Cached Alerts Available
            </Text>
            <Text className="text-xs text-textMuted text-center mt-1.5 leading-relaxed">
              The Raspberry Pi edge node is currently offline. Connect to the node Wi-Fi and pull down to sync live risk alerts.
            </Text>
          </View>
        )}
      </ScrollView>
    </View>
  );
}