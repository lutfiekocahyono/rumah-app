import React, { useCallback, useEffect, useState } from "react";
import { View, Text, Pressable, ActivityIndicator, Switch } from "react-native";

import { colors, formatIDR, spacing } from "@/src/theme";
import { api, type AccurateSalesOrderRow } from "@/src/api";
import { fmtDate } from "@/src/utils/date";
import { styles } from "@/src/components/accurate-sync";

const STATE: Record<string, { text: string; color: string }> = {
  none: { text: "Belum dikirim", color: colors.muted }, sending: { text: "Sedang dikirim", color: colors.warning },
  failed: { text: "Gagal", color: colors.error }, sent: { text: "Terkirim", color: colors.success },
};

/** Pesanan baru otomatis masuk sebagai Pesanan Penjualan di Accurate toko ini (nyala/mati per toko). */
export function AccurateAutoOrders({ storeId, connected, enabled }: { storeId: string; connected: boolean; enabled: boolean }) {
  const [on, setOn] = useState(enabled);
  const [rows, setRows] = useState<AccurateSalesOrderRow[] | null>(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => { setOn(enabled); }, [enabled]);
  const load = useCallback(() => { api.accurateSalesOrders(storeId).then((r) => setRows(r.items)).catch(() => setRows([])); }, [storeId]);
  useEffect(() => { if (connected) load(); }, [connected, load]);

  const run = async (k: string, fn: () => Promise<void>) => {
    setBusy(k); setMsg(null);
    try { await fn(); } catch (e: any) { setMsg({ ok: false, text: e.message }); } finally { setBusy(""); }
  };
  const toggle = (v: boolean) => run("toggle", async () => {
    const r = await api.accurateAutoSalesOrder(storeId, v);
    setOn(r.auto_sales_order);
    setMsg({ ok: true, text: v ? "Pesanan baru toko ini akan otomatis dikirim ke Accurate" : "Pengiriman otomatis dimatikan" });
  });
  const resend = (id: string) => run(`send-${id}`, async () => {
    try { await api.accurateSendSalesOrder(id); setMsg({ ok: true, text: `Pesanan ${id} sudah masuk ke Accurate` }); } finally { load(); }
  });

  return (
    <View style={styles.card} testID="accurate-auto-orders">
      <Text style={styles.h}>Pesanan Penjualan otomatis</Text>
      <Text style={styles.small}>Jika dinyalakan, setiap pesanan baru di toko ini langsung dibuat sebagai Pesanan Penjualan di akun Accurate toko ini. Pesanan yang gagal bisa dikirim ulang dari daftar di bawah.</Text>
      <View style={styles.switchRow}>
        <Text style={[styles.label, { flex: 1 }]}>Kirim otomatis</Text>
        {busy === "toggle" ? <ActivityIndicator color={colors.brandPrimary} /> : null}
        <Switch testID="accurate-auto-switch" value={on} onValueChange={toggle} disabled={!connected || !!busy}
          trackColor={{ true: colors.brandPrimary, false: colors.border }} style={{ minHeight: 44 }} />
      </View>
      {!connected ? <Text style={styles.small}>Hubungkan dan uji koneksi Accurate toko ini dulu.</Text> : null}
      {msg ? <Text style={[styles.small, { color: msg.ok ? colors.success : colors.error }]} testID="accurate-auto-msg">{msg.text}</Text> : null}
      {connected && rows === null ? <ActivityIndicator color={colors.brandPrimary} /> : null}
      {rows?.length === 0 ? <Text style={styles.small}>Belum ada pesanan di toko ini.</Text> : null}
      {rows?.map((o) => {
        const st = STATE[o.accurate_sales_order.status] ?? STATE.none;
        const canSend = o.accurate_sales_order.status === "failed" || o.accurate_sales_order.status === "none";
        return (
          <View key={o.order_id} style={[styles.item, { flexDirection: "column", alignItems: "stretch", gap: spacing.xs }]} testID={`accurate-so-${o.order_id}`}>
            <Text style={styles.label}>{o.order_id} · {formatIDR(o.total)}</Text>
            <Text style={styles.small}>{o.buyer || "–"} · {fmtDate(o.created_at)}</Text>
            <Text style={[styles.small, { color: st.color }]}>● {st.text}{o.accurate_sales_order.error ? `: ${o.accurate_sales_order.error}` : ""}</Text>
            {canSend && !["cancelled", "expired", "failed"].includes(o.status) ? (
              <Pressable testID={`accurate-so-send-${o.order_id}`} style={[styles.outline, { alignSelf: "flex-start" }]} onPress={() => resend(o.order_id)} disabled={!!busy}>
                {busy === `send-${o.order_id}` ? <ActivityIndicator color={colors.brandPrimary} /> : <Text style={styles.outlineText}>{o.accurate_sales_order.status === "failed" ? "Kirim ulang" : "Kirim sekarang"}</Text>}
              </Pressable>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}
