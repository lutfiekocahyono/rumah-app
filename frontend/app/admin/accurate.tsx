import React, { useCallback, useEffect, useState } from "react";
import { View, Text, StyleSheet, Pressable, TextInput, ActivityIndicator, ScrollView } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing, formatIDR } from "@/src/theme";
import { api, type AccurateItem, type AccurateSettings, type AccurateStoreRow } from "@/src/api";
import { ScreenHeader } from "@/src/components/screen-header";
import { ConfirmDialog } from "@/src/components/confirm-dialog";
import { fmtDate } from "@/src/utils/date";
import { AccurateGuide } from "@/src/components/accurate-guide";
import { AccurateSync } from "@/src/components/accurate-sync";
import { AccurateAutoOrders } from "@/src/components/accurate-auto-orders";
import { AccurateInvoices } from "@/src/components/accurate-invoices";

type Msg = { ok: boolean; text: string } | null;

function Note({ msg, testID }: { msg: Msg; testID: string }) {
  return msg ? <Text style={[styles.small, { color: msg.ok ? colors.success : colors.error }]} testID={`${testID}-${msg.ok ? "ok" : "error"}`}>{msg.text}</Text> : null;
}

/** Pengaturan Accurate Online — Tahap 1: kunci API, uji koneksi, pemetaan gudang, pratinjau barang (baca-saja). */
export default function AccurateSettingsScreen() {
  const insets = useSafeAreaInsets();
  const [s, setS] = useState<AccurateSettings | null>(null);
  const [token, setToken] = useState("");
  const [secret, setSecret] = useState("");
  const [dbId, setDbId] = useState("");
  const [appName, setAppName] = useState("");
  const [appKey, setAppKey] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<Msg>(null);
  const [stores, setStores] = useState<AccurateStoreRow[]>([]);
  const [sid, setSid] = useState("pgs-official");
  const [whs, setWhs] = useState<{ id: number; name: string }[] | null>(null);
  const [myWh, setMyWh] = useState("");
  const [items, setItems] = useState<{ items: AccurateItem[]; page: number; page_count: number; total: number } | null>(null);
  const [wh, setWh] = useState("");
  const [askDelete, setAskDelete] = useState(false);
  const [dataMsg, setDataMsg] = useState<Msg>(null);

  const loadStores = useCallback(() => { api.accurateStores().then((r) => setStores(r.items)).catch(() => {}); }, []);
  const apply = (x: AccurateSettings) => { setS(x); setDbId(x.database_id); setAppName(x.app_name || ""); setMyWh(x.warehouse); loadStores(); };
  useEffect(() => {
    setS(null); setWhs(null); setItems(null); setMsg(null); setDataMsg(null); setToken(""); setSecret(""); setAppKey(""); setWh("");
    api.accurateSettings(sid).then(apply).catch((e) => setMsg({ ok: false, text: e.message }));
  }, [sid]);
  const cur = stores.find((x) => x.store_id === sid);
  const branch = !!cur?.branch;

  const run = async (key: string, fn: () => Promise<void>, set = setMsg) => {
    setBusy(key);
    set(null);
    try { await fn(); } catch (e: any) { set({ ok: false, text: e.message }); } finally { setBusy(""); }
  };
  const save = () => run("save", async () => {
    apply(await api.accurateSave(sid, { api_token: token, signature_secret: secret, database_id: dbId, app_name: appName, app_key: appKey }));
    setToken(""); setSecret(""); setAppKey("");
    setMsg({ ok: true, text: "Kunci tersimpan terenkripsi. Tekan Uji Koneksi." });
  });
  const test = () => run("test", async () => {
    try { const x = await api.accurateTest(sid); apply(x); setMsg({ ok: true, text: x.last_test_message }); }
    finally { api.accurateSettings(sid).then(apply).catch(() => {}); }
  });
  const loadWh = () => run("wh", async () => { setWhs((await api.accurateWarehouses(sid)).items); }, setDataMsg);
  const saveMap = () => run("map", async () => { apply(await api.accurateSaveWarehouse(sid, myWh)); setDataMsg({ ok: true, text: "Gudang toko ini tersimpan" }); }, setDataMsg);
  const loadItems = useCallback((page: number) => run("items", async () => { setItems(await api.accurateItems(sid, page, wh)); }, setDataMsg), [wh, sid]);
  const remove = () => { setAskDelete(false); run("del", async () => { apply(await api.accurateDelete(sid)); setWhs(null); setItems(null); setMsg({ ok: true, text: "Kunci Accurate toko ini dihapus" }); }); };

  const connected = !!s?.last_test_ok;
  return (
    <View style={[styles.root, { paddingTop: insets.top }]} testID="accurate-screen">
      <ScreenHeader title="Integrasi Accurate Online" />
      <ScrollView contentContainerStyle={[styles.body, { paddingBottom: insets.bottom + spacing.xl }]} keyboardShouldPersistTaps="handled">
        <View style={styles.banner} testID="accurate-phase">
          <Icon name="shield-checkmark-outline" size={20} color={colors.brandPrimary} />
          <Text style={[styles.small, { flex: 1 }]}>
            Aplikasi membaca barang, harga, gudang & stok dari Accurate (selalu dengan pratinjau sebelum disimpan di PGS). Yang ditulis ke Accurate hanya faktur penjualan yang Anda konfirmasi dan Pesanan Penjualan (otomatis jika dinyalakan per toko).
          </Text>
        </View>

        <AccurateGuide />

        <View style={styles.card} testID="accurate-stores">
          <Text style={styles.h}>Pilih toko</Text>
          <Text style={styles.small}>Setiap toko/cabang memakai akun Accurate-nya sendiri. Toko yang belum mengisi kunci tidak memengaruhi toko lain.</Text>
          {stores.map((x) => {
            const dot = x.state === "connected" ? colors.success : x.state === "failed" ? colors.error : x.state === "untested" ? colors.warning : colors.muted;
            const label = x.state === "connected" ? `Terhubung${x.database_name ? ` · ${x.database_name}` : ""}` : x.state === "failed" ? "Gagal terhubung" : x.state === "untested" ? "Kunci tersimpan, belum diuji" : "Belum terhubung";
            return (
              <Pressable key={x.store_id} testID={`accurate-store-${x.store_id}`} onPress={() => setSid(x.store_id)}
                style={[styles.storeRow, sid === x.store_id && styles.storeOn]}>
                <Icon name={sid === x.store_id ? "radio-button-on" : "radio-button-off"} size={18} color={sid === x.store_id ? colors.brandPrimary : colors.muted} />
                <View style={{ flex: 1 }}>
                  <Text style={styles.label}>{x.name}</Text>
                  <Text style={styles.small} testID={`accurate-store-app-${x.store_id}`}>{x.app_name ? `Aplikasi: ${x.app_name}` : "Aplikasi Accurate belum diisi"}</Text>
                  <Text style={[styles.small, { color: dot }]} testID={`accurate-store-state-${x.store_id}`}>● {label}</Text>
                </View>
              </Pressable>
            );
          })}
        </View>

        <View style={styles.card}>
          <Text style={styles.h}>1. Kunci API · {cur?.name ?? sid}</Text>
          <Text style={styles.small}>Setiap cabang memakai aplikasi Accurate sendiri. Di Accurate cabang ini: Accurate Store → Aplikasi Saya → buat aplikasi & API Token khusus cabang ini, lalu salin ke sini. Token/secret yang sudah dipakai cabang lain akan ditolak. Kunci disimpan terenkripsi di server dan tidak pernah ditampilkan lagi.</Text>
          {s?.configured ? <Text style={styles.small} testID="accurate-hints">Tersimpan: token {s.token_hint} · secret {s.secret_hint}{s.app_key_hint ? ` · app key ${s.app_key_hint}` : ""}{s.updated_at ? ` · ${fmtDate(s.updated_at)}` : ""}</Text> : null}
          <TextInput testID="accurate-app-name" value={appName} onChangeText={setAppName} placeholder="Nama aplikasi Accurate cabang ini"
            placeholderTextColor={colors.muted} style={styles.input} />
          <TextInput testID="accurate-app-key" value={appKey} onChangeText={setAppKey} secureTextEntry autoCapitalize="none" autoCorrect={false}
            placeholder={s?.app_key_hint ? "App Key baru (opsional)" : "App Key / Client ID (opsional)"} placeholderTextColor={colors.muted} style={styles.input} />
          <TextInput testID="accurate-token" value={token} onChangeText={setToken} secureTextEntry autoCapitalize="none" autoCorrect={false}
            placeholder={s?.configured ? "API Token baru (opsional)" : "API Token"} placeholderTextColor={colors.muted} style={styles.input} />
          <TextInput testID="accurate-secret" value={secret} onChangeText={setSecret} secureTextEntry autoCapitalize="none" autoCorrect={false}
            placeholder={s?.configured ? "Signature Secret baru (opsional)" : "Signature Secret"} placeholderTextColor={colors.muted} style={styles.input} />
          <TextInput testID="accurate-db" value={dbId} onChangeText={setDbId} autoCapitalize="none" placeholder="ID Database (opsional)"
            placeholderTextColor={colors.muted} style={styles.input} />
          <View style={styles.row}>
            <Pressable testID="accurate-save" style={styles.primary} onPress={save} disabled={!!busy}>
              {busy === "save" ? <ActivityIndicator color={colors.onBrandPrimary} /> : <Text style={styles.primaryText}>Simpan Kunci</Text>}
            </Pressable>
            <Pressable testID="accurate-test" style={[styles.outline, !s?.configured && { opacity: 0.5 }]} onPress={test} disabled={!!busy || !s?.configured}>
              {busy === "test" ? <ActivityIndicator color={colors.brandPrimary} /> : <Text style={styles.outlineText}>Uji Koneksi</Text>}
            </Pressable>
          </View>
          {msg && !(s?.last_test_at && msg.text === s.last_test_message) ? <Note msg={msg} testID="accurate-msg" /> : null}
          {s?.last_test_at ? (
            <Text style={[styles.small, { color: s.last_test_ok ? colors.success : colors.error }]} testID="accurate-status">
              {s.last_test_ok ? "● Terhubung" : "● Gagal"} · {fmtDate(s.last_test_at)} · {s.last_test_message}
            </Text>
          ) : null}
          {s?.configured ? (
            <Pressable testID="accurate-delete" onPress={() => setAskDelete(true)} hitSlop={8}><Text style={[styles.small, { color: colors.error }]}>Hapus kunci Accurate</Text></Pressable>
          ) : null}
        </View>

        <View style={[styles.card, !connected && { opacity: 0.6 }]}>
          <Text style={styles.h}>2. Gudang Accurate toko ini</Text>
          <Text style={styles.small}>Stok {cur?.name ?? "toko ini"} diambil dari gudang ini (di akun Accurate toko ini), dan fakturnya memakai gudang yang sama.{s?.warehouse ? ` Tersimpan: ${s.warehouse}` : " Belum dipilih."}</Text>
          <Pressable testID="accurate-load-wh" style={styles.outline} onPress={loadWh} disabled={!connected || !!busy}>
            {busy === "wh" ? <ActivityIndicator color={colors.brandPrimary} /> : <Text style={styles.outlineText}>Muat Daftar Gudang</Text>}
          </Pressable>
          {whs ? (
            <View style={styles.pills} testID="accurate-wh-list">
              {[{ id: 0, name: "" }, ...whs].map((w) => (
                <Pressable key={w.id} testID={`accurate-wh-${w.name || "none"}`} style={[styles.pill, myWh === w.name && styles.pillOn]} onPress={() => setMyWh(w.name)}>
                  <Text style={[styles.pillText, myWh === w.name && { color: colors.onBrandPrimary }]}>{w.name || "Tidak dipilih"}</Text>
                </Pressable>
              ))}
            </View>
          ) : null}
          {whs ? (
            <Pressable testID="accurate-save-map" style={styles.primary} onPress={saveMap} disabled={!!busy}>
              <Text style={styles.primaryText}>Simpan Gudang</Text>
            </Pressable>
          ) : null}
        </View>

        <View style={[styles.card, !connected && { opacity: 0.6 }]}>
          <Text style={styles.h}>3. Pratinjau Barang Accurate</Text>
          <Text style={styles.small}>Kode barang Accurate dicocokkan dengan SKU produk PGS. Belum ada data yang disalin ke aplikasi.</Text>
          {whs?.length ? (
            <View style={styles.pills}>
              {[{ id: 0, name: "" }, ...whs].map((w) => (
                <Pressable key={w.id} style={[styles.pill, wh === w.name && styles.pillOn]} onPress={() => setWh(w.name)}>
                  <Text style={[styles.pillText, wh === w.name && { color: colors.onBrandPrimary }]}>{w.name || "Semua gudang"}</Text>
                </Pressable>
              ))}
            </View>
          ) : null}
          <Pressable testID="accurate-load-items" style={styles.outline} onPress={() => loadItems(1)} disabled={!connected || !!busy}>
            {busy === "items" ? <ActivityIndicator color={colors.brandPrimary} /> : <Text style={styles.outlineText}>Tampilkan Barang</Text>}
          </Pressable>
          {items ? (
            <View style={{ gap: 6 }} testID="accurate-items">
              <Text style={styles.small}>{items.total} barang · halaman {items.page}/{items.page_count}</Text>
              {items.items.map((i) => (
                <View key={i.id} style={styles.item}>
                  <Text style={[styles.label, { flex: 1 }]} numberOfLines={2}>{i.no} · {i.name}</Text>
                  <Text style={styles.small}>{i.price != null ? formatIDR(i.price) : "–"}{i.stock != null ? ` · stok ${i.stock}` : ""}</Text>
                  <Text style={[styles.small, { color: i.pgs_product_id ? colors.success : colors.muted }]}>{i.pgs_product_id ? "✓ cocok di PGS" : "belum ada di PGS"}</Text>
                </View>
              ))}
              <View style={styles.row}>
                <Pressable style={styles.outline} disabled={items.page <= 1 || !!busy} onPress={() => loadItems(items.page - 1)}><Text style={styles.outlineText}>‹ Sebelumnya</Text></Pressable>
                <Pressable style={styles.outline} disabled={items.page >= items.page_count || !!busy} onPress={() => loadItems(items.page + 1)}><Text style={styles.outlineText}>Berikutnya ›</Text></Pressable>
              </View>
            </View>
          ) : null}
          <Note msg={dataMsg} testID="accurate-data-msg" />
        </View>

        {s ? <AccurateSync key={`sync-${sid}`} storeId={sid} branch={branch} connected={connected} lastSyncAt={s.last_sync_at} /> : null}
        {s ? <AccurateAutoOrders key={`so-${sid}-${s.updated_at ?? ""}-${s.last_test_ok}`} storeId={sid} connected={connected} enabled={!!s.auto_sales_order} /> : null}
        {s ? <AccurateInvoices key={`inv-${sid}`} storeId={sid} connected={connected} customerNo={s.customer_no ?? ""} shippingItemNo={s.shipping_item_no ?? ""} /> : null}
      </ScrollView>
      <ConfirmDialog visible={askDelete} title="Hapus kunci Accurate toko ini?" message="Hanya koneksi toko ini yang diputus. Toko lain dan data di Accurate tidak berubah."
        confirmLabel="Hapus" onConfirm={remove} onCancel={() => setAskDelete(false)} />
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.surfaceSecondary },
  body: { padding: spacing.lg, gap: spacing.md, width: "100%", maxWidth: 720, alignSelf: "center" },
  banner: { flexDirection: "row", gap: spacing.sm, alignItems: "center", padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.brandTertiary },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.sm },
  h: { fontSize: fontSize.base, fontWeight: "700", color: colors.onSurface },
  small: { fontSize: 13, color: colors.onSurfaceSecondary },
  label: { fontSize: 13, fontWeight: "600", color: colors.onSurface },
  input: { minHeight: 48, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, paddingHorizontal: spacing.md, color: colors.onSurface, backgroundColor: colors.surface },
  row: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  primary: { minHeight: 44, borderRadius: radius.pill, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", paddingHorizontal: spacing.lg },
  primaryText: { color: colors.onBrandPrimary, fontWeight: "600" },
  outline: { minHeight: 44, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", paddingHorizontal: spacing.lg },
  outlineText: { color: colors.brandPrimary, fontWeight: "600" },
  pills: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  pill: { minHeight: 36, paddingHorizontal: spacing.md, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, justifyContent: "center" },
  pillOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  pillText: { fontSize: 13, color: colors.onSurface },
  storeRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, minHeight: 52, paddingHorizontal: spacing.sm, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border },
  storeOn: { borderColor: colors.brandPrimary, backgroundColor: colors.brandTertiary },
  item: { gap: 2, paddingVertical: 6, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
});
