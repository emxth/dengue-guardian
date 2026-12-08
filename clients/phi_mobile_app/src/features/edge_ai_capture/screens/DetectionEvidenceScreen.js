import React from "react";
import { View, Text } from "react-native";
import { DengueGuardianColors } from "../../../shared/theme/colors";

// Placeholder screen registered in Step 5 and built in full in Step 7
export default function DetectionEvidenceScreen() {
  return (
    <View className="flex-1 bg-background justify-center items-center p-6">
      <Text className="text-lg font-bold" style={{ color: DengueGuardianColors.primary }}>
        Camera Detection Evidence
      </Text>
      <Text className="text-xs text-textMuted mt-2 text-center">
        Annotated YOLO camera frame and PHI feedback modal will be wired in Step 7.
      </Text>
    </View>
  );
}