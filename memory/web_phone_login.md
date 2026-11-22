# Login dengan No HP + OTP WhatsApp — catatan untuk proyek WEBSITE

Server (sama dengan aplikasi HP) sudah menyediakan endpoint berikut. Website cukup membuat tampilannya.
Semua permintaan memakai header `X-Guest-Id: <id tamu>` (agar keranjang & wishlist tamu ikut pindah ke akun).

## 1. Minta kode
`POST /api/auth/phone-login/request`  body `{ "phone": "0812..." }`  (format bebas: 0812…, 812…, +62 812…)
- Balasan: `{ "message": "...", "phone": "62812...", "dev_code"?: "123456" }`
- `dev_code` hanya muncul di **mode uji** (token Fonnte belum diisi di Admin → Fonnte). Tampilkan di layar seperti aplikasi HP.
- Error: 400 "Nomor HP tidak valid", 429 terlalu sering (maks 5 kode/jam per nomor), 502 gagal kirim WhatsApp.

## 2. Verifikasi kode
`POST /api/auth/phone-login/verify`  body `{ "phone": "...", "code": "123456" }`
- Nomor sudah terdaftar & terverifikasi → `{ "needs_name": false, "token": "...", "user": {...} }` → simpan token, langsung masuk.
- Nomor baru → `{ "needs_name": true, "signup_ticket": "...", "phone": "62812..." }` → tampilkan isian Nama.
- Error 400 "Kode salah atau sudah kedaluwarsa" (kode berlaku 10 menit, maks 5 percobaan).

## 3. Selesaikan pendaftaran (nomor baru)
`POST /api/auth/phone-login/complete`  body `{ "signup_ticket": "...", "name": "Nama" }`
- Balasan `{ "token", "user" }` (sama seperti login email). Tiket berlaku 10 menit & sekali pakai.

## Tampilan (ikuti aplikasi HP `frontend/app/login-phone.tsx`)
- Halaman Masuk: tombol "Masuk dengan No HP (OTP WhatsApp)".
- Langkah: Nomor HP (+62) → "Kirim Kode OTP" → 6 digit kode + "Kirim ulang kode dalam 60 detik" → (bila nomor baru) Nama → "Buat Akun & Masuk".
- Akun dari nomor HP punya `user.has_email = false` (email otomatis `<user_id>@hp.pusatgrosirsidoarjo.com`, tidak pernah dikirimi email). Di halaman Akun tampilkan nomor HP, bukan email; sembunyikan kartu verifikasi email di Profil dan bagian "Email" di Pengaturan.

# Perubahan menu: "Buka Toko"
- Hapus item "Buka Toko" dari Admin Panel.
- Tambahkan "Buka Toko" (ikon add-circle) sebagai item PERTAMA di bagian "Toko" halaman Akun, hanya untuk role `admin` (Super Admin). Tautan ke halaman Buka Toko (POST /api/admin/stores, tidak berubah).

# Perubahan menu: "Daftar Toko"
- Hapus item "Daftar Toko" dari Admin Panel.
- Tambahkan "Daftar Toko" (ikon list) sebagai item KEDUA di bagian "Toko" halaman Akun, tepat setelah "Buka Toko", hanya untuk role `admin` (Super Admin). Tautan ke halaman Daftar Toko (GET /api/admin/stores, tidak berubah).
- Urutan bagian "Toko" untuk Super Admin: 1) Buka Toko, 2) Daftar Toko, 3) Toko PGS Sidoarjo, 4) Alamat & Kontak Toko.
