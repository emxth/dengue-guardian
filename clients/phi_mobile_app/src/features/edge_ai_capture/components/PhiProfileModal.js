import React, { useEffect, useState } from "react";
import {
  View,
  Text,
  Modal,
  TouchableOpacity,
  TextInput,
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { DengueGuardianColors } from "../../../shared/theme/colors";
import {
  DEFAULT_API_BASE_URL,
  getApiBaseUrl,
  getStoredPhiId,
  setApiBaseUrl,
  setStoredPhiId,
  testEdgeConnection,
} from "../../../shared/api/edgeApiClient";

export default function PhiProfileModal({ visible, onClose, isOnline, onEndpointUpdated }) {
  const [endpointInput, setEndpointInput] = useState(getApiBaseUrl());
  const [phiIdInput, setPhiIdInput] = useState("PHI-01");
  const [testing, setTesting] = useState(false);
  const [statusBanner, setStatusBanner] = useState(null);

  // Sync current stored endpoint URL and PHI badge ID whenever the modal opens
  useEffect(() => {
    if (visible) {
      setEndpointInput(getApiBaseUrl());
      setStatusBanner(null);
      getStoredPhiId().then((id) => setPhiIdInput(id));
    }
  }, [visible]);

  // Verify connectivity to the entered Raspberry Pi IP and save settings to AsyncStorage
  const handleTestAndSave = async () => {
    setTesting(true);
    setStatusBanner(null);
    try {
      const health = await testEdgeConnection(endpointInput);
      const savedUrl = await setApiBaseUrl(endpointInput);
      const savedPhi = await setStoredPhiId(phiIdInput);
      setEndpointInput(savedUrl);
      setPhiIdInput(savedPhi);
      setStatusBanner({
        ok: true,
        text: `Connected to ${health.node_id || "RPi-4"} (${health.cpu_temp_c ?? "--"}°C) • Saved`,
      });
      if (onEndpointUpdated) {
        onEndpointUpdated();
      }
    } catch (error) {
      setStatusBanner({
        ok: false,
        text: "Cannot reach Pi at this IP. Check hotspot/Wi-Fi and port 8000.",
      });
    } finally {
      setTesting(false);
    }
  };

  // Save the endpoint URL directly even while the Pi is currently powered off
  const handleSaveOffline = async () => {
    const savedUrl = await setApiBaseUrl(endpointInput);
    const savedPhi = await setStoredPhiId(phiIdInput);
    setEndpointInput(savedUrl);
    setPhiIdInput(savedPhi);
    setStatusBanner({
      ok: true,
      text: `Saved ${savedUrl} for next connection.`,
    });
    if (onEndpointUpdated) {
      onEndpointUpdated();
    }
  };

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : "height"}
        className="flex-1 justify-end bg-black/50"
      >
        <View className="bg-surface rounded-t-3xl p-6 border-t border-slate-200 max-h-[88%]">
          <ScrollView showsVerticalScrollIndicator={false}>
            {/* Modal Title Bar */}
            <View className="flex-row items-center justify-between mb-4">
              <View className="flex-row items-center">
                <View className="w-9 h-9 rounded-full bg-mintSurface items-center justify-center mr-2.5">
                  <Ionicons name="shield-checkmark" size={20} color={DengueGuardianColors.primary} />
                </View>
                <View>
                  <Text className="text-lg font-extrabold text-darkBase">
                    PHI Officer & Edge Node
                  </Text>
                  <Text className="text-[11px] text-textMuted">
                    Kaduwela MOH Division • Component 1
                  </Text>
                </View>
              </View>
              <TouchableOpacity onPress={onClose}>
                <Ionicons name="close-circle" size={26} color={DengueGuardianColors.textMuted} />
              </TouchableOpacity>
            </View>

            {/* Officer Identity Summary Card */}
            <View className="bg-background border border-slate-200 rounded-2xl p-4 mb-4">
              <View className="flex-row items-center justify-between mb-2">
                <Text className="text-xs font-bold text-textMuted uppercase">Field Officer</Text>
                <View
                  className={`px-2.5 py-0.5 rounded-full ${
                    isOnline ? "bg-emerald-50 border border-emerald-200" : "bg-amber-50 border border-amber-200"
                  }`}
                >
                  <Text
                    className="text-[10px] font-black"
                    style={{
                      color: isOnline ? DengueGuardianColors.riskCleared : DengueGuardianColors.riskMedium,
                    }}
                  >
                    {isOnline ? "PI ONLINE" : "PI OFFLINE"}
                  </Text>
                </View>
              </View>
              <Text className="text-base font-extrabold text-darkBase">Public Health Inspector</Text>
              <Text className="text-xs text-textMuted mt-0.5">
                Assigned Node: RPi-4-Node-01 • YOLOv8s ONNX
              </Text>
            </View>

            {/* PHI Badge ID Input */}
            <Text className="text-xs font-bold text-darkBase mb-1">PHI Officer Badge ID</Text>
            <TextInput
              value={phiIdInput}
              onChangeText={setPhiIdInput}
              placeholder="PHI-01"
              autoCapitalize="characters"
              className="bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs font-semibold text-darkBase mb-4"
            />

            {/* Dynamic Raspberry Pi Base URL Input */}
            <View className="flex-row items-center justify-between mb-1">
              <Text className="text-xs font-bold text-darkBase">Raspberry Pi Edge API URL</Text>
              <TouchableOpacity onPress={() => setEndpointInput(DEFAULT_API_BASE_URL)}>
                <Text className="text-[11px] font-bold text-primary">Reset Default</Text>
              </TouchableOpacity>
            </View>
            <TextInput
              value={endpointInput}
              onChangeText={setEndpointInput}
              placeholder="http://192.168.1.137:8000"
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
              className="bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs font-mono text-darkBase mb-2.5"
            />

            {/* Quick Network Preset Chips */}
            <View className="flex-row items-center mb-4">
              <TouchableOpacity
                onPress={() => setEndpointInput(DEFAULT_API_BASE_URL)}
                className="bg-mintSurface border border-primary/30 px-2.5 py-1 rounded-lg mr-2"
              >
                <Text className="text-[11px] font-bold text-primary">LAN Default (.137)</Text>
              </TouchableOpacity>
              <TouchableOpacity
                onPress={() => setEndpointInput("http://192.168.43.100:8000")}
                className="bg-slate-100 border border-slate-200 px-2.5 py-1 rounded-lg"
              >
                <Text className="text-[11px] font-semibold text-textMuted">Hotspot Preset</Text>
              </TouchableOpacity>
            </View>

            {/* Live Connection Verification Feedback Banner */}
            {statusBanner && (
              <View
                className={`p-3 rounded-xl border mb-4 flex-row items-center ${
                  statusBanner.ok ? "bg-emerald-50 border-emerald-200" : "bg-rose-50 border-rose-200"
                }`}
              >
                <Ionicons
                  name={statusBanner.ok ? "checkmark-circle" : "alert-circle"}
                  size={16}
                  color={statusBanner.ok ? DengueGuardianColors.riskCleared : DengueGuardianColors.riskHigh}
                />
                <Text
                  className="text-xs font-semibold ml-2 flex-1"
                  style={{
                    color: statusBanner.ok ? DengueGuardianColors.riskCleared : DengueGuardianColors.riskHigh,
                  }}
                >
                  {statusBanner.text}
                </Text>
              </View>
            )}

            {/* Action Buttons: Test & Save vs Save Offline */}
            <TouchableOpacity
              disabled={testing}
              onPress={handleTestAndSave}
              className="bg-primary active:bg-secondary py-3.5 rounded-xl flex-row items-center justify-center mb-2.5 shadow-sm"
            >
              {testing ? (
                <ActivityIndicator size="small" color="#FFFFFF" />
              ) : (
                <>
                  <Ionicons name="wifi" size={17} color="#FFFFFF" style={{ marginRight: 8 }} />
                  <Text className="text-white font-bold text-sm">Test & Save Pi Endpoint</Text>
                </>
              )}
            </TouchableOpacity>

            <TouchableOpacity
              disabled={testing}
              onPress={handleSaveOffline}
              className="bg-mintSurface border border-primary py-3 rounded-xl flex-row items-center justify-center"
            >
              <Ionicons name="save-outline" size={16} color={DengueGuardianColors.primary} style={{ marginRight: 6 }} />
              <Text className="text-primary font-bold text-xs">Save URL Without Testing</Text>
            </TouchableOpacity>
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}