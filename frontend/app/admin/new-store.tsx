import React, { useRef, useState } from "react";
import { View, Text, ScrollView, KeyboardAvoidingView, Platform } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { spacing } from "@/src/theme";
import { api } from "@/src/api";
import { useAuth } from "@/src/auth-context";
import { ScreenHeader } from "@/src/components/screen-header";
import { adminStyles, Card, Field, PrimaryButton, ToggleRow } from "@/src/components/admin-form";
import { LocationPicker } from "@/src/components/location-picker";

const EMPTY = { name: "", city: "", address: "", phone: "", pickup_hours: "", admin_name: "", admin_email: "", admin_password: "", branch: true,
  lat: null as number | null, lng: null as number | null };

/** Super Admin: buka toko baru sekaligus akun admin tokonya (toko langsung aktif). */
export default function NewStore() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user } = useAuth();
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState<{ name: string; store_id: string; email: string; official: boolean } | null>(null);
  const scroll = useRef<ScrollView>(null);
  const [pinKey, setPinKey] = useState(0);
  const set = (p: Partial<typeof EMPTY>) => { setF((x) => ({ ...x, ...p })); setErr(""); };

  const save = async () => {
    if (f.name.trim().length < 3 || f.city.trim().length < 2) return setErr("Isi nama toko (min. 3 huruf) dan kota");
    if (f.admin_name.trim().length < 2 || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.admin_email.trim())) return setErr("Isi nama dan email admin toko yang benar");
    if (f.admin_password.length < 8) return setErr("Kata sandi admin toko minimal 8 karakter");
    if (f.branch && (f.lat == null || f.lng == null)) return setErr("Pasang pin lokasi cabang di peta dulu");
    setBusy(true);
    setDone(null);
    try {
      const s = await api.adminOpenStore(f);
      setDone({ name: s.name, store_id: s.store_id, email: s.owner_email, official: !!s.official });
      setF(EMPTY);
      setPinKey((k) => k + 1); // fresh map for the next store
      scroll.current?.scrollTo({ y: 0, animated: true });
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  if (user?.role !== "admin") {
    return (
      <View style={[adminStyles.root, { paddingTop: insets.top }]}>
        <ScreenHeader title="Buka Toko" />
        <Text style={[adminStyles.muted, { padding: spacing.lg }]}>Hanya Super Admin yang bisa membuka toko baru.</Text>
      </View>
    );
  }

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={[adminStyles.root, { paddingTop: insets.top }]} testID="new-store-screen">
      <ScreenHeader title="Buka Toko" />
      <ScrollView ref={scroll} contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: insets.bottom + spacing["2xl"] }} keyboardShouldPersistTaps="handled">
        {done ? (
          <Card>
            <Text style={adminStyles.ok} testID="new-store-done">{`${done.official ? "Cabang resmi" : "Toko"} "${done.name}" sudah aktif.`}</Text>
            {done.official ? <Text style={adminStyles.muted}>Langkah berikutnya: isi harga & stok cabang lewat Salin Harga ke Cabang atau Harga Cabang. Produk baru tampil di cabang ini setelah punya harga.</Text> : null}
            <Text style={adminStyles.muted}>Admin toko masuk dengan email {done.email} dan kata sandi yang Anda buat, lalu membuka Akun &gt; Kelola Toko.</Text>
            <PrimaryButton label="Lihat Halaman Toko" variant="outline" onPress={() => router.push(`/shop/${done.store_id}` as any)} />
          </Card>
        ) : null}
        <Card>
          <ToggleRow testID="ns-branch" label="Jadikan cabang resmi PGS" value={f.branch} onChange={(v) => set({ branch: v })}
            sub={f.branch ? "Memakai katalog induk PGS Sidoarjo. Harga & stok diatur sendiri lewat Harga Cabang / Salin Harga ke Cabang. Produk tampil setelah punya harga cabang."
              : "Toko biasa dengan produknya sendiri (tidak memakai katalog induk)."} />
        </Card>
        <Card>
          <Text style={adminStyles.muted}>Toko langsung aktif. Logo dan banner diatur admin toko di Seller Center &gt; Tampilan Toko (pin juga bisa diubah di sana).</Text>
          <Field testID="ns-name" label="Nama toko" value={f.name} onChangeText={(t) => set({ name: t })} placeholder="Contoh: Mitra PGS Mojokerto" maxLength={40} />
          <Field testID="ns-city" label="Kota" value={f.city} onChangeText={(t) => set({ city: t })} maxLength={60} />
          <Field testID="ns-address" label="Alamat toko (opsional)" value={f.address} onChangeText={(t) => set({ address: t })} multiline maxLength={300} />
          <Field testID="ns-phone" label="No. HP / WhatsApp toko (opsional)" value={f.phone} onChangeText={(t) => set({ phone: t })} keyboardType="phone-pad" maxLength={20} />
          <LocationPicker key={pinKey} testID="ns-pin" label="Pin lokasi toko (untuk peta, petunjuk arah & cabang terdekat)" required={f.branch}
            value={f.lat != null && f.lng != null ? { lat: f.lat, lng: f.lng } : null} onChange={(p) => set(p)} />
          <Field testID="ns-hours" label="Jam ambil pesanan (opsional)" value={f.pickup_hours} onChangeText={(t) => set({ pickup_hours: t })} placeholder="Senin–Sabtu 08.00–16.00" maxLength={80} />
        </Card>
        <Card>
          <Text style={adminStyles.muted}>Akun admin toko (dibuat baru, khusus mengelola toko ini)</Text>
          <Field testID="ns-admin-name" label="Nama admin toko" value={f.admin_name} onChangeText={(t) => set({ admin_name: t })} maxLength={60} />
          <Field testID="ns-admin-email" label="Email admin toko" value={f.admin_email} onChangeText={(t) => set({ admin_email: t })} autoCapitalize="none" keyboardType="email-address" maxLength={120} />
          <Field testID="ns-admin-password" label="Kata sandi admin toko (min. 8 karakter)" value={f.admin_password} onChangeText={(t) => set({ admin_password: t })} secureTextEntry maxLength={100} />
        </Card>
        {err ? <Text style={adminStyles.err} testID="ns-error">{err}</Text> : null}
        <PrimaryButton testID="ns-save" label="Buka Toko" onPress={save} loading={busy} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
