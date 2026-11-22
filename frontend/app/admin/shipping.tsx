import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, KeyboardAvoidingView, Platform, ActivityIndicator, Linking, Pressable } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import { api, type BiteshipSettings, type ShippingSettings } from "@/src/api";
import { fmtDate } from "@/src/utils/date";
import { ScreenHeader } from "@/src/components/screen-header";
import { adminStyles, Card, digits, Field, PrimaryButton, ToggleRow } from "@/src/components/admin-form";

const COURIER_LABEL: Record<string, string> = {
  gojek: "GoSend (Gojek) · instan", grab: "GrabExpress · instan", lalamove: "Lalamove · instan",
  jne: "JNE · reguler", jnt: "J&T · reguler", sicepat: "SiCepat · reguler", anteraja: "AnterAja · reguler",
};

export default function AdminShippingSettings() {
  const insets = useSafeAreaInsets();
  const [b, setB] = useState<BiteshipSettings | null>(null);
  const [s, setS] = useState<ShippingSettings | null>(null);
  const [key, setKey] = useState("");
  const [weightText, setWeightText] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState({ err: "", ok: "" });

  useEffect(() => {
    api.biteshipSettings().then(setB).catch((e) => setMsg({ err: e.message, ok: "" }));
    api.shippingSettings().then((x) => { setS(x); setWeightText(String(x.default_weight_grams)); }).catch(() => {});
  }, []);

  const run = async (k: string, fn: () => Promise<string>) => {
    setBusy(k);
    setMsg({ err: "", ok: "" });
    try { setMsg({ err: "", ok: await fn() }); } catch (e: any) { setMsg({ err: e.message, ok: "" }); } finally { setBusy(""); }
  };
  const saveBs = (apiKey: string | null, next = b) => run(apiKey === null ? "bs" : "key", async () => {
    if (!next) return "";
    setB(await api.saveBiteship({ enabled: next.enabled, couriers: next.couriers, api_key: apiKey }));
    setKey("");
    return apiKey ? "API key disimpan dan sudah dicek" : apiKey === "" ? "API key dihapus — kembali ke mode uji" : "Pengaturan Biteship disimpan";
  });

  const webhook = b ? `${process.env.EXPO_PUBLIC_BACKEND_URL}${b.webhook_path}` : "";

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={[adminStyles.root, { paddingTop: insets.top }]} testID="admin-shipping-screen">
      <ScreenHeader title="Pengaturan Pengiriman" />
      {!b || !s ? <ActivityIndicator color={colors.brandPrimary} style={{ marginTop: spacing.xl }} /> : (
        <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: insets.bottom + spacing["2xl"] }} keyboardShouldPersistTaps="handled">
          <Text style={adminStyles.muted}>
            Ongkir dihitung Biteship dari pin cabang ke pin alamat pembeli. Pembeli memilih kurir instan (Gojek, Grab, Lalamove) atau reguler
            saat checkout. Setelah pesanan dibayar, kurir dipesan otomatis dan status pengiriman bisa dilacak. &quot;Ambil di toko&quot; dan kurir milik toko tetap tersedia.
          </Text>

          <View style={[styles.mode, { borderColor: b.mode === "live" ? colors.success : colors.warning }]} testID={`bs-mode-${b.mode}`}>
            <Icon name={b.mode === "live" ? "checkmark-circle" : "flask-outline"} size={20} color={b.mode === "live" ? colors.success : colors.warning} />
            <View style={{ flex: 1 }}>
              <Text style={styles.modeTitle}>{b.mode === "live" ? "Mode asli — terhubung ke Biteship" : "Mode uji — belum ada API key"}</Text>
              <Text style={adminStyles.muted}>
                {b.mode === "live" ? "Ongkir, pemesanan kurir, dan pelacakan memakai Biteship." : "Ongkir memakai tarif simulasi (jarak & berat). Pemesanan kurir & status pengiriman disimulasikan, tidak ada kurir sungguhan."}
              </Text>
            </View>
          </View>

          <Card>
            <Text style={adminStyles.section}>API key Biteship</Text>
            <Text style={b.configured ? adminStyles.muted : adminStyles.err} testID="bs-key-status">{b.configured ? `Tersimpan (${b.key_hint})` : "Belum diisi"}</Text>
            {b.key_status ? (
              <Text style={[adminStyles.muted, { color: b.key_status.state === "valid" ? colors.success : colors.error }]} testID={`bs-key-state-${b.key_status.state}`}>
                {b.key_status.message} · dicek {fmtDate(b.key_status.checked_at)}
              </Text>
            ) : null}
            {b.configured ? <PrimaryButton testID="bs-key-verify" label="Cek Kunci Sekarang" variant="outline" loading={busy === "verify"}
              onPress={() => run("verify", async () => { setB(await api.verifyBiteship()); return "Kunci sudah dicek"; })} /> : null}
            <Field testID="bs-key" label={b.configured ? "Ganti API key" : "API key"} value={key} onChangeText={setKey} secureTextEntry autoCapitalize="none" placeholder="biteship_live... atau biteship_test..." />
            <PrimaryButton testID="bs-key-save" label="Simpan API Key" loading={busy === "key"} onPress={() => (key.trim().length < 10 ? setMsg({ err: "API key terlalu pendek", ok: "" }) : saveBs(key.trim()))} />
            {b.configured ? <PrimaryButton testID="bs-key-remove" label="Hapus API Key" variant="danger" onPress={() => saveBs("")} /> : null}
            <Pressable style={{ minHeight: 44, justifyContent: "center" }} onPress={() => Linking.openURL("https://dashboard.biteship.com/integrations")}>
              <Text style={styles.link}>Dapatkan key: dashboard.biteship.com → Integrasi → API Key</Text>
            </Pressable>
          </Card>

          <Card>
            <ToggleRow testID="bs-enabled" label="Aktifkan pengiriman Biteship" value={b.enabled} onChange={(v) => setB({ ...b, enabled: v })} />
            <Text style={adminStyles.section}>Kurir yang ditawarkan</Text>
            {b.all_couriers.map((c) => (
              <ToggleRow key={c} testID={`bs-courier-${c}`} label={COURIER_LABEL[c] ?? c} value={b.couriers.includes(c)}
                onChange={(v) => setB({ ...b, couriers: v ? [...b.couriers, c] : b.couriers.filter((x) => x !== c) })} />
            ))}
            <PrimaryButton testID="bs-save" label="Simpan Pengaturan Kurir" loading={busy === "bs"} onPress={() => saveBs(null)} />
          </Card>

          <Card>
            <Text style={adminStyles.section}>Webhook status pengiriman</Text>
            <Text style={adminStyles.muted}>Tempel URL ini di dashboard Biteship → Webhook (event order.status) agar status pengiriman diperbarui otomatis.</Text>
            <Text selectable style={styles.code} testID="bs-webhook">{webhook}</Text>
          </Card>

          <Card>
            <Field testID="ship-weight" label="Berat rata-rata per barang (gram)" keyboardType="number-pad" value={weightText}
              onChangeText={(t) => { const c = t.replace(/\D/g, ""); setWeightText(c); if (c) setS({ ...s, default_weight_grams: Math.max(1, digits(c)) }); }}
              hint="Dipakai untuk produk yang belum punya data berat" />
            <PrimaryButton testID="ship-save" label="Simpan Berat" loading={busy === "w"} onPress={() => run("w", async () => { setS(await api.saveShippingSettings(s)); return "Berat disimpan"; })} />
          </Card>
          <Text style={adminStyles.muted}>Asal pengiriman = pin lokasi tiap cabang (Seller Center → Tampilan Toko). Cabang tanpa pin memakai titik tengah kotanya.</Text>
          {msg.err ? <Text style={adminStyles.err} testID="ship-error">{msg.err}</Text> : null}
          {msg.ok ? <Text style={adminStyles.ok} testID="ship-ok">{msg.ok}</Text> : null}
        </ScrollView>
      )}
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  mode: { flexDirection: "row", gap: spacing.sm, alignItems: "flex-start", borderWidth: 1, borderRadius: radius.md, padding: spacing.md, backgroundColor: colors.surface },
  modeTitle: { fontSize: fontSize.sm, fontWeight: "600", color: colors.onSurface },
  link: { color: colors.brandPrimary, fontSize: 12 },
  code: { fontSize: 12, color: colors.onSurface, backgroundColor: colors.surfaceTertiary, padding: spacing.sm, borderRadius: radius.sm },
});
