import React, { useCallback, useEffect, useState } from "react";
import { View, Text, StyleSheet, FlatList, RefreshControl, Pressable, ActivityIndicator } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import { api, type AdminStore } from "@/src/api";
import { ScreenHeader } from "@/src/components/screen-header";
import { adminStyles, Card, Field, PrimaryButton } from "@/src/components/admin-form";

const STATUS: Record<string, { label: string; color: string }> = {
  active: { label: "Aktif", color: colors.success },
  suspended: { label: "Nonaktif", color: colors.error },
  pending: { label: "Menunggu", color: colors.muted },
  rejected: { label: "Ditolak", color: colors.muted },
};

/** Super Admin: daftar semua toko, nonaktifkan / aktifkan, atau hapus (toko non-resmi). */
export default function AdminStores() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [list, setList] = useState<AdminStore[] | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.adminStores().then((l) => { setList(l); setErr(""); }).catch((e) => setErr(e.message)), []);
  useEffect(() => { void load(); }, [load]);

  return (
    <View style={[adminStyles.root, { paddingTop: insets.top }]} testID="admin-stores-screen">
      <ScreenHeader title="Daftar Toko" />
      {!list && !err ? <ActivityIndicator style={{ marginTop: spacing["2xl"] }} color={colors.brandPrimary} /> : (
        <FlatList
          data={list ?? []}
          keyExtractor={(s) => s.store_id}
          contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: insets.bottom + spacing["2xl"] }}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
          ListHeaderComponent={
            <View style={{ gap: spacing.sm }}>
              <PrimaryButton testID="stores-open-new" label="+ Buka Toko Baru" variant="outline" onPress={() => router.push("/admin/new-store" as any)} />
              {err ? <Text style={adminStyles.err}>{err}</Text> : null}
              <Text style={adminStyles.muted}>{list?.length ?? 0} toko. Toko nonaktif tidak tampil untuk pembeli dan tidak bisa menerima pesanan.</Text>
            </View>
          }
          renderItem={({ item }) => <StoreRow s={item} onChanged={load} />}
        />
      )}
    </View>
  );
}

function StoreRow({ s, onChanged }: { s: AdminStore; onChanged: () => Promise<void> | void }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [confirm, setConfirm] = useState("");
  const st = STATUS[s.status] ?? STATUS.pending;
  const active = s.status === "active";

  const toggle = async () => {
    setBusy(true); setMsg("");
    try { await api.adminSetStoreStatus(s.store_id, active ? "suspended" : "active"); await onChanged(); }
    catch (e: any) { setMsg(e.message); } finally { setBusy(false); }
  };
  const remove = async () => {
    setBusy(true); setMsg("");
    try { await api.adminDeleteStore(s.store_id, confirm); await onChanged(); }
    catch (e: any) { setMsg(e.message); setBusy(false); }
  };

  return (
    <Card>
      <View style={styles.top} testID={`store-row-${s.store_id}`}>
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={styles.name}>{s.name}{s.official ? " · Cabang resmi" : ""}</Text>
          <Text style={adminStyles.muted}>{s.city || "-"} · {s.product_count} produk</Text>
          <Text style={adminStyles.muted} numberOfLines={1}>Admin: {s.owner_name || "-"} {s.owner_email ? `(${s.owner_email})` : ""}</Text>
        </View>
        <View style={[styles.chip, { borderColor: st.color }]} testID={`store-status-${s.store_id}`}>
          <Text style={[styles.chipText, { color: st.color }]}>{st.label}</Text>
        </View>
      </View>
      <View style={styles.actions}>
        <Pressable style={styles.act} onPress={() => router.push(`/shop/${s.store_id}` as any)} testID={`store-view-${s.store_id}`}>
          <Icon name="eye-outline" size={16} color={colors.brandPrimary} /><Text style={styles.actText}>Lihat</Text>
        </Pressable>
        {!s.locked ? (
          <Pressable style={styles.act} onPress={toggle} disabled={busy} testID={`store-toggle-${s.store_id}`}>
            <Icon name={active ? "pause-circle-outline" : "play-circle-outline"} size={16} color={colors.brandPrimary} />
            <Text style={styles.actText}>{active ? "Nonaktifkan" : "Aktifkan"}</Text>
          </Pressable>
        ) : <Text style={adminStyles.muted}>Toko pusat, tidak bisa diubah</Text>}
        {s.deletable ? (
          <Pressable style={styles.act} onPress={() => { setDeleting((d) => !d); setConfirm(""); setMsg(""); }} testID={`store-delete-${s.store_id}`}>
            <Icon name="trash-outline" size={16} color={colors.error} /><Text style={[styles.actText, { color: colors.error }]}>Hapus</Text>
          </Pressable>
        ) : null}
      </View>
      {deleting ? (
        <View style={styles.danger}>
          <Text style={styles.dangerText}>
            Hapus permanen: toko, {s.product_count} produknya{s.official ? " (harga & stok cabang)" : ""}, dan akun admin tokonya ikut terhapus. Riwayat pesanan lama tetap tersimpan. Tindakan ini tidak bisa dibatalkan.
          </Text>
          <Field testID={`store-confirm-${s.store_id}`} label={`Ketik nama toko "${s.name}" untuk konfirmasi`} value={confirm} onChangeText={setConfirm} autoCapitalize="none" />
          <PrimaryButton testID={`store-delete-confirm-${s.store_id}`} label="Hapus Permanen" variant="danger" loading={busy}
            onPress={() => (confirm.trim().toLowerCase() === s.name.trim().toLowerCase() ? remove() : setMsg("Nama toko belum sesuai"))} />
        </View>
      ) : null}
      {msg ? <Text style={adminStyles.err} testID={`store-msg-${s.store_id}`}>{msg}</Text> : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  top: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start" },
  name: { fontSize: fontSize.base, fontWeight: "700", color: colors.onSurface },
  chip: { borderWidth: 1, borderRadius: radius.pill, paddingHorizontal: spacing.sm, paddingVertical: 2 },
  chipText: { fontSize: 12, fontWeight: "600" },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: spacing.lg, alignItems: "center" },
  act: { flexDirection: "row", alignItems: "center", gap: 4, minHeight: 44 },
  actText: { color: colors.brandPrimary, fontWeight: "600", fontSize: fontSize.sm },
  danger: { gap: spacing.sm, padding: spacing.md, borderRadius: radius.md, borderWidth: 1, borderColor: colors.error },
  dangerText: { fontSize: 13, color: colors.error },
});
