import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, ActivityIndicator, Pressable, Linking, Platform } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing, formatIDR } from "@/src/theme";
import { api, type Nota } from "@/src/api";
import { ScreenHeader } from "@/src/components/screen-header";

/** Faktur Penjualan — identical fields, order and format to the Accurate Online sales invoice of this store. */
export default function NotaScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const insets = useSafeAreaInsets();
  const [n, setN] = useState<Nota | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => { api.orderNota(String(id)).then(setN).catch((e) => setErr(e.message)); }, [id]);

  const print = async () => {
    const fresh = await api.orderNota(String(id)); // new short-lived link each time
    const url = api.notaPrintUrl(fresh.print_path);
    if (Platform.OS === "web") window.open(url, "_blank");
    else Linking.openURL(url);
  };

  const Row = ({ k, v }: { k: string; v: string }) => (
    <View style={styles.kv}><Text style={styles.k}>{k}</Text><Text style={styles.v}>{v}</Text></View>
  );

  return (
    <View style={[styles.root, { paddingTop: insets.top }]} testID="nota-screen">
      <ScreenHeader title="Faktur Penjualan" />
      {!n ? (err ? <Text style={styles.err}>{err}</Text> : <ActivityIndicator color={colors.brandPrimary} style={{ marginTop: spacing.xl }} />) : (
        <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: insets.bottom + spacing.xl }}>
          <View style={styles.card}>
            <Text style={styles.title}>Faktur Penjualan</Text>
            <Text style={styles.muted}>Pusat Grosir Sidoarjo · {n.branch_name}</Text>
            <Row k="No. Faktur" v={n.number} />
            <Row k="Tanggal" v={n.trans_date} />
            <Row k="Jatuh Tempo" v={n.due_date} />
            <Row k="Pelanggan" v={`${n.customer.customer_no ? `${n.customer.customer_no} · ` : ""}${n.customer.name}`} />
            <Row k="Kirim ke" v={n.to_address} />
            <Row k="Syarat Bayar" v={n.payment_term} />
            <Row k="Cabang" v={n.branch_name} />
            <Row k="Status" v={n.status_name} />
          </View>

          <View style={styles.card} testID="nota-items">
            <Text style={styles.h}>Rincian Barang</Text>
            {n.detail_item.map((x) => (
              <View key={x.seq} style={styles.line} testID={`nota-line-${x.seq}`}>
                <Text style={styles.lineName}>{x.seq}. {x.detail_name}</Text>
                <Text style={styles.muted}>Kode Barang: {x.item_no || "-"}{x.warehouse ? ` · Gudang: ${x.warehouse}` : ""}</Text>
                <View style={styles.between}>
                  <Text style={styles.v}>{x.quantity} {x.unit} × {formatIDR(x.unit_price)}{x.item_disc_percent ? ` · Diskon ${x.item_disc_percent}%` : ""}</Text>
                  <Text style={styles.amount}>{formatIDR(x.total_price)}</Text>
                </View>
              </View>
            ))}
          </View>

          <View style={styles.card} testID="nota-summary">
            <View style={styles.between}><Text style={styles.sv}>Sub Total</Text><Text style={styles.sv}>{formatIDR(n.sub_total)}</Text></View>
            {n.cash_discount ? <View style={styles.between}><Text style={styles.sv}>Diskon</Text><Text style={styles.sv}>- {formatIDR(n.cash_discount)}</Text></View> : null}
            {n.total_expense ? <View style={styles.between}><Text style={styles.sv}>Biaya Lain (Ongkir)</Text><Text style={styles.sv}>{formatIDR(n.total_expense)}</Text></View> : null}
            {n.tax1_amount ? <View style={styles.between}><Text style={styles.sv}>PPN</Text><Text style={styles.sv}>{formatIDR(n.tax1_amount)}</Text></View> : null}
            <View style={[styles.between, styles.totalRow]}><Text style={styles.total}>Total</Text><Text style={styles.total} testID="nota-total">{formatIDR(n.total_amount)}</Text></View>
            <Text style={styles.muted}>{n.description}</Text>
          </View>

          {n.accurate ? (
            <Text style={styles.muted} testID="nota-accurate">
              Accurate: {n.accurate.invoice.status === "sent" ? `faktur sudah terkirim (${n.accurate.invoice.number})` : "faktur belum dikirim"}
              {!n.accurate.warehouse ? " · gudang toko belum dipilih" : ""}
            </Text>
          ) : null}

          <Pressable testID="nota-print" style={styles.btn} onPress={print}>
            <Icon name="print-outline" size={18} color={colors.onBrandPrimary} />
            <Text style={styles.btnText}>Cetak / Unduh PDF</Text>
          </Pressable>
        </ScrollView>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.surfaceSecondary },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.sm },
  title: { fontSize: 20, fontWeight: "700", color: colors.onSurface },
  h: { fontSize: fontSize.base, fontWeight: "700", color: colors.onSurface },
  kv: { flexDirection: "row", gap: spacing.sm },
  k: { width: 110, fontSize: 13, color: colors.muted },
  v: { flex: 1, fontSize: 13, color: colors.onSurface },
  sv: { fontSize: 13, color: colors.onSurface },
  muted: { fontSize: 12, color: colors.muted },
  line: { gap: 2, paddingVertical: spacing.sm, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
  lineName: { fontSize: 14, fontWeight: "600", color: colors.onSurface },
  between: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: spacing.sm },
  amount: { fontSize: 14, fontWeight: "600", color: colors.onSurface },
  totalRow: { borderTopWidth: 1, borderTopColor: colors.border, paddingTop: spacing.sm },
  total: { fontSize: 16, fontWeight: "700", color: colors.onSurface },
  btn: { flexDirection: "row", gap: spacing.sm, alignItems: "center", justifyContent: "center", minHeight: 48, borderRadius: radius.pill, backgroundColor: colors.brandPrimary },
  btnText: { color: colors.onBrandPrimary, fontWeight: "600", fontSize: fontSize.base },
  err: { color: colors.error, padding: spacing.lg },
});
