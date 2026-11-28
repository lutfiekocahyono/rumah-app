import React from "react";
import { Text, StyleSheet, Pressable } from "react-native";
import { useRouter } from "expo-router";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, radius, spacing } from "@/src/theme";

/** Opens the order's Faktur Penjualan (same format as Accurate). */
export function NotaButton({ orderId }: { orderId: string }) {
  const router = useRouter();
  return (
    <Pressable testID="open-nota" style={styles.btn} onPress={() => router.push(`/order/nota/${orderId}` as any)}>
      <Icon name="document-text-outline" size={18} color={colors.brandPrimary} />
      <Text style={styles.text}>Lihat Nota / Faktur</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  btn: { flexDirection: "row", gap: spacing.sm, alignItems: "center", justifyContent: "center", minHeight: 48, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.brandPrimary, backgroundColor: colors.surface },
  text: { color: colors.brandPrimary, fontWeight: "600" },
});
