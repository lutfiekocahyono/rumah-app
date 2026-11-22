import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, Pressable, ActivityIndicator } from "react-native";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import { api, type BranchSuggest } from "@/src/api";
import { useAuth } from "@/src/auth-context";
import { useStore } from "@/src/store-context";
import * as Location from "expo-location";
import { openDirections, openDirectionsByAddress } from "@/src/utils/directions";

export type BuyerArea = { area: string; pin: { lat: number; lng: number } | null };
/** The buyer's place for "nearest branch": default saved address pin (most precise), else the phone's GPS
 *  (location permission is already given at app start), else the address area / city. */
export function useBuyerArea(): BuyerArea {
  const { user } = useAuth();
  const [v, setV] = useState<BuyerArea>({ area: "", pin: null });
  useEffect(() => {
    let alive = true;
    const gps = async (): Promise<{ lat: number; lng: number } | null> => {
      try {
        if (!(await Location.getForegroundPermissionsAsync()).granted) return null;
        const p = (await Location.getLastKnownPositionAsync()) ?? (await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }));
        return p ? { lat: p.coords.latitude, lng: p.coords.longitude } : null;
      } catch { return null; }
    };
    (async () => {
      const l = user ? await api.addresses().catch(() => []) : [];
      const d = l.find((a) => a.is_default) ?? l[0];
      const pin = d && d.lat != null && d.lng != null ? { lat: d.lat, lng: d.lng } : await gps();
      if (alive) setV({ area: d ? d.destination_label || d.city : "", pin });
    })();
    return () => { alive = false; };
  }, [user]);
  return v;
}

export function stockText(n: number) {
  if (n <= 0) return "Stok habis";
  if (n >= 9999) return "Stok tersedia";
  return n <= 5 ? `Sisa ${n}` : `Stok ${n}`;
}

/** Product page: stock at every branch, nearest first, with a one-tap switch. */
export function BranchAvailability({ productId, onSwitched }: { productId: string; onSwitched: () => void }) {
  const { area, pin } = useBuyerArea();
  const { storeId, choose } = useStore();
  const [data, setData] = useState<BranchSuggest | null>(null);
  useEffect(() => { api.productAvailability(productId, area, pin).then(setData).catch(() => {}); }, [productId, area, pin]);

  const near = data?.located && data.suggested ? data.stores.find((s) => s.store_id === data.suggested) : undefined;

  return (
    <View style={styles.box} testID="pd-branch-stock">
      <Text style={styles.title}>Ketersediaan di toko</Text>
      {near ? (
        <View style={styles.near} testID="pd-branch-nearest">
          <Icon name="location" size={16} color={colors.brandPrimary} />
          <View style={{ flex: 1, gap: 2 }}>
            <Text style={styles.nearText}>
              Toko terdekat dari lokasi Anda: <Text style={styles.nearName}>{near.name}</Text>
              {near.distance_km != null ? ` · ±${near.distance_km} km` : ""}
            </Text>
            {near.address ? <Text style={styles.sub}>{near.address}</Text> : null}
          </View>
        </View>
      ) : null}
      {!data ? <ActivityIndicator color={colors.brandPrimary} /> : data.stores.map((s) => {
        const n = s.stock[productId] ?? 0;
        const here = s.store_id === storeId;
        return (
          <View key={s.store_id} style={styles.row} testID={`pd-branch-${s.store_id}`}>
            <Icon name="storefront-outline" size={18} color={here ? colors.brandPrimary : colors.onSurfaceSecondary} />
            <View style={{ flex: 1 }}>
              <View style={styles.nameRow}>
                <Text style={[styles.name, here && { color: colors.brandPrimary }]} numberOfLines={1}>{s.name}</Text>
                {data.suggested === s.store_id ? <View style={styles.badge}><Text style={styles.badgeText}>Terdekat</Text></View> : null}
              </View>
              <Text style={styles.sub}>
                {s.distance_km != null ? (s.distance_km < 10 ? "Di dekat Anda · " : `±${s.distance_km} km · `) : ""}<Text style={{ color: n > 0 ? colors.success : colors.error, fontWeight: "600" }}>{stockText(n)}</Text>
              </Text>
              <Pressable
                testID={`pd-branch-directions-${s.store_id}`}
                hitSlop={8}
                style={styles.dir}
                onPress={() => s.pin_exact && s.lat != null && s.lng != null
                  ? openDirections(s.lat, s.lng, s.name)
                  : openDirectionsByAddress([s.name, s.address].filter(Boolean).join(", "))}
              >
                <Icon name="navigate-outline" size={13} color={colors.brandPrimary} />
                <Text style={styles.dirText}>Petunjuk arah ke toko</Text>
              </Pressable>
            </View>
            {here ? <Text style={styles.here}>Toko Anda</Text> : n > 0 ? (
              <Pressable testID={`pd-branch-switch-${s.store_id}`} style={styles.btn} onPress={async () => { await choose(s.store_id); onSwitched(); }}>
                <Text style={styles.btnText}>Belanja di sini</Text>
              </Pressable>
            ) : null}
          </View>
        );
      })}
      {data && !data.located ? <Text style={styles.hint}>Izinkan lokasi atau simpan alamat dengan pin untuk melihat toko terdekat.</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { backgroundColor: colors.surface, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth, borderColor: colors.border, padding: spacing.md, gap: spacing.sm },
  title: { fontSize: fontSize.base, fontWeight: "600", color: colors.onSurface },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.sm, minHeight: 48 },
  nameRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  name: { fontSize: fontSize.sm, fontWeight: "600", color: colors.onSurface, flexShrink: 1 },
  sub: { fontSize: 12, color: colors.muted },
  dir: { flexDirection: "row", alignItems: "center", gap: 4, alignSelf: "flex-start", paddingVertical: 4 },
  dirText: { fontSize: 12, color: colors.brandPrimary, fontWeight: "600" },
  badge: { backgroundColor: colors.brandTertiary, borderRadius: radius.sm, paddingHorizontal: 6, paddingVertical: 1 },
  badgeText: { fontSize: 10, fontWeight: "700", color: colors.brandPrimary },
  here: { fontSize: 12, color: colors.brandPrimary, fontWeight: "600" },
  btn: { borderWidth: 1, borderColor: colors.brandPrimary, borderRadius: radius.pill, paddingHorizontal: spacing.md, minHeight: 44, justifyContent: "center" },
  btnText: { fontSize: 12, color: colors.brandPrimary, fontWeight: "600" },
  hint: { fontSize: 12, color: colors.muted },
  near: { flexDirection: "row", gap: spacing.sm, padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.brandTertiary },
  nearText: { fontSize: fontSize.sm, color: colors.onSurface },
  nearName: { fontWeight: "700", color: colors.onSurface },
});
