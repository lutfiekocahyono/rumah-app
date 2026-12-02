import React, { useCallback, useEffect, useState } from "react";
import { View, Text, StyleSheet, Pressable, ActivityIndicator } from "react-native";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import { api, type AgentAudit } from "@/src/api";
import { fmtDate } from "@/src/utils/date";

const TOOL_LABEL: Record<string, string> = {
  update_order_status: "Ubah status pesanan", set_stock: "Ubah stok", set_price: "Ubah harga",
  accurate_sync_preview: "Pratinjau tarik Accurate", accurate_sync_apply: "Terapkan tarik Accurate",
  accurate_send_sales_order: "Kirim Pesanan Penjualan ke Accurate", accurate_send_invoice: "Kirim Faktur ke Accurate",
};

const brief = (a: Record<string, unknown>) =>
  Object.entries(a).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${k}: ${String(v)}`).join(" · ");

/** Hermes action log per branch (actions and failed calls), newest first. */
export function AgentAuditList({ stores }: { stores: { store_id: string; name: string }[] }) {
  const [sid, setSid] = useState("");
  const [rows, setRows] = useState<AgentAudit[] | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => {
    setRows(null); setErr("");
    api.agentAudit(sid || undefined).then(setRows).catch((e) => setErr(e.message));
  }, [sid]);
  useEffect(load, [load]);
  const name = (id: string) => stores.find((s) => s.store_id === id)?.name ?? id;

  return (
    <View style={{ gap: spacing.sm }} testID="agent-audit">
      <View style={styles.head}>
        <Text style={styles.h}>Riwayat aksi Hermes</Text>
        <Pressable testID="agent-audit-refresh" hitSlop={8} style={styles.icon} onPress={load}>
          <Icon name="refresh" size={18} color={colors.brandPrimary} />
        </Pressable>
      </View>
      <View style={styles.pills}>
        {[{ store_id: "", name: "Semua cabang" }, ...stores].map((s) => (
          <Pressable key={s.store_id || "all"} testID={`agent-audit-store-${s.store_id || "all"}`} onPress={() => setSid(s.store_id)}
            style={[styles.pill, sid === s.store_id && styles.pillOn]}>
            <Text style={[styles.pillText, sid === s.store_id && { color: colors.onBrandPrimary }]}>{s.name}</Text>
          </Pressable>
        ))}
      </View>
      {err ? <Text style={styles.err}>{err}</Text> : null}
      {!rows ? <ActivityIndicator color={colors.brandPrimary} /> : rows.length === 0 ? (
        <Text style={styles.muted} testID="agent-audit-empty">Belum ada aksi Hermes{sid ? ` di ${name(sid)}` : ""}.</Text>
      ) : rows.map((r, i) => (
        <View key={`${r.at}-${i}`} style={styles.row} testID={`agent-audit-row-${i}`}>
          <Icon name={r.ok ? "checkmark-circle" : "close-circle"} size={18} color={r.ok ? colors.success : colors.error} />
          <View style={{ flex: 1, gap: 2 }}>
            <Text style={styles.title}>{TOOL_LABEL[r.tool] ?? r.tool}</Text>
            <Text style={styles.muted}>{fmtDate(r.at)} · {name(r.store_id)}{r.key_name ? ` · kunci ${r.key_name}` : ""}</Text>
            {brief(r.args) ? <Text style={styles.muted} numberOfLines={2}>{brief(r.args)}</Text> : null}
            {r.ok ? null : <Text style={styles.err} numberOfLines={3}>Gagal: {r.error}</Text>}
          </View>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  h: { fontSize: fontSize.base, fontWeight: "700", color: colors.onSurface },
  icon: { minWidth: 44, minHeight: 44, alignItems: "center", justifyContent: "center" },
  pills: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  pill: { paddingHorizontal: spacing.md, minHeight: 44, justifyContent: "center", borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border },
  pillOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  pillText: { fontSize: 13, color: colors.onSurface },
  row: { flexDirection: "row", gap: spacing.sm, backgroundColor: colors.surface, borderRadius: radius.md, padding: spacing.md },
  title: { fontSize: fontSize.sm, fontWeight: "600", color: colors.onSurface },
  muted: { fontSize: 12, color: colors.muted },
  err: { fontSize: 12, color: colors.error },
});
