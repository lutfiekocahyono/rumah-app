import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, Pressable, TextInput, KeyboardAvoidingView, Platform, ScrollView, ActivityIndicator } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import { api } from "@/src/api";
import { useAuth } from "@/src/auth-context";

type Step = "phone" | "code" | "name";
const RESEND_S = 60;

/** Passwordless login: phone number -> WhatsApp OTP -> (new number) name -> signed in. */
export default function LoginPhone() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { setSession } = useAuth();
  const [step, setStep] = useState<Step>("phone");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [ticket, setTicket] = useState("");
  const [info, setInfo] = useState("");
  const [devCode, setDevCode] = useState("");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [wait, setWait] = useState(0);

  useEffect(() => {
    if (wait <= 0) return;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  const done = () => {
    if (router.canGoBack()) router.dismissAll();
    router.replace("/(tabs)/akun" as any);
  };

  const run = async (fn: () => Promise<void>) => {
    setErr("");
    setLoading(true);
    try { await fn(); } catch (e: any) { setErr(e?.message || "Terjadi kesalahan"); } finally { setLoading(false); }
  };

  const send = () => run(async () => {
    const r = await api.phoneLoginRequest(phone.trim());
    setInfo(r.message);
    setDevCode(r.dev_code ?? "");
    setCode("");
    setStep("code");
    setWait(RESEND_S);
  });

  const verify = () => run(async () => {
    if (code.length !== 6) throw new Error("Masukkan 6 digit kode");
    const r = await api.phoneLoginVerify(phone.trim(), code);
    if (r.needs_name && r.signup_ticket) {
      setTicket(r.signup_ticket);
      setStep("name");
      return;
    }
    await setSession(r.token!, r.user!);
    done();
  });

  const complete = () => run(async () => {
    if (!name.trim()) throw new Error("Nama wajib diisi");
    const r = await api.phoneLoginComplete(ticket, name.trim());
    await setSession(r.token, r.user);
    done();
  });

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={styles.root}>
      <ScrollView contentContainerStyle={{ padding: spacing.lg, paddingTop: insets.top + spacing.md }} keyboardShouldPersistTaps="handled">
        <Pressable testID="phone-login-back" hitSlop={8} style={styles.back}
          onPress={() => (step === "phone" ? router.back() : setStep("phone"))}>
          <Icon name="arrow-back" size={22} color={colors.onSurface} />
        </Pressable>

        <View style={styles.iconBox}><Icon name="logo-whatsapp" size={28} color={colors.success} /></View>
        <Text style={styles.title}>{step === "name" ? "Lengkapi akun Anda" : "Masuk dengan No HP"}</Text>
        <Text style={styles.subtitle}>
          {step === "phone" ? "Kami kirim kode OTP ke WhatsApp nomor Anda. Nomor baru otomatis dibuatkan akun."
            : step === "code" ? info : "Nomor Anda belum terdaftar. Isi nama untuk membuat akun baru."}
        </Text>

        {step === "phone" ? (
          <>
            <View style={styles.inputWrap}>
              <Text style={styles.prefix}>+62</Text>
              <TextInput testID="phone-login-input" placeholder="812 3456 7890" placeholderTextColor={colors.muted}
                keyboardType="phone-pad" autoComplete="tel" style={styles.input} value={phone} onChangeText={(t) => { setErr(""); setPhone(t); }}
                onSubmitEditing={send} maxLength={16} />
            </View>
            {err ? <Text style={styles.err} testID="phone-login-error">{err}</Text> : null}
            <Pressable testID="phone-login-send" style={styles.primaryBtn} onPress={send} disabled={loading || phone.replace(/\D/g, "").length < 8}>
              {loading ? <ActivityIndicator color={colors.onBrandPrimary} /> : <Text style={styles.primaryText}>Kirim Kode OTP</Text>}
            </Pressable>
          </>
        ) : step === "code" ? (
          <>
            {devCode ? (
              <View style={styles.dev} testID="phone-login-dev-code">
                <Text style={styles.devText}>Mode uji (WhatsApp belum aktif). Kode Anda: <Text style={{ fontWeight: "700" }}>{devCode}</Text></Text>
              </View>
            ) : null}
            <View style={styles.inputWrap}>
              <Icon name="keypad-outline" size={18} color={colors.muted} />
              <TextInput testID="phone-login-code" placeholder="6 digit kode" placeholderTextColor={colors.muted}
                keyboardType="number-pad" autoComplete="one-time-code" textContentType="oneTimeCode" maxLength={6}
                style={[styles.input, code ? styles.code : null]} value={code} onChangeText={(t) => { setErr(""); setCode(t.replace(/\D/g, "")); }} onSubmitEditing={verify} />
            </View>
            {err ? <Text style={styles.err} testID="phone-login-error">{err}</Text> : null}
            <Pressable testID="phone-login-verify" style={styles.primaryBtn} onPress={verify} disabled={loading}>
              {loading ? <ActivityIndicator color={colors.onBrandPrimary} /> : <Text style={styles.primaryText}>Verifikasi & Masuk</Text>}
            </Pressable>
            <Pressable testID="phone-login-resend" style={styles.link} onPress={send} disabled={wait > 0 || loading} hitSlop={8}>
              <Text style={[styles.linkText, wait > 0 && { color: colors.muted }]}>
                {wait > 0 ? `Kirim ulang kode dalam ${wait} detik` : "Kirim ulang kode"}
              </Text>
            </Pressable>
          </>
        ) : (
          <>
            <View style={styles.inputWrap}>
              <Icon name="person-outline" size={18} color={colors.muted} />
              <TextInput testID="phone-login-name" placeholder="Nama lengkap" placeholderTextColor={colors.muted}
                autoComplete="name" style={styles.input} value={name} onChangeText={(t) => { setErr(""); setName(t); }} maxLength={60} onSubmitEditing={complete} />
            </View>
            {err ? <Text style={styles.err} testID="phone-login-error">{err}</Text> : null}
            <Pressable testID="phone-login-complete" style={styles.primaryBtn} onPress={complete} disabled={loading}>
              {loading ? <ActivityIndicator color={colors.onBrandPrimary} /> : <Text style={styles.primaryText}>Buat Akun & Masuk</Text>}
            </Pressable>
          </>
        )}

        {step === "phone" ? (
          <Pressable testID="phone-login-to-email" onPress={() => router.back()} style={styles.link}>
            <Text style={styles.mutedText}>Punya akun email? <Text style={styles.linkText}>Masuk dengan email</Text></Text>
          </Pressable>
        ) : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.surface },
  back: { alignSelf: "flex-start", padding: spacing.sm, marginLeft: -spacing.sm, minWidth: 44, minHeight: 44, justifyContent: "center" },
  iconBox: { width: 56, height: 56, borderRadius: 16, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center", marginTop: spacing.md },
  title: { fontSize: 22, color: colors.onSurface, fontWeight: "600", marginTop: spacing.lg },
  subtitle: { fontSize: fontSize.sm, color: colors.muted, marginTop: 4, marginBottom: spacing.xl },
  inputWrap: { flexDirection: "row", alignItems: "center", gap: spacing.sm, paddingHorizontal: spacing.md, backgroundColor: colors.surfaceTertiary, borderRadius: radius.md, marginBottom: spacing.md },
  prefix: { fontSize: fontSize.base, color: colors.onSurface, fontWeight: "600" },
  input: { flex: 1, paddingVertical: 14, color: colors.onSurface, fontSize: fontSize.base },
  code: { letterSpacing: 6, fontWeight: "600" },
  err: { color: colors.error, fontSize: fontSize.sm, marginBottom: spacing.sm },
  primaryBtn: { backgroundColor: colors.brandPrimary, paddingVertical: 14, borderRadius: radius.pill, alignItems: "center", marginTop: spacing.sm, minHeight: 48, justifyContent: "center" },
  primaryText: { color: colors.onBrandPrimary, fontWeight: "600", fontSize: fontSize.base },
  dev: { backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: spacing.md, marginBottom: spacing.md },
  devText: { fontSize: fontSize.sm, color: colors.onSurface },
  link: { marginTop: spacing.lg, alignItems: "center", minHeight: 44, justifyContent: "center" },
  linkText: { color: colors.brandPrimary, fontSize: fontSize.sm, fontWeight: "600" },
  mutedText: { color: colors.muted, fontSize: fontSize.sm },
});
