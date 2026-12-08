import React, { useEffect, useRef, useState } from "react";
import { View, Text, TouchableOpacity, Platform } from "react-native";
import MapView, { Marker, Circle, PROVIDER_GOOGLE } from "react-native-maps";
import { Ionicons } from "@expo/vector-icons";
import { DengueGuardianColors } from "../../../shared/theme/colors";

// Default to Kaduwela MOH baseline coordinates until NEO-6M GPS locks
const KADUWELA_FALLBACK = {
  latitude: 6.9271,
  longitude: 79.9612,
};

export default function EdgeNodeMapCard({ telemetry, isOnline, onViewEvidence }) {
  const mapRef = useRef(null);
  const [mapType, setMapType] = useState("hybrid");
  const [isExpanded, setIsExpanded] = useState(false);

  // Check whether telemetry contains a real non-zero NEO-6M GPS coordinate pair
  const hasValidGps =
    telemetry &&
    typeof telemetry.latitude === "number" &&
    typeof telemetry.longitude === "number" &&
    (telemetry.latitude !== 0 || telemetry.longitude !== 0);

  const nodeCoords = hasValidGps
    ? { latitude: telemetry.latitude, longitude: telemetry.longitude }
    : KADUWELA_FALLBACK;

  // Pan map smoothly whenever live GPS coordinates update from the Raspberry Pi
  useEffect(() => {
    if (mapRef.current && hasValidGps) {
      mapRef.current.animateToRegion(
        {
          latitude: nodeCoords.latitude,
          longitude: nodeCoords.longitude,
          latitudeDelta: 0.004,
          longitudeDelta: 0.004,
        },
        500
      );
    }
  }, [hasValidGps, nodeCoords.latitude, nodeCoords.longitude]);

  // Recenter camera on the Raspberry Pi node when the locate button is tapped
  const handleRecenter = () => {
    if (mapRef.current) {
      mapRef.current.animateToRegion(
        {
          latitude: nodeCoords.latitude,
          longitude: nodeCoords.longitude,
          latitudeDelta: 0.004,
          longitudeDelta: 0.004,
        },
        500
      );
    }
  };

  // Match 150m Aedes flight-range circle color to current breeding risk tier
  const riskTier = telemetry ? (telemetry.risk_level || "PENDING").toUpperCase() : "OFFLINE";
  const getZoneColors = (tier) => {
    if (tier === "HIGH") {
      return { stroke: DengueGuardianColors.riskHigh, fill: "rgba(225, 29, 72, 0.22)" };
    }
    if (tier === "MEDIUM") {
      return { stroke: DengueGuardianColors.riskMedium, fill: "rgba(245, 158, 11, 0.22)" };
    }
    if (tier === "OFFLINE") {
      return { stroke: DengueGuardianColors.textMuted, fill: "rgba(71, 85, 105, 0.16)" };
    }
    return { stroke: DengueGuardianColors.riskCleared, fill: "rgba(16, 185, 129, 0.20)" };
  };

  const zoneStyle = getZoneColors(riskTier);
  const riskScore100 = telemetry ? Math.round((telemetry.environmental_breeding_risk || 0) * 100) : "--";

  return (
    <View className="bg-surface border border-slate-200 rounded-2xl p-4 mb-4 shadow-sm">
      {/* Card Header with GPS Fix Badge and Expand Toggle */}
      <View className="flex-row items-center justify-between mb-3">
        <View className="flex-row items-center">
          <View className="w-7 h-7 rounded-full bg-mintSurface items-center justify-center mr-2">
            <Ionicons name="location-outline" size={16} color={DengueGuardianColors.primary} />
          </View>
          <View>
            <Text className="text-sm font-bold text-darkBase">Edge Node Geolocation</Text>
            <Text className="text-[11px] font-mono text-textMuted">
              {nodeCoords.latitude.toFixed(5)}° N, {nodeCoords.longitude.toFixed(5)}° E
            </Text>
          </View>
        </View>

        <TouchableOpacity
          onPress={() => setIsExpanded((prev) => !prev)}
          className="bg-mintSurface border border-primary/30 px-2.5 py-1 rounded-lg flex-row items-center"
        >
          <Ionicons
            name={isExpanded ? "contract-outline" : "expand-outline"}
            size={13}
            color={DengueGuardianColors.primary}
          />
          <Text className="text-[11px] font-bold text-primary ml-1">
            {isExpanded ? "Compact" : "Expand"}
          </Text>
        </TouchableOpacity>
      </View>

      {/* Embedded Satellite/Street Map Container */}
      <View className="rounded-xl overflow-hidden border border-slate-200 relative">
        <MapView
          ref={mapRef}
          style={{ width: "100%", height: isExpanded ? 330 : 195 }}
          provider={Platform.OS === "android" ? PROVIDER_GOOGLE : undefined}
          mapType={mapType}
          initialRegion={{
            latitude: nodeCoords.latitude,
            longitude: nodeCoords.longitude,
            latitudeDelta: 0.004,
            longitudeDelta: 0.004,
          }}
        >
          <Circle
            center={nodeCoords}
            radius={150}
            strokeWidth={2}
            strokeColor={zoneStyle.stroke}
            fillColor={zoneStyle.fill}
          />

          <Marker
            coordinate={nodeCoords}
            title="RPi-4-Node-01 (Kaduwela MOH)"
            description={`Risk: ${riskTier} (${riskScore100}/100)`}
          >
            <View
              className="w-9 h-9 rounded-full items-center justify-center border-2 border-white shadow"
              style={{ backgroundColor: zoneStyle.stroke }}
            >
              <Ionicons name="hardware-chip" size={16} color="#FFFFFF" />
            </View>
          </Marker>
        </MapView>

        {/* Top-Left Live/Cached GPS Indicator */}
        <View className="absolute top-2.5 left-2.5 bg-surface/95 border border-slate-200 rounded-full px-2.5 py-1 flex-row items-center">
          <View
            className="w-2 h-2 rounded-full mr-1.5"
            style={{
              backgroundColor: isOnline
                ? DengueGuardianColors.riskCleared
                : DengueGuardianColors.riskMedium,
            }}
          />
          <Text className="text-[10px] font-bold text-darkBase">
            {isOnline && hasValidGps ? "NEO-6M GPS Lock" : telemetry ? "Cached Coordinates" : "Kaduwela Baseline"}
          </Text>
        </View>

        {/* Top-Right Map Layer & Recenter Controls */}
        <View className="absolute top-2.5 right-2.5 flex-row items-center">
          <TouchableOpacity
            onPress={() => setMapType((prev) => (prev === "hybrid" ? "standard" : "hybrid"))}
            className="bg-surface/95 border border-slate-200 rounded-full px-2.5 py-1 mr-1.5 flex-row items-center"
          >
            <Ionicons name="layers-outline" size={13} color={DengueGuardianColors.primary} />
            <Text className="text-[10px] font-bold text-primary ml-1">
              {mapType === "hybrid" ? "Satellite" : "Street"}
            </Text>
          </TouchableOpacity>

          <TouchableOpacity
            onPress={handleRecenter}
            className="bg-primary w-7 h-7 rounded-full items-center justify-center"
          >
            <Ionicons name="locate" size={14} color="#FFFFFF" />
          </TouchableOpacity>
        </View>
      </View>

      {/* Bottom Zone Summary & Camera Evidence Link */}
      <View className="flex-row items-center justify-between mt-3 pt-2.5 border-t border-slate-100">
        <Text className="text-[11px] font-semibold text-textMuted">
          150m Aedes Buffer • Kaduwela MOH
        </Text>

        <TouchableOpacity
          disabled={!telemetry}
          onPress={onViewEvidence}
          className="flex-row items-center"
        >
          <Ionicons
            name="camera-outline"
            size={14}
            color={telemetry ? DengueGuardianColors.primary : DengueGuardianColors.textMuted}
          />
          <Text
            className="text-xs font-bold ml-1"
            style={{ color: telemetry ? DengueGuardianColors.primary : DengueGuardianColors.textMuted }}
          >
            Camera Frame
          </Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}