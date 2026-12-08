import React from "react";
import { View, Text } from "react-native";
import { DengueGuardianColors } from "../../../shared/theme/colors";

// Placeholder screen registered in Step 5 and built in full in Step 8
export default function RiskAlertsScreen() {
  return (
    <View className="flex-1 bg-background justify-center items-center p-6">
      <Text className="text-lg font-bold" style={{ color: DengueGuardianColors.primary }}>
        Risk Alerts Feed
      </Text>
      <Text className="text-xs text-textMuted mt-2 text-center">
        Read-only severity filters and breeding risk alert cards will be wired in Step 8.
      </Text>
    </View>
  );
}