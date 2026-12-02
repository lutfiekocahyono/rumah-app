import React, { useCallback, useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, Pressable, ActivityIndicator, KeyboardAvoidingView, Platform } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Icon from "@react-native-vector-icons/ionicons";
import * as Clipboard from "expo-clipboard";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import { api, type AdminStore, type AgentKey } from "@/src/api";
import { fmtDate } from "@/src/utils/date";
import { ScreenHeader } from "@/src/components/screen-header";
import { ConfirmDialog } from "@/src/components/confirm-dialog";
import { AgentAuditList } from "@/src/components/agent-audit";
import { adminStyles, Card, Field, PrimaryButton } from "@/src/components/admin-form";

const BASE = process.env.EXPO_PUBLIC_BACKEND_URL;

function CopyButton({ label, value, testID }: { label: string; value: string; testID: string }) {
  const [done, setDone] = useState(false);
  const copy = async () => { await Clipboard.setStringAsync(value); setDone(true); setTimeout(() => setDone(false), 1500); };
  return (
    <Pressable testID={testID} style={styles.copyBtn} onPress={copy} accessibilityLabel={label}>
      <Icon name={done ? "checkmark" : "copy-outline"} size={16} color={colors.onBrandPrimary} />
      <Text style={styles.copyText}>{done ? "Tersalin" : label}</Text>
    </Pressable>
  );
}

/** Super Admin: per-branch access keys for Hermes Agent (MCP) / any AI agent (REST). Key is shown once. */
export default function AgentKeysScreen() {
  const insets = useSafeAreaInsets();
  const [keys, setKeys] = useState<AgentKey[] | null>(null);
  const [stores, setStores] = useState<AdminStore[]>([]);
  const [sid, setSid] = useState("");
  const [name, setName] = useState("Hermes");
  const [mode, setMode] = useState<"read" | "write">("read");
  const [fresh, setFresh] = useState<{ key: string; store: string } | null>(null);
  const [revoke, setRevoke] = useState<AgentKey | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState({ err: "", ok: "" });

  const load = useCallback(() => { api.agentKeys().then(setKeys).catch((e) => setMsg({ err: e.message, ok: "" })); }, []);
  useEffect(() => {
    load();
    api.adminStores().then((s) => { const act = s.filter((x) => x.status === "active"); setStores(act); setSid((v) => v || act[0]?.store_id || ""); }).catch(() => {});
  }, [load]);

  const create = async () => {
    setBusy(true); setMsg({ err: "", ok: "" });
    try {
      const k = await api.createAgentKey({ store_id: sid, name: name.trim() || "Hermes", mode });
      setFresh({ key: k.api_key, store: k.store_name });
      load();
    } catch (e: any) { setMsg({ err: e.message, ok: "" }); } finally { setBusy(false); }
  };
  const doRevoke = async () => {
    const k = revoke; setRevoke(null);
    if (!k) return;
    try { await api.revokeAgentKey(k.key_id); setMsg({ err: "", ok: `Kunci ${k.hint} dicabut` }); load(); } catch (e: any) { setMsg({ err: e.message, ok: "" }); }
  };

  const yaml = (key: string) => `mcp_servers:\n  pgs:\n    url: "${BASE}/api/agent/mcp"\n    headers:\n      Authorization: "Bearer ${key}"`;

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={[adminStyles.root, { paddingTop: insets.top }]} testID="agent-keys-screen">
      <ScreenHeader title="Koneksi Hermes Agent" />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: insets.bottom + spacing["2xl"] }} keyboardShouldPersistTaps="handled">
        <Text style={adminStyles.muted}>
          Hubungkan Hermes Agent (atau agen AI lain) ke satu toko/cabang. Agen bisa membaca katalog, harga & stok, pesanan (termasuk nama & no HP pembeli)
          dan ringkasan penjualan. Kunci mode &quot;Baca + aksi&quot; juga boleh mengubah status pesanan, stok, harga, menarik produk/harga/stok dari Accurate,
          dan mengirim pesanan ke Accurate sebagai Pesanan Penjualan. Semua aksi tercatat.
        </Text>

        {fresh ? (
          <Card>
            <Text style={adminStyles.section}>Kunci baru untuk {fresh.store}</Text>
            <Text style={adminStyles.err}>Salin sekarang — kunci ini tidak akan ditampilkan lagi.</Text>
            <Text selectable style={styles.code} testID="agent-new-key">{fresh.key}</Text>
            <CopyButton testID="agent-copy-key" label="Salin Kunci" value={fresh.key} />
            <Text style={adminStyles.section}>Tempel di ~/.hermes/config.yaml</Text>
            <Text selectable style={styles.code} testID="agent-yaml">{yaml(fresh.key)}</Text>
            <CopyButton testID="agent-copy-yaml" label="Salin Konfigurasi" value={yaml(fresh.key)} />
            <Text style={adminStyles.muted}>Lalu jalankan /reload mcp di Hermes (atau hermes mcp test). REST: POST {BASE}/api/agent/v1/tools/&lt;nama_tool&gt;</Text>
            <PrimaryButton testID="agent-fresh-done" label="Sudah saya salin" variant="outline" onPress={() => setFresh(null)} />
          </Card>
        ) : null}

        <Card>
          <Text style={adminStyles.section}>Buat kunci baru</Text>
          <Text style={adminStyles.muted}>Toko/cabang</Text>
          <View style={styles.pills}>
            {stores.map((s) => (
              <Pressable key={s.store_id} testID={`agent-store-${s.store_id}`} onPress={() => setSid(s.store_id)} style={[styles.pill, sid === s.store_id && styles.pillOn]}>
                <Text style={[styles.pillText, sid === s.store_id && { color: colors.onBrandPrimary }]}>{s.name}</Text>
              </Pressable>
            ))}
          </View>
          <Field testID="agent-key-name" label="Nama kunci" value={name} onChangeText={setName} maxLength={60} />
          <Text style={adminStyles.muted}>Hak akses</Text>
          <View style={styles.pills}>
            {([["read", "Hanya baca"], ["write", "Baca + aksi"]] as const).map(([m, l]) => (
              <Pressable key={m} testID={`agent-mode-${m}`} onPress={() => setMode(m)} style={[styles.pill, mode === m && styles.pillOn]}>
                <Text style={[styles.pillText, mode === m && { color: colors.onBrandPrimary }]}>{l}</Text>
              </Pressable>
            ))}
          </View>
          <PrimaryButton testID="agent-create" label="Buat Kunci" loading={busy} onPress={create} />
        </Card>

        {msg.err ? <Text style={adminStyles.err} testID="agent-error">{msg.err}</Text> : null}
        {msg.ok ? <Text style={adminStyles.ok}>{msg.ok}</Text> : null}

        <Text style={adminStyles.section}>Kunci aktif</Text>
        {!keys ? <ActivityIndicator color={colors.brandPrimary} /> : keys.length === 0 ? <Text style={adminStyles.muted}>Belum ada kunci.</Text> : keys.map((k) => (
          <Card key={k.key_id}>
            <View style={styles.row} testID={`agent-key-${k.key_id}`}>
              <Icon name="key-outline" size={18} color={colors.brandPrimary} />
              <View style={{ flex: 1 }}>
                <Text style={styles.title}>{k.name} · {k.store_name}</Text>
                <Text style={adminStyles.muted}>{k.hint} · {k.mode === "write" ? "Baca + aksi" : "Hanya baca"} · dipakai {k.last_used_at ? fmtDate(k.last_used_at) : "belum pernah"}</Text>
              </View>
              <Pressable testID={`agent-revoke-${k.key_id}`} hitSlop={8} style={styles.revoke} onPress={() => setRevoke(k)}>
                <Text style={styles.revokeText}>Cabut</Text>
              </Pressable>
            </View>
          </Card>
        ))}

        <AgentAuditList stores={stores} />
      </ScrollView>
      <ConfirmDialog visible={!!revoke} title="Cabut kunci ini?" message="Agen yang memakai kunci ini langsung tidak bisa terhubung lagi."
        confirmLabel="Cabut" onConfirm={doRevoke} onCancel={() => setRevoke(null)} />
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  code: { fontSize: 12, color: colors.onSurface, backgroundColor: colors.surfaceTertiary, padding: spacing.sm, borderRadius: radius.sm, fontFamily: Platform.select({ ios: "Menlo", default: "monospace" }) },
  pills: { flexDirection: "row", flexWrap: "wrap", gap: spacing.sm },
  pill: { paddingHorizontal: spacing.md, minHeight: 44, justifyContent: "center", borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border },
  pillOn: { backgroundColor: colors.brandPrimary, borderColor: colors.brandPrimary },
  pillText: { fontSize: 13, color: colors.onSurface },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  title: { fontSize: fontSize.sm, fontWeight: "600", color: colors.onSurface },
  revoke: { minHeight: 44, minWidth: 64, alignItems: "center", justifyContent: "center", borderRadius: radius.pill, borderWidth: 1, borderColor: colors.error },
  revokeText: { color: colors.error, fontWeight: "600", fontSize: 13 },
  copyBtn: { flexDirection: "row", gap: spacing.sm, alignItems: "center", justifyContent: "center", alignSelf: "flex-start", minHeight: 44, paddingHorizontal: spacing.lg, borderRadius: radius.pill, backgroundColor: colors.brandPrimary },
  copyText: { color: colors.onBrandPrimary, fontWeight: "600", fontSize: 13 },
});
