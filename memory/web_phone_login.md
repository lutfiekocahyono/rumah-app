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

# Pengiriman Biteship (menggantikan RajaOngkir)
Server sudah memakai Biteship. Website hanya perlu mengikuti alur berikut (sama dengan aplikasi HP).

## Checkout
- Pencarian "kecamatan tujuan" RajaOngkir DIHAPUS (endpoint /api/shipping/destinations & /api/shipping/status sudah tidak ada).
- Ongkir dihitung dari pin cabang ke **pin alamat tersimpan** pembeli: `POST /api/shipping/rates` body `{ "store_id": "...", "address_id": "<id alamat yang punya pin>" }`.
  - Tanpa `address_id` (tamu / alamat tanpa pin) → hanya "Ambil di toko" + kurir milik toko + tarif manual. Tampilkan ajakan "Pilih alamat tersimpan yang punya pin peta untuk melihat kurir instan & reguler".
  - Balasan berisi daftar kurir: `{ code, name, cost, eta, source, company, type, instant, test }`. Kurir Biteship ber-`source: "biteship"`, `code` seperti `bs:gojek:instant`, `bs:jne:reg`.
  - Kelompokkan tampilan: (1) Ambil di toko / kurir toko, (2) "Kurir instan (hari ini)" = `instant: true` (Gojek, Grab, Lalamove), (3) "Kurir reguler" (JNE, J&T, SiCepat, AnterAja).
  - Jika ada kurir dengan `test: true` tampilkan catatan "Mode uji pengiriman: ongkir masih simulasi dan kurir tidak benar-benar dipesan."
- `POST /api/checkout`: kirim `address_id` (sama dengan yang dipakai saat minta ongkir) + `courier` (code) + `expected_shipping_cost`. `destination_id`/`destination_label` tidak dipakai lagi.

## Setelah dibayar
- Server memesan kurir otomatis saat pesanan menjadi `paid` (Midtrans/Xendit/saldo). Status pesanan → `processing`, nomor resi otomatis di `tracking_number`, data di `order.biteship`.
- Saat kurir mengambil paket, status pesanan otomatis → `shipped`.

## Lacak pengiriman (Detail Pesanan pembeli, Seller Center, Admin)
- `GET /api/orders/{order_id}/shipment` → `{ mode, status, status_label, waybill_id, driver_name, driver_phone, link, history:[{status, note, at}], error }`. Tampilkan kartu "Pengiriman <kurir>" + tombol "Perbarui status". Jika `mode: "test"` tampilkan label "Mode uji".
- Seller Center & Admin: bila pemesanan kurir gagal (`error` terisi, pesanan masih `paid`) tampilkan tombol "Pesan kurir sekarang" → `POST /api/orders/{order_id}/shipment/book`.

## Admin → Pengaturan Pengiriman (Biteship)
- `GET /api/admin/biteship` → `{ configured, key_hint, enabled, mode: "test"|"live", couriers, all_couriers, key_status, webhook_path }`.
- `PUT /api/admin/biteship` body `{ enabled, couriers: [...], api_key?: string|null }` (null = tidak diubah, "" = hapus kunci → kembali mode uji). `POST /api/admin/biteship/verify` cek kunci.
- Tampilkan URL webhook = `<alamat server><webhook_path>` untuk ditempel di dashboard Biteship (event order.status).
- Berat rata-rata per barang tetap di `GET/PUT /api/admin/shipping-settings` `{ enabled, default_weight_grams, origins }`.
- Halaman Alamat: hapus isian "Area tujuan ongkir"; cukup pin peta.
- Pembatalan: saat toko/admin membatalkan pesanan, server otomatis membatalkan kurir Biteship (status pengiriman → "Pengiriman dibatalkan"). Tidak ada perubahan yang perlu dibuat di website.
- Kartu pengiriman: tampilkan tombol "Perbarui status" juga saat kurir masih dipesan (agar tidak macet di "Kurir sedang dipesan…").

# Pin di Pesanan (detail pesanan penjual)
- `GET /api/seller/orders/{order_id}` sekarang juga mengembalikan `store_point: { lat, lng, name, exact }` (posisi cabang; `exact=false` = perkiraan tengah kota).
- Pin pembeli ada di `order.shipping.lat` / `order.shipping.lng` (hanya bila pembeli checkout dengan alamat ber-pin).
- Di kartu "Kirim ke": tampilkan peta mini (Leaflet/OSM) dengan titik Pembeli (oranye) & Toko (biru), zoom memuat keduanya, lalu tombol **"Buka rute"**:
  `https://www.google.com/maps/dir/?api=1&origin=<toko lat,lng>&destination=<pembeli lat,lng>&travelmode=driving` (buka di tab baru).
- Tanpa pin pembeli: sembunyikan peta, tampilkan "Pembeli tidak menyimpan pin peta — rute dicari dari alamat." dan tombol tetap membuka rute dengan destination = alamat teks (alamat, kota).

# Accurate per toko (setiap toko/cabang punya akun Accurate sendiri)
- `GET /api/admin/accurate/stores` → daftar toko + `state` ("connected" | "failed" | "untested" | "not_connected"), `token_hint`/`secret_hint` (4 karakter terakhir saja), `database_name`, `warehouse`, `branch`.
- Semua endpoint Accurate menerima `?store_id=<id toko>`: settings (GET/PUT/DELETE), `POST /admin/accurate/test`, `GET /admin/accurate/warehouses`, `GET /admin/accurate/items`, `PUT /admin/accurate/invoice-settings`, `GET /admin/accurate/orders`.
- Gudang per toko: `PUT /api/admin/accurate/warehouse?store_id=..` body `{ "warehouse": "NAMA GUDANG" }` (menggantikan warehouse-map).
- Tarik data: `POST /api/admin/accurate/sync/preview` body `{ store_id, prices, stocks, new_products }` (cabang resmi: tanpa barang baru; harga masuk sebagai harga cabang).
- Faktur otomatis memakai akun Accurate toko yang menjual pesanan.
- Halaman Admin → Accurate: tampilkan daftar toko (pilih satu) dengan status bertitik warna, lalu kartu Kunci API / Gudang / Pratinjau / Tarik data / Faktur untuk toko terpilih.

# Nota / Faktur Penjualan (sama dengan Faktur Penjualan Accurate)
Struktur Accurate yang dibaca (hanya baca) dari akun terhubung: nomor faktur, tanggal `dd/MM/yyyy` (tampil "28 Nov 2026"), jatuh tempo,
pelanggan (kode + nama), alamat kirim (baris alamat / kota / Indonesia), syarat bayar, cabang, status Lunas/Belum Lunas;
rincian: No, Kode Barang, Nama Barang, Kuantitas, Satuan, @Harga, Diskon %, Total Harga (+ gudang); ringkasan: Sub Total, Diskon, Biaya Lain, PPN, Total.
- `GET /api/orders/{order_id}/nota` (pembeli pemilik pesanan / toko / admin; tamu pakai X-Guest-Id) →
  `{ number, trans_date, trans_date_view, due_date, branch_name, status_name, customer:{customer_no,name,phone}, to_address, payment_term,
     description, detail_item:[{seq,item_no,detail_name,quantity,unit,unit_price,item_disc_percent,item_cash_discount,total_price,warehouse}],
     sub_total, cash_discount, total_expense, tax1_amount, total_amount, print_path }`.
- Nomor nota = nomor pesanan = nomor faktur di Accurate. Kode pelanggan, gudang & kode barang ongkir diambil dari pengaturan Accurate toko penjual.
- Ongkir: jika toko mengisi Kode Barang Ongkir → baris barang "Ongkos kirim - <kurir>"; jika belum → "Biaya Lain (Ongkir)" di ringkasan (dan belum masuk faktur Accurate).
- Cetak/Unduh: buka `<alamat server><print_path>` di tab baru (berlaku 15 menit; ambil ulang /nota untuk tautan baru). Halaman HTML siap cetak / simpan PDF.
- Tampilkan tombol "Lihat Nota / Faktur" di detail pesanan pembeli, Seller Center dan Admin; tampilan mengikuti urutan di atas, angka pakai format Rupiah "Rp 213.000".

# Koneksi Hermes Agent (server sama untuk aplikasi & website)
- Tidak perlu tampilan baru di website untuk pembeli. Bila website punya panel Super Admin, tambahkan halaman "Koneksi Hermes Agent":
  `GET /api/admin/agent-keys`, `POST /api/admin/agent-keys` body `{store_id, name, mode:"read"|"write"}` (balasan `api_key` tampil SEKALI), `DELETE /api/admin/agent-keys/{key_id}`, riwayat aksi `GET /api/admin/agent-audit?store_id=`.
- Hermes: `~/.hermes/config.yaml` → `mcp_servers: { pgs: { url: "<server>/api/agent/mcp", headers: { Authorization: "Bearer pgsa_..." } } }`.
- REST untuk agen lain: `GET /api/agent/v1/tools`, `POST /api/agent/v1/tools/<nama>` (argumen JSON), header `Authorization: Bearer pgsa_...`.
- Pesanan Penjualan Accurate dari admin: `POST /api/admin/accurate/sales-order/{order_id}` body `{confirm:true}`; status di `order.accurate_sales_order`.
