import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, Pressable, ActivityIndicator, Linking } from "react-native";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import { api, type Order, type Shipment } from "@/src/api";
import { fmtDate } from "@/src/utils/date";

/** Biteship courier booking & live delivery status of an order. `canBook`: store/admin may (re)order the courier. */
export function ShipmentCard({ order, canBook = false }: { order: Order; canBook?: boolean }) {
  const [sh, setSh] = useState<Shipment | null>(order.biteship ?? null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const isBs = order.courier?.source === "biteship";

  const load = async (book = false) => {
    setBusy(true);
    setErr("");
    try { setSh(book ? await api.bookShipment(order.order_id) : await api.orderShipment(order.order_id)); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  useEffect(() => { if (isBs && order.biteship?.order_id) void load(); }, [order.order_id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!isBs) return null;
  const booked = !!sh?.order_id;
  const hist = [...(sh?.history ?? [])].reverse();
  return (
    <View style={styles.card} testID="shipment-card">
      <View style={styles.row}>
        <Icon name={order.courier?.instant ? "bicycle-outline" : "cube-outline"} size={18} color={colors.brandPrimary} />
        <Text style={styles.title}>Pengiriman {order.courier?.name}</Text>
        {sh?.mode === "test" || order.courier?.test ? <Text style={styles.tag}>Mode uji</Text> : null}
      </View>
      {!booked ? (
        <Text style={styles.muted} testID="shipment-waiting">
          {sh?.error ? `Gagal memesan kurir: ${sh.error}` : order.status === "pending" ? "Kurir dipesan otomatis setelah pembayaran diterima."
            : ["cancelled", "expired", "failed"].includes(order.status) ? "Pesanan dibatalkan, kurir tidak dipesan." : "Kurir sedang dipesan… ketuk Perbarui status."}
        </Text>
      ) : (
        <>
          <Text style={styles.status} testID="shipment-status">{sh?.status_label || sh?.status}</Text>
          {sh?.waybill_id ? <Text style={styles.text} testID="shipment-waybill">No. resi: {sh.waybill_id}</Text> : null}
          {sh?.driver_name ? <Text style={styles.text}>Kurir: {sh.driver_name}{sh.driver_phone ? ` · ${sh.driver_phone}` : ""}</Text> : null}
          {sh?.link ? (
            <Pressable hitSlop={8} onPress={() => Linking.openURL(sh.link!)} style={styles.linkBtn}>
              <Text style={styles.link}>Lacak di peta kurir</Text>
            </Pressable>
          ) : null}
          {hist.map((h, i) => (
            <View key={`${h.status}-${i}`} style={styles.step}>
              <View style={[styles.dot, i === 0 && { backgroundColor: colors.brandPrimary }]} />
              <View style={{ flex: 1 }}>
                <Text style={[styles.text, i === 0 && { fontWeight: "600" }]}>{h.note}</Text>
                {h.at ? <Text style={styles.muted}>{fmtDate(h.at)}</Text> : null}
              </View>
            </View>
          ))}
        </>
      )}
      {err ? <Text style={styles.err}>{err}</Text> : null}
      <View style={styles.actions}>
        {canBook && order.status === "paid" && !booked && sh?.error ? (
          <Pressable testID="shipment-book" style={styles.btn} onPress={() => load(true)} disabled={busy}>
            {busy ? <ActivityIndicator color={colors.brandPrimary} /> : <Text style={styles.btnText}>Pesan kurir sekarang</Text>}
          </Pressable>
        ) : !["pending", "cancelled", "expired", "failed"].includes(order.status) || booked ? (
          <Pressable testID="shipment-refresh" style={styles.btn} onPress={() => load()} disabled={busy}>
            {busy ? <ActivityIndicator color={colors.brandPrimary} /> : <Text style={styles.btnText}>Perbarui status</Text>}
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.surface, borderRadius: radius.md, padding: spacing.md, gap: spacing.sm, borderWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  title: { flex: 1, fontSize: fontSize.sm, fontWeight: "600", color: colors.onSurface },
  tag: { fontSize: 10, fontWeight: "700", color: colors.warning, borderWidth: 1, borderColor: colors.warning, borderRadius: radius.sm, paddingHorizontal: 6, paddingVertical: 1 },
  status: { fontSize: fontSize.base, fontWeight: "600", color: colors.brandPrimary },
  text: { fontSize: fontSize.sm, color: colors.onSurface, flexShrink: 1 },
  muted: { fontSize: 12, color: colors.muted },
  err: { fontSize: 12, color: colors.error },
  step: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start" },
  dot: { width: 10, height: 10, borderRadius: 5, marginTop: 4, backgroundColor: colors.border },
  actions: { flexDirection: "row", gap: spacing.sm },
  btn: { borderWidth: 1, borderColor: colors.brandPrimary, borderRadius: radius.pill, paddingHorizontal: spacing.md, minHeight: 44, justifyContent: "center", minWidth: 140, alignItems: "center" },
  btnText: { fontSize: 13, color: colors.brandPrimary, fontWeight: "600" },
  linkBtn: { minHeight: 32, justifyContent: "center" },
  link: { color: colors.brandPrimary, fontSize: 13, fontWeight: "600" },
});
