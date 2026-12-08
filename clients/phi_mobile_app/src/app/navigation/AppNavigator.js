import React from "react";
import { View, Platform, Image } from "react-native";
import { createBottomTabNavigator } from "@react-navigation/bottom-tabs";
import { createNativeStackNavigator } from "@react-navigation/native-stack";
import { NavigationContainer } from "@react-navigation/native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Ionicons } from "@expo/vector-icons";
import { DengueGuardianColors } from "../../shared/theme/colors";

// Import existing tab and stack screen components
import PHIDashboardScreen from "../../features/edge_ai_capture/screens/PHIDashboardScreen";
import RiskDetailScreen from "../../features/edge_ai_capture/screens/RiskDetailScreen";
import DetectionEvidenceScreen from "../../features/edge_ai_capture/screens/DetectionEvidenceScreen";
import RiskAlertsScreen from "../../features/edge_ai_capture/screens/RiskAlertsScreen";
import SpatioMapScreen from "../../features/spatio_mapping/screens/SpatioMapScreen";
import InspectionScreen from "../../features/phi_inspection/screens/InspectionScreen";
import PreventionScreen from "../../features/prevention/screens/PreventionScreen";

const Tab = createBottomTabNavigator();
const EdgeStack = createNativeStackNavigator();
const RootStack = createNativeStackNavigator();

// Keep nested stack for Edge AI tab so RiskDetailScreen preserves its parent tab header back arrow
function EdgeAIStackNavigator() {
  return (
    <EdgeStack.Navigator screenOptions={{ headerShown: false }}>
      <EdgeStack.Screen name="PHIDashboardScreen" component={PHIDashboardScreen} />
      <EdgeStack.Screen name="RiskDetailScreen" component={RiskDetailScreen} />
    </EdgeStack.Navigator>
  );
}

// Render the 4 unified bottom tabs with Oceanic & Eco-Clinical styling
function MainTabNavigator() {
  const insets = useSafeAreaInsets();
  const bottomInset = Platform.OS === "android" ? Math.max(insets.bottom, 14) : Math.max(insets.bottom, 16);
  const tabHeight = 64 + bottomInset;

  return (
    <Tab.Navigator
      screenOptions={({ route }) => ({
        headerStyle: {
          backgroundColor: DengueGuardianColors.primary,
          elevation: 4,
          shadowColor: "#000",
          shadowOffset: { width: 0, height: 2 },
          shadowOpacity: 0.1,
          shadowRadius: 3,
        },
        headerTintColor: DengueGuardianColors.surface,
        headerTitleStyle: {
          fontWeight: "700",
          fontSize: 18,
          letterSpacing: 0.3,
        },
        headerRight: () => (
          <View
            style={{
              marginRight: 16,
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <Image
              source={require("../../../assets/shield_transparent.png")}
              style={{ width: 34, height: 34 }}
              resizeMode="contain"
            />
          </View>
        ),
        tabBarStyle: {
          backgroundColor: DengueGuardianColors.surface,
          borderTopColor: DengueGuardianColors.borderLight,
          borderTopWidth: 1.5,
          height: tabHeight,
          paddingBottom: bottomInset,
          paddingTop: 8,
          elevation: 16,
          shadowColor: DengueGuardianColors.darkBase,
          shadowOffset: { width: 0, height: -3 },
          shadowOpacity: 0.08,
          shadowRadius: 8,
        },
        tabBarActiveTintColor: DengueGuardianColors.primary,
        tabBarInactiveTintColor: DengueGuardianColors.textMuted,
        tabBarLabelStyle: {
          fontSize: 11,
          fontWeight: "700",
          marginTop: 3,
          letterSpacing: 0.2,
        },
        tabBarItemStyle: {
          alignItems: "center",
          justifyContent: "center",
          paddingVertical: 2,
        },
        tabBarIcon: ({ focused, color }) => {
          const icons = {
            "Edge AI": focused ? "camera" : "camera-outline",
            "Risk Map": focused ? "map" : "map-outline",
            "Inspect": focused ? "clipboard" : "clipboard-outline",
            "Prevention": focused ? "shield-checkmark" : "shield-checkmark-outline",
          };
          return (
            <View
              style={{
                backgroundColor: focused ? DengueGuardianColors.mintSurface : "transparent",
                minWidth: 46,
                height: 28,
                borderRadius: 14,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Ionicons name={icons[route.name]} size={20} color={color} />
            </View>
          );
        },
      })}
    >
      <Tab.Screen
        name="Edge AI"
        component={EdgeAIStackNavigator}
        options={{
          headerTitle: "Edge AI Risk Node",
          tabBarLabel: "Edge AI",
        }}
      />
      <Tab.Screen
        name="Risk Map"
        component={SpatioMapScreen}
        options={{
          headerTitle: "Spatio-Temporal Map",
          tabBarLabel: "Risk Map",
        }}
      />
      <Tab.Screen
        name="Inspect"
        component={InspectionScreen}
        options={{
          headerTitle: "PHI Premise Inspection",
          tabBarLabel: "Inspect",
        }}
      />
      <Tab.Screen
        name="Prevention"
        component={PreventionScreen}
        options={{
          headerTitle: "Prevention Strategy",
          tabBarLabel: "Prevention",
        }}
      />
    </Tab.Navigator>
  );
}

// Wrap bottom tabs inside RootStack so DetectionEvidenceScreen and RiskAlertsScreen open from any tab
export default function AppNavigator() {
  return (
    <NavigationContainer>
      <RootStack.Navigator
        screenOptions={{
          headerStyle: { backgroundColor: DengueGuardianColors.primary },
          headerTintColor: DengueGuardianColors.surface,
          headerTitleStyle: { fontWeight: "700", fontSize: 18 },
        }}
      >
        <RootStack.Screen name="MainTabs" component={MainTabNavigator} options={{ headerShown: false }} />
        <RootStack.Screen
          name="DetectionEvidenceScreen"
          component={DetectionEvidenceScreen}
          options={{ title: "Detection Evidence" }}
        />
        <RootStack.Screen
          name="RiskAlertsScreen"
          component={RiskAlertsScreen}
          options={{ title: "Risk Alerts" }}
        />
      </RootStack.Navigator>
    </NavigationContainer>
  );
}