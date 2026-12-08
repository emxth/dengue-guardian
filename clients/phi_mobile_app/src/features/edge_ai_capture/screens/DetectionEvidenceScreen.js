import React, { useState, useEffect, useCallback } from "react";
import {
  View,
  Text,
  ScrollView,
  Image,
  TouchableOpacity,
  ActivityIndicator,
  RefreshControl,
  Modal,
  TextInput,
  Alert,
  KeyboardAvoidingView,
  Platform,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { DengueGuardianColors } from "../../../shared/theme/colors";
import {
  fetchLatestRiskAssessment,
  loadCachedTelemetry,
  getEvidenceImageUrl,
  submitEvidenceFeedback,
} from "../../../shared/api/edgeApiClient";

// Define the 5 trained YOLOv8s ONNX classes with semantic badge colors
const EVIDENCE_CLASSES = [
  { key: "Bottle", fallbackKey: "bottle", icon: "pint-outline", accent: "#16A34A", tint: "bg-emerald-50 border-emerald-200" },
  { key: "Tire", fallbackKey: "tire", icon: "disc-outline", accent: "#E11D48", tint: "bg-rose-50 border-rose-200" },
  { key: "Drain Inlet", fallbackKey: "drain_inlet", icon: "grid-outline", accent: "#3674B5", tint: "bg-sky-50 border-sky-200" },
  { key: "Coconut Exocarp", fallbackKey: "coconut_exocarp", icon: "nutrition-outline", accent: "#D97706", tint: "bg-amber-50 border-amber-200" },
  { key: "Vase", fallbackKey: "vase", icon: "flower-outline", accent: "#0D9488", tint: "bg-teal-50 border-teal-200" },
];

export default function DetectionEvidenceScreen({ route }) {
  const initialTelemetry = route?.params?.telemetry || null;
  const initialOnline = route?.params?.isOnline ?? false;

  const [telemetry, setTelemetry] = useState(initialTelemetry);
  const [isOnline, setIsOnline] = useState(initialOnline);
  const [imageUri, setImageUri] = useState(() =>
    getEvidenceImageUrl(initialTelemetry?.evidence_image_url)
  );
  const [imageLoading, setImageLoading] = useState(true);
  const [imageError, setImageError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  // Track full-screen image preview and PHI feedback modal state
  const [zoomVisible, setZoomVisible] = useState(false);
  const [feedbackVisible, setFeedbackVisible] = useState(false);
  const [isAccurate, setIsAccurate] = useState(true);
  const [notes, setNotes] = useState("");
  const [phiId, setPhiId] = useState("PHI-01");
  const [submitting, setSubmitting] = useState(false);

  // Fetch latest telemetry and refresh the cache-busted annotated frame URL
  const loadEvidence = useCallback(async () => {
    const liveData = await fetchLatestRiskAssessment();
    if (liveData) {
      setTelemetry(liveData);
      setIsOnline(true);
      setImageError(false);
      setImageLoading(true);
      setImageUri(getEvidenceImageUrl(liveData.evidence_image_url));
    } else {
      setIsOnline(false);
      const cached = await loadCachedTelemetry();
      if (cached?.data) {
        setTelemetry(cached.data);
      }
    }
    setRefreshing(false);
  }, []);

  useEffect(() => {
    loadEvidence();
  }, [loadEvidence]);

  // Trigger manual refresh for both telemetry counts and latest YOLO JPEG
  const handleManualRefresh = () => {
    setRefreshing(true);
    loadEvidence();
  };

  // Submit human-in-the-loop PHI verification review to the Raspberry Pi SQLite database
  const handleSubmitFeedback = async () => {
    if (!isAccurate && !notes.trim()) {
      Alert.alert("Notes Required", "Please describe any false positive or missed container.");
      return;
    }

    setSubmitting(true);
    try {
      await submitEvidenceFeedback({
        is_accurate: isAccurate,
        false_positive_notes: notes.trim(),
        phi_id: phiId.trim() || "PHI-01",
      });
      setFeedbackVisible(false);
      setNotes("");
      Alert.alert(
        "Feedback Recorded",
        "Your field verification has been saved to the Edge AI audit log."
      );
    } catch (error) {
      Alert.alert(
        "Edge Node Offline",
        "Could not reach the Raspberry Pi to save feedback. Reconnect to the node Wi-Fi and try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const perClass = telemetry?.per_class_counts || {};
  const rawObjects = telemetry?.objects || {};
  const totalObjects =
    telemetry?.total_objects ??
    Object.values(rawObjects).reduce((sum, count) => sum + (Number(count) || 0), 0);
  const avgConfidence = telemetry?.avg_confidence ?? 0;
  const riskTier = (telemetry?.risk_level || "PENDING").toUpperCase();

  return (
    <View className="flex-1 bg-background">
      <ScrollView
        contentContainerStyle={{ padding: 16, paddingBottom: 40 }}
        showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={handleManualRefresh} />}
      >
        {/* Top Edge Camera Connectivity & Refresh Strip */}
        <View className="flex-row items-center justify-between bg-surface border border-slate-200 rounded-xl px-4 py-2.5 mb-4 shadow-sm">
          <View className="flex-row items-center">
            <View
              className="w-2.5 h-2.5 rounded-full mr-2"
              style={{
                backgroundColor: isOnline
                  ? DengueGuardianColors.riskCleared
                  : DengueGuardianColors.riskMedium,
              }}
            />
            <Text className="text-xs font-bold text-darkBase">
              {isOnline ? "Live Optical Feed (YOLOv8s)" : "Offline (Cached Counts)"}
            </Text>
          </View>

          <TouchableOpacity
            onPress={handleManualRefresh}
            className="bg-mintSurface border border-primary/30 px-2.5 py-1 rounded-lg flex-row items-center"
          >
            <Ionicons name="refresh" size={13} color={DengueGuardianColors.primary} />
            <Text className="text-[11px] font-bold text-primary ml-1">Refresh</Text>
          </TouchableOpacity>
        </View>

        {/* Annotated Bounding-Box Evidence Frame Viewer */}
        <View className="bg-darkBase rounded-2xl overflow-hidden border border-slate-700 mb-4 shadow-md">
          <View className="bg-slate-800 px-4 py-2.5 flex-row items-center justify-between border-b border-slate-700">
            <View className="flex-row items-center">
              <Ionicons name="videocam" size={16} color={DengueGuardianColors.accent} />
              <Text className="text-xs font-bold text-white ml-2">
                Annotated Detection Frame
              </Text>
            </View>
            <View className="bg-slate-700 px-2 py-0.5 rounded">
              <Text className="text-[10px] font-mono text-accent">960×960 ONNX</Text>
            </View>
          </View>

          <TouchableOpacity
            activeOpacity={0.9}
            disabled={imageError}
            onPress={() => setZoomVisible(true)}
            className="h-64 bg-slate-900 justify-center items-center relative"
          >
            {!imageError ? (
              <>
                <Image
                  source={{ uri: imageUri }}
                  style={{ width: "100%", height: "100%" }}
                  resizeMode="contain"
                  onLoadStart={() => setImageLoading(true)}
                  onLoadEnd={() => setImageLoading(false)}
                  onError={() => {
                    setImageLoading(false);
                    setImageError(true);
                  }}
                />
                {imageLoading && (
                  <View className="absolute inset-0 bg-slate-900/75 justify-center items-center">
                    <ActivityIndicator size="large" color={DengueGuardianColors.accent} />
                    <Text className="text-xs text-accent mt-2 font-medium">
                      Loading Evidence JPEG...
                    </Text>
                  </View>
                )}
                {!imageLoading && (
                  <View className="absolute bottom-2.5 right-2.5 bg-darkBase/80 border border-slate-600 px-2.5 py-1 rounded-full flex-row items-center">
                    <Ionicons name="expand-outline" size={12} color="#FFFFFF" />
                    <Text className="text-[10px] text-white font-semibold ml-1">Tap to Zoom</Text>
                  </View>
                )}
              </>
            ) : (
              <View className="items-center px-6">
                <Ionicons name="cloud-offline-outline" size={38} color={DengueGuardianColors.accent} />
                <Text className="text-sm font-bold text-white mt-2 text-center">
                  Evidence Frame Unavailable Offline
                </Text>
                <Text className="text-xs text-slate-300 mt-1 text-center">
                  Connect to RPi-4 Wi-Fi and tap Refresh to pull latest_evidence.jpg.
                </Text>
              </View>
            )}
          </TouchableOpacity>
        </View>

        {/* 2 KPI Cards: Total Objects & Average Confidence */}
        <View className="flex-row justify-between mb-4">
          <View className="flex-1 bg-surface border border-slate-200 rounded-2xl p-4 mr-2 shadow-sm">
            <View className="flex-row items-center justify-between mb-1">
              <Text className="text-[11px] font-bold uppercase text-textMuted">
                Total Objects
              </Text>
              <View className="w-7 h-7 rounded-full bg-mintSurface items-center justify-center">
                <Ionicons name="cube-outline" size={15} color={DengueGuardianColors.primary} />
              </View>
            </View>
            <Text className="text-3xl font-black text-darkBase mt-1">{totalObjects}</Text>
            <Text className="text-[11px] text-textMuted mt-0.5">
              Risk Tier: {riskTier}
            </Text>
          </View>

          <View className="flex-1 bg-surface border border-slate-200 rounded-2xl p-4 ml-2 shadow-sm">
            <View className="flex-row items-center justify-between mb-1">
              <Text className="text-[11px] font-bold uppercase text-textMuted">
                Avg Confidence
              </Text>
              <View className="w-7 h-7 rounded-full bg-accent/40 items-center justify-center">
                <Ionicons name="checkmark-circle-outline" size={15} color={DengueGuardianColors.primary} />
              </View>
            </View>
            <Text className="text-3xl font-black text-primary mt-1">
              {Number(avgConfidence).toFixed(1)}%
            </Text>
            <Text className="text-[11px] text-textMuted mt-0.5">
              Threshold ≥ 50%
            </Text>
          </View>
        </View>

        {/* Color-Coded 5-Class Breakdown Card */}
        <View className="bg-surface border border-slate-200 rounded-2xl p-4 mb-5 shadow-sm">
          <View className="flex-row items-center justify-between mb-3">
            <View className="flex-row items-center">
              <View className="w-7 h-7 rounded-full bg-mintSurface items-center justify-center mr-2">
                <Ionicons name="layers-outline" size={15} color={DengueGuardianColors.primary} />
              </View>
              <Text className="text-sm font-bold text-darkBase">
                Container Class Breakdown
              </Text>
            </View>
            <Text className="text-[11px] font-semibold text-textMuted">5 ONNX Classes</Text>
          </View>

          <View className="flex-row flex-wrap justify-between">
            {EVIDENCE_CLASSES.map((item) => {
              const count = perClass[item.key] ?? rawObjects[item.fallbackKey] ?? 0;
              return (
                <View
                  key={item.key}
                  className={`w-[48%] border rounded-xl p-3 mb-2.5 flex-row items-center justify-between ${item.tint}`}
                >
                  <View className="flex-row items-center flex-1 mr-1">
                    <Ionicons name={item.icon} size={17} color={item.accent} />
                    <Text className="text-xs font-bold text-darkBase ml-2" numberOfLines={1}>
                      {item.key}
                    </Text>
                  </View>
                  <Text className="text-base font-black" style={{ color: item.accent }}>
                    {count}
                  </Text>
                </View>
              );
            })}
          </View>
        </View>

        {/* Primary CTA to Open PHI Human-in-the-Loop Feedback Modal */}
        <TouchableOpacity
          onPress={() => setFeedbackVisible(true)}
          className="bg-primary active:bg-secondary py-3.5 rounded-xl flex-row items-center justify-center shadow-sm"
        >
          <Ionicons name="chatbox-ellipses-outline" size={18} color="#FFFFFF" style={{ marginRight: 8 }} />
          <Text className="text-white font-bold text-sm">Give Feedback</Text>
        </TouchableOpacity>
      </ScrollView>

      {/* Full-Screen Annotated Image Zoom Modal */}
      <Modal visible={zoomVisible} transparent animationType="fade" onRequestClose={() => setZoomVisible(false)}>
        <View className="flex-1 bg-black/95 justify-center items-center p-4">
          <TouchableOpacity
            onPress={() => setZoomVisible(false)}
            className="absolute top-12 right-5 z-10 bg-slate-800 px-3.5 py-2 rounded-full flex-row items-center"
          >
            <Ionicons name="close" size={18} color="#FFFFFF" />
            <Text className="text-white text-xs font-bold ml-1">Close</Text>
          </TouchableOpacity>
          <Image
            source={{ uri: imageUri }}
            style={{ width: "100%", height: "75%" }}
            resizeMode="contain"
          />
        </View>
      </Modal>

      {/* PHI Field Verification Feedback Modal */}
      <Modal
        visible={feedbackVisible}
        transparent
        animationType="slide"
        onRequestClose={() => setFeedbackVisible(false)}
      >
        <KeyboardAvoidingView
          behavior={Platform.OS === "ios" ? "padding" : "height"}
          className="flex-1 justify-end bg-black/50"
        >
          <View className="bg-surface rounded-t-3xl p-6 border-t border-slate-200">
            <View className="flex-row items-center justify-between mb-4">
              <Text className="text-lg font-extrabold text-darkBase">
                PHI Detection Verification
              </Text>
              <TouchableOpacity onPress={() => setFeedbackVisible(false)}>
                <Ionicons name="close-circle" size={26} color={DengueGuardianColors.textMuted} />
              </TouchableOpacity>
            </View>

            <Text className="text-xs text-textMuted mb-3">
              Confirm whether the bounding boxes match real breeding containers at this site:
            </Text>

            {/* Accurate vs False Positive Toggle Buttons */}
            <View className="flex-row justify-between mb-4">
              <TouchableOpacity
                onPress={() => setIsAccurate(true)}
                className={`flex-1 py-3 rounded-xl border mr-2 flex-row items-center justify-center ${
                  isAccurate ? "bg-mintSurface border-primary" : "bg-slate-50 border-slate-200"
                }`}
              >
                <Ionicons
                  name="checkmark-circle"
                  size={18}
                  color={isAccurate ? DengueGuardianColors.riskCleared : DengueGuardianColors.textMuted}
                />
                <Text
                  className="text-xs font-bold ml-1.5"
                  style={{ color: isAccurate ? DengueGuardianColors.primary : DengueGuardianColors.textMuted }}
                >
                  Accurate
                </Text>
              </TouchableOpacity>

              <TouchableOpacity
                onPress={() => setIsAccurate(false)}
                className={`flex-1 py-3 rounded-xl border ml-2 flex-row items-center justify-center ${
                  !isAccurate ? "bg-rose-50 border-rose-400" : "bg-slate-50 border-slate-200"
                }`}
              >
                <Ionicons
                  name="alert-circle"
                  size={18}
                  color={!isAccurate ? DengueGuardianColors.riskHigh : DengueGuardianColors.textMuted}
                />
                <Text
                  className="text-xs font-bold ml-1.5"
                  style={{ color: !isAccurate ? DengueGuardianColors.riskHigh : DengueGuardianColors.textMuted }}
                >
                  False Positive
                </Text>
              </TouchableOpacity>
            </View>

            {/* PHI Officer Badge Input */}
            <Text className="text-xs font-bold text-darkBase mb-1">PHI Officer ID</Text>
            <TextInput
              value={phiId}
              onChangeText={setPhiId}
              placeholder="PHI-01"
              className="bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs text-darkBase mb-3"
            />

            {/* Optional or False-Positive Field Notes Input */}
            <Text className="text-xs font-bold text-darkBase mb-1">
              {isAccurate ? "Field Notes (Optional)" : "False Positive / Missed Object Notes"}
            </Text>
            <TextInput
              value={notes}
              onChangeText={setNotes}
              placeholder="e.g., Verified 3 tires and 4 bottles on site"
              multiline
              numberOfLines={3}
              textAlignVertical="top"
              className="bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs text-darkBase mb-5 h-20"
            />

            {/* Submit Feedback Button */}
            <TouchableOpacity
              disabled={submitting}
              onPress={handleSubmitFeedback}
              className="bg-primary active:bg-secondary py-3.5 rounded-xl items-center flex-row justify-center"
            >
              {submitting ? (
                <ActivityIndicator size="small" color="#FFFFFF" />
              ) : (
                <>
                  <Ionicons name="send" size={16} color="#FFFFFF" style={{ marginRight: 8 }} />
                  <Text className="text-white font-bold text-sm">Submit Verification</Text>
                </>
              )}
            </TouchableOpacity>
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </View>
  );
}