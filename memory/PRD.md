# Pusat Grosir Sidoarjo - E-commerce Mobile App (iOS, Android, Web)

## Original Problem
"Bangun aplikasi mobile: seperti ruparupa.com yang siap install di android dan ios". Store: Pusat Grosir Sidoarjo (PGS).
Iteration 2: import all data from pusatgrosirsidoarjo.com; tiered pricing (pembeli langsung / pengecer / reseller + qty) set manually in admin; Google login; Midtrans + Xendit payments; mobile-first admin panel on web/iOS/Android; WhatsApp order notification to owner (+62 813-3555-1252); "Pesan via WhatsApp"; PGS logo; orange theme; owner tests on iPhone.

## Architecture
- Expo Router SDK 58: tabs (Home, Kategori, Keranjang, Akun) + stacks: product/[id], category/[id], search, checkout, order/[id], orders, wishlist, store, login, register, admin/{index, orders, order/[id], pricing, customers, products, product/[id]}
- FastAPI + MongoDB. Modules: server.py (routes), pricing.py (tier engine), payments.py (Midtrans Snap / Xendit Invoice), notify.py (Fonnte WhatsApp), import_pgs.py (WooCommerce Store API importer, idempotent)
- Auth: JWT (email/password), Emergent Google → /api/auth/session, guest via X-Guest-Id (merged on login). Roles: admin/customer; customer_type set by admin only.
- Pricing: unit price = per-product manual tier for the customer type if set, else website price × (1 − type%) × (1 − qty tier%).

## Implemented
- 2026-06 (iter 1): MVP shop, cart, mock checkout, wishlist, search, email auth, guest
- 2026-06 (iter 2): 6,618 products + 80 categories + 3 branches/contacts imported; tiered pricing engine + UI (tier table, next-tier hint, savings); admin panel (dashboard, orders + status, pricing, customer types, per-product tiers); Google login; Midtrans/Xendit/COD checkout + order status refresh + webhooks (/api/payments/midtrans/notification, /api/payments/xendit/callback); Fonnte WhatsApp notify; Pesan via WhatsApp; PGS logo/icon/splash; stock decrement
- 2026-06 (iter 3): price range (termurah - termahal across all customer types & qty tiers) under price on product cards; full price table (rows = jumlah beli, columns = Pembeli Langsung/Pengecer/Reseller, highlights user's column & active row) on product detail. API adds price_min, price_max, price_matrix.
- 2026-06 (iter 4): reusable one-tap Google button (src/components/google-button.tsx) on Login, Register ("Daftar dengan Google") and Akun guest card; new Google users auto-registered as Pembeli Langsung.
- 2026-06 (iter 5): admin Pengaturan Harga supports % or Rupiah per pcs (toggle) for customer-type discounts and qty tiers (pricing.type_discount_modes, qty_tiers[{min_qty, mode, value}]); legacy discount_percent still read.
- 2026-06 (iter 6): product card restyled like website: bold name, "✓ N stok tersedia", one-line blue price range (theme token priceLink) or single price when no range.
- 2026-06 (iter 7): "Hemat Rp…/pcs" green label on product card image when wholesale tiers apply for the customer; product detail "Harga Grosir" table like website (QUANTITY | DISCOUNT (%) | HARGA, active row solid blue, tap row sets qty); detail price in blue.

## Pending / needs user
- Keys: MIDTRANS_SERVER_KEY, XENDIT_SECRET_KEY, XENDIT_WEBHOOK_TOKEN, FONNTE_TOKEN (payments return 503 & WhatsApp skipped until set)
- Set webhook URLs in Midtrans/Xendit dashboards to {backend}/api/payments/...

## Backlog
- P1: shipping cost by city/courier, stock sync with website, push product edits from admin
- P2: vouchers, reviews, reorder button

## Iteration 3 — Homepage promo features (DONE, tested)
- Home order: Search → Banner promosi (admin-managed, upload via Emergent Object Storage) → Kategori → Gratis Ongkir info banner → Flash Sale (countdown) → Voucher (klaim) → Produk Populer → Produk Terbaru → Rekomendasi (load more).
- Flash sale: admin picks products, flash price, end time; flash price applied in product detail + cart (min of tier price & flash price). Settings key `flash_sale`.
- Vouchers: collection `vouchers` (percent/rupiah, max_discount, min_purchase, quota, ends_at, active, show_on_home); claim (`voucher_claims`), apply at checkout, used count increments; released on cancel/expired/failed. Midtrans/Xendit get negative voucher line.
- Gratis ongkir: info only (settings key `home.free_shipping`); shipping still Rp25.000.
- Rekomendasi: `home.recommend_mode` personal (activity: viewed + purchased categories) | random.
- Admin screens: /admin/banners, /admin/flash-sale, /admin/vouchers, /admin/home-settings.
- Backlog: per-user voucher limit (not requested yet), delete confirmations in admin.

## Iteration 4 — Akun pengguna + dasar toko penjual (Phase 1 of marketplace)
- Akun: register (min 8), login/logout (confirm), Google, verifikasi email (kode 6 angka via Emergent email), OTP HP via WhatsApp Fonnte (OTP_TEST_MODE=true → kode tampil di layar), lupa password, ubah/buat password (revokes old sessions), edit profil, foto profil (object storage), multi alamat (checkout picker), wishlist, riwayat aktivitas (activity_logs + recently viewed), pengaturan notifikasi, kotak notifikasi (order/promo/security).
- Rate limits: login fail 10/15min per email, code requests/confirm limited (rate_limits TTL).
- Seller: anyone opens store → pending → admin verifies (/admin/stores). Existing 6,618 products = store "PGS Official". Seller CRUD products with photos (/seller, /seller/product/[id]); public store page /shop/[id]. Seller products have flat price (no PGS tier pricing).
- Confirm dialogs on delete banner/voucher/address/product + logout.
- Backend modules: account.py, seller.py, mailer.py (registered from server.py).
- NEXT Phase 2: multi-store transaksi (split order per toko, ekspedisi/ongkir RajaOngkir, resi, konfirmasi terima, komisi, saldo, penarikan), chat, review. Phase 3: super admin dashboard (users, komisi, refund, komplain, roles, laporan).

## Iteration 5 — 3 toko resmi + transaksi per toko (DONE)
- Official stores: PGS Sidoarjo (store_id pgs-official, renamed from PGS Official, owns shared catalog), Mitra PGS Jombang (pgs-jombang), Mitra PGS Jember (pgs-jember). Each has own store_admin account (see test_credentials).
- Shared catalog; branch stock in `store_stock` (Jombang/Jember seeded with copy of Sidoarjo stock as sample). Buyer picks store once (/pilih-toko, AsyncStorage, header X-Store-Id). Branch own products visible only in that branch.
- Cart items carry store_id; cart page groups by store; checkout per store with courier (manual tariffs per store: Ambil di toko, JNE, J&T, SiCepat; edit via /seller/couriers or admin /admin/store-couriers/[id]).
- Order: store_id/name, courier, tracking_number, status_history. Store admin: /seller/orders → process → ship (resi required unless pickup) → buyer "Pesanan Sudah Diterima" → completed. Cancel restores stock + voucher.
- No commission: revenue report /seller/report and /admin/report (per store).
- Backlog: super admin dashboard (users, refunds, complaints, roles), chat, reviews, RajaOngkir optional, admin acting as any store.

## Iteration 6 — Ongkir otomatis RajaOngkir (Komerce)
- backend/shipping.py: owner enters API key at /admin/shipping (encrypted with KEY_ENCRYPTION_SECRET, never returned), default weight per item, origin kecamatan per store. JNE/J&T/SiCepat cost via rajaongkir.komerce.id (cheapest service, 30-min cache); fallback to manual tariffs when no key/origin/destination or API error. Pickup & custom couriers stay manual.
- Checkout: buyer searches destination kecamatan when auto is on; POST /api/shipping/rates; checkout recomputes cost server-side.
- Admin panel guarded client-side (app/admin/_layout.tsx) for role admin only; store admins only see their store.

## Iteration 7 — Komplain & Refund + Saldo + Chat Pembeli–Toko (DONE, tested iteration_7)
- backend/support.py. Komplain: buyer files from order detail after shipped/completed, max 7 days, 1 per order, text only, optional refund amount. Branch store owner decides while open (refund/reject with reason/resolve); buyer may escalate a rejection once → Super Admin decides; super admin sees all at /complaint?scope=admin and can decide open ones too.
- Refund → Saldo (wallets, wallet_tx). /wallet screen. Checkout "Pakai saldo" (use_balance; full coverage = payment_method saldo, status paid). Saldo returned once on cancel/expired/failed (minus already refunded). Midtrans/Xendit get negative "Potongan Saldo" line.
- Chat: conversation per buyer+store (buyer must have ordered there); store opens from seller order detail. Polling 4s, unread counters, inbox notification on first unread. Screens /chat, /chat?side=store, /chat/[id].
- Backlog: unread badge on menu, photo evidence (user chose text only for now).
- Iteration 7b: unread chat badges (src/components/unread-badge.tsx) on Akun menu 'Chat Toko' (buyer) & 'Kelola Toko' (store), and seller dashboard Chat tile. DONE
- Iteration 7c: refund only for paid amount — COD counts as paid only when order completed; unpaid COD refundable = saldo portion only (support.paid_amount). UI hides 'Setujui refund' + shows warning. DONE
- Iteration 8 (tests): chat/badges/complaint/COD-refund + real RajaOngkir rates for 3 stores verified. Open minor items: checkout fallback silently uses manual rate if API fails, guest quota/rate-limit on search, ETA 'day'->'hari', status shows auto with invalid key, admin any-status transitions, checkout UX (courier stays pickup after destination, default Midtrans, Kota not auto-filled).
- Iteration 9: checkout auto-picks cheapest courier after destination, Kota auto-filled from destination label, COD default & first, ETA normalized to 'N hari' (shipping._eta_id), name prefill after auth load, stale rate responses ignored. Tested iteration_9.
- Iteration 10: checkout sends expected_shipping_cost; server returns 409 if fresh quote differs or courier gone; frontend shows message and reloads rates (ratesKey), keeps buyer's courier on reload.
- Iteration 11: addresses store destination_id/destination_label (area ongkir) — form search autofills city/postal; checkout uses saved area instantly; area found at checkout is saved back to the address (with city/postal). Tested iteration_11.
- Iteration 12: RajaOngkir key check — key_status {valid|invalid|limited|unknown} via POST /admin/shipping/verify-key, auto-check on save, set on live errors; buyer quotes/search/status skip invalid/limited key (manual tariff) and auto re-check every 30 min. Admin UI status card + 'Cek Kunci Sekarang'.
- Iteration 13: Midtrans keys via Admin > Pengaturan Pembayaran (/admin/payments): server key encrypted in db.settings payment_midtrans, sandbox/production mode, verify via Midtrans status API (404=valid,401=invalid), GET /api/payments/methods drives checkout (Midtrans hidden until valid key); COD default. Notification URL shown for Midtrans dashboard.
- Iteration 14 (ruparupa-style branches): backend/branches.py — POST /api/stores/suggest {area, product_ids, quantities} (distance via static East Java coords from area label/city, suggested = nearest with all stock), GET /api/products/{id}/availability?area=, POST /api/cart/move {from_store_id,to_store_id}. Stores have address & pickup_hours (seller form). UI: product page 'Ketersediaan di toko' (pd-branch-stock), pilih-toko distances + Terdekat badge, checkout BranchSwitcher (pickup box with other branches; nearest banner co-nearest-banner).
- Iteration 15: COD only for pickup (server 400 otherwise; delivery requires Midtrans/Xendit or full saldo). COD pickup orders get expires_at=+48h; background loop (5 min, server._expire_loop) auto-cancels status 'cod' past expires_at with restock/voucher/saldo return + notification. Seller: POST /seller/orders/{id}/extend {hours}, POST /seller/orders/{id}/ready (pickup+processing) sets ready_at + notifies buyer. UI: seller order extend 24/48h + 'Siap Diambil'; buyer order pickup card; checkout hides COD for delivery.
- Iteration 16: pickup_code (6 digits) on pickup orders shown to buyer (order-pickup-code) and seller (so-pickup-code); pickup orders hide resi/address; checkout hides address/city/destination for pickup (backend requires address only for courier); store phone/address/pickup_hours optional.
- Iteration 17: remind_expiring_cod() in _expire_loop notifies store owner once when COD pickup order is within 6h (COD_REMIND_HOURS) of auto-cancel; flag expiry_reminded reset on extend. Verified via API.
- Iteration 18: listings (/products without ?store, /recommendations) use ALL_BRANCHES ctx: all branches' products visible, shared catalog stock summed, store_name 'PGS · semua cabang'. Product detail & add-to-cart lookup across all branches; stock/cart still per selected store. Home label 'Produk semua cabang · toko pilihan'.

## Refactor (Iteration 18)
- backend/server.py split: marketing.py (banners, vouchers, flash sale, home settings, uploads/files) and order_tasks.py (release voucher/stock/saldo, COD 48h auto-cancel + reminder loop). Routes unchanged (138).
- frontend/app/checkout.tsx split into src/components/checkout/ (styles, fields, voucher-section, payment-section, courier-list). testIDs unchanged.
- Backlog: retire/update old test suites (iter2, iter4-14) written for previous rules.

## Iteration 19
- GET /api/products/count; home & admin search placeholder use real count.
- Free-shipping subtitle supports {kota} placeholder → city of the chosen branch (old "Area Sidoarjo" text auto-converted).
- Seller order list: COD pickup orders show auto-cancel chip; red border + red chip when ≤6h left (timezone-safe parse via parseDate).

## Iteration 20
- "Pesanan siap diambil" notification now includes pickup code and COD cash amount due.

## Iteration 20 — Produk di Beranda (per cabang)
- backend/home_feed.py: GET /api/home/sections, /api/home/sections/recommended; GET/PUT /api/seller/home-sections (official branch admins), /api/admin/home-sections/{store_id}.
- Per section: show/hide, title, limit, sort (terlaris/rating/paling dilihat/terbaru-restok/acak/+sesuai minat for rekomendasi), category filter, manual pins (ordered, merged across branches, buyer's branch first), Terbaru window N days (upload OR restock).
- products.sold += on completion (once), -= on later cancel; products.views on view; products.restocked_at when stock raised.
- Screens: /seller/home-sections (Beranda nav, official branches), /admin/home-sections (branch chips).

## Iteration 21
- POST /api/admin/home-sections/{id}/copy-pins (super admin): copies manual picks of all 3 sections to other branches (only pinned fields). UI: hs-copy button + confirm on /admin/home-sections.

## Iteration 22
- Wholesale display unchanged; pricing settings had been wiped by legacy test teardown. Tests now snapshot/restore pricing. User re-enters values in Admin → Pengaturan Harga.

## Iteration 23 — Seller Center: Tambah Produk (Tahap 1)
- backend/product_editor.py: /api/product-editor/{context,upload,drafts,drafts/{id},products/{id},publish}. Admin -> any active store; seller/branch admin -> own store.
- Product fields: brand, sku, condition, showcase, status (inactive hidden via _visible), video, min/max order, low_stock_alert, variant_options, variants[{variant_id,values,name,price,stock,sku,image,active}].
- Cart lines keyed `product_id::variant_id`; PUT/DELETE /api/cart/items/{key}; checkout enforces min/max order; variant stock adjusted via arrayFilters; variant products keep own stock (no branch store_stock).
- Frontend: /product-editor/[id] (new|product_id, ?draft=), SellerShell sidebar (≥900px fixed, else drawer), sections Informasi Dasar (rich editor), Foto & Video (multi, drag&drop web, reorder, main, replace, progress), Variasi (table), Harga & Stok, kelengkapan; Simpan Draft + Publikasikan with confirm. Product detail variant picker + RichText.
- Phase 2 pending: sections 7,8,9, other buttons (Preview, Simpan & Tambah Baru, Batalkan), 12 (autosave, duplicate, import/export, bulk edit, history).

## Iteration 24 — Tahap 2 Spesifikasi & Pengiriman
- ProductForm: specs{material,color,size,dimensions,weight,origin_country,warranty,extra}, weight_grams (required), L/W/H cm, couriers (empty=all), ship_regular, ship_cargo, preorder(+days 1-90), processing_days.
- shipping.quote(store, dest, items): billable weight = max(actual, LxWxH/6000 kg) per item; product courier limits intersect; cargo couriers (name/code cargo|kargo|trucking|jtr) only if all products allow cargo.
- /product-editor/context returns shipping{store:{origin,pickup,couriers[cargo flag]}}.
- Product page: Spesifikasi table + pre-order/processing info.

## Iteration 25 — SEO & Tombol
- ProductForm: seo_title(<=70), meta_description(<=160), keywords(<=10). SeoSection: title ideas, meta auto, keyword ideas, SERP preview, score 0-100 checklist.
- Buttons: Batalkan (confirm if unsaved), Preview Produk (modal from unsaved form), Simpan & Tambah Baru (publish then fresh form keeping category/etalase), Simpan Draft, Publikasikan.

## Iteration 27 — Tahap 3
- Daftar Produk (/product-editor/list): cari, filter, pilih banyak, Edit Massal harga/stok/status, Duplikat, Ekspor/Impor Excel (template, preview sebelum terapkan, baris belum lengkap -> draft).
- Editor: simpan otomatis draft 4 detik setelah perubahan, tombol Duplikat, banner lanjutkan draft autosave untuk produk yang diedit.
- Iter 28: impor menerima .csv/.xlsx ekspor website (WooCommerce), pencocokan kolom tampil sebelum simpan, template berisi 2 contoh produk asli + sheet Petunjuk Kolom, kolom Link Website di ekspor.
- Iter 29: Riwayat Harga & Stok (/product-editor/history), Super Admin semua toko, admin cabang hanya tokonya.
- Iter 30: Harga grosir Rupiah per tingkat per produk di Tambah/Ubah Produk; Pengaturan Harga global dihapus setelah potongan lama disalin ke semua produk.
- Iter 31: Ekspor riwayat Excel per toko & periode; menu bar bawah global (Beranda, Kategori, Scan, Keranjang, Akun) + pencarian atas di semua halaman kecuali login & checkout; Scan barcode produk & kode ambil pesanan; field Barcode di editor.
- Iter 32: Fix QR link 404; Accurate Online Tahap 1 (kunci API terenkripsi, uji koneksi, gudang, pratinjau barang baca-saja).
- Iter 34: QR kode ambil di halaman pesanan pembeli (PGSAMBIL-<kode>), dikenali Scan kasir dari mode mana pun.
- Iter 35: Panduan daftar aplikasi Accurate (salin App URL/Callback), tombol Chat di detail produk (cabang terpilih), teks COD pesanan selesai diperbaiki.
- Iter 35b: chat dari halaman produk diizinkan sebelum memesan (product_id), overflow salin callback diperbaiki.

## Iteration 36 (Jun 2026)
- Chat dari detail produk otomatis mengirim kartu produk (nama lengkap, foto, harga, SKU) sekali per produk.
- Accurate Tahap 2A: tarik harga (katalog bersama), stok per cabang (gudang terpetakan), barang baru (nonaktif) dengan pratinjau + centang per baris, konflik dilewati, tercatat di Riwayat (sumber "Sinkron Accurate"). Accurate tidak diubah.
- Accurate Tahap 2B: faktur penjualan per pesanan (lunas / COD selesai) setelah konfirmasi; nomor faktur = nomor pesanan; kode pelanggan & kode barang ongkir di pengaturan.
- Belum diuji dengan akun Accurate asli (memakai mock tests/accurate_mock.py).

## Iteration 37 (Jun 2026)
- Balasan Cepat Toko: template per cabang (5 bawaan: stok tersedia/habis, harga grosir, jam ambil, ongkir), bisa ditambah/ubah/hapus admin cabang; kata otomatis {produk} {harga} {pembeli} {toko}. Chip tampil di chat sisi toko, ketuk = isi kolom pesan.
- Pesan sukses kirim faktur Accurate kini tetap tampil sampai ditutup.

## Iteration 38 (Jun 2026)
- Notifikasi info produk ke SEMUA pembeli (lonceng + email terverifikasi): produk baru, harga, stok/tersedia lagi, keterangan/foto/info lain. Digabung jadi 1 ringkasan per pembeli maks 1x per jam (product_notify.py). Halaman /product-updates/[id]. Pembeli bisa mematikan di Akun → Pengaturan (Info produk / Email info produk). Admin: POST /api/admin/product-digest/run untuk kirim sekarang.
- Penjualan (stok berkurang karena pesanan) tidak memicu notifikasi; produk yang disembunyikan tidak diumumkan.

## Iteration 39 (Jun 2026)
- Filter pencarian: urutan (Terbaru, Terlaris, Harga termurah/termahal), rentang harga min/maks, merek (multi, cari), kategori (dengan semua sub-level; "Lainnya" untuk produk tanpa kategori), tersedia di cabang pilihan, ada harga grosir. GET /api/products/facets.
- Merek: diimpor dari atribut Brand website (import_brands.py, 4607/6618 produk). Input Merek di editor dengan saran merek yang ada; server menyamakan ejaan merek yang sudah ada.

## Iteration 40 (Jun 2026)
- Fondasi push HP (Emergent managed push / SuprSend): backend push.py (/api/push/config, /api/register-push [auth, own user only], /api/admin/push GET/PUT), default NONAKTIF; ringkasan info produk per jam ikut dikirim sebagai push bila aktif (chunk 100). Frontend: expo-notifications + expo-device, handler & channel di _layout, PushManager (tap routing, daftar token hanya jika push aktif, ajakan buka Pengaturan mingguan), halaman Admin → Notifikasi Push HP.
- Belum: google-services.json (pemilik belum punya Firebase) → android.googleServicesFile sengaja belum dipasang agar build tidak gagal. EMERGENT_PUSH_KEY=placeholder diisi otomatis saat deploy.

## Iteration 41 (Jun 2026)
- Berat produk: semua 6.618 produk impor belum punya berat. Daftar Produk menampilkan jumlah "belum ada berat" / "berat perkiraan", filter keduanya, badge per baris, Edit Massal "Isi Berat" (hanya yang kosong / timpa), Excel (kolom Berat (gram)).
- Perkiraan otomatis (weight_estimate.py): aturan nama (AC, TV per ukuran, kulkas, dispenser, speaker, kipas, lemari, dll.) lalu kategori; ×N untuk per dus/isi N; pratinjau dengan edit/buang per baris, konfirmasi, lalu disimpan dengan tanda weight_estimated sampai dikoreksi (editor/massal/Excel).
- Perubahan berat tidak memicu notifikasi pembeli; perbaikan on_info agar field default produk impor tidak dianggap berubah.

## Iteration 42 (Jun 2026)
- Halaman pencarian = "Katalog Produk": default semua produk urut Terbaru; tab bawah "Katalog" (/katalog) menggantikan Kategori; kotak cari membuka /search?focus=1. Filter kategori tetap di lembar Filter.
- Notifikasi: perubahan berat saja (editor/Excel) tidak lagi memicu "info diperbarui" (abaikan pergantian thumbnail & pemecahan kategori impor).
- Catatan: 220 produk impor berkategori "lainnya" (tidak ada di daftar kategori) — editor minta pilih kategori dulu; Excel tetap bisa.

## Iteration 43 (Jun 2026)
- Ukuran dus (P×L×T cm): Edit Massal "Ukuran Dus" (hanya yang kosong / timpa), Excel (kolom Panjang/Lebar/Tinggi), filter "Belum ada ukuran dus" / "Ukuran perkiraan", banner jumlah, perkiraan otomatis per jenis produk dengan pratinjau + konfirmasi + tanda dims_estimated. Endpoint umum /api/product-editor/{weight|dims}/summary|preview|{id}/apply.
- Perbaikan aturan perkiraan: "Isi N Pcs" tidak lagi dikali (hanya "per dus/karton/koli/lusin", maks 30 kg & 120 cm per sisi), speaker trolley, dispenser kulkas (jar), tisu. Tanda perkiraan ditentukan server saat simpan di editor.

## Iteration 44 (Jun 2026)
- Rapikan kategori "Lainnya" (220 produk impor): banner di Daftar Produk → dialog usulan kategori per produk (kata kunci + produk mirip), ganti kategori per baris, centang/buang semua, konfirmasi sebelum simpan. Tanpa notifikasi pembeli. category_suggest.py, /api/product-editor/uncategorized/summary|preview|{id}/apply.
- Lokasi pelanggan: izin diminta langsung (expo-location), posisi dikirim selama app terbuka (maks tiap 2 menit / pindah 200 m). Tanpa izin → layar kunci (Izinkan lokasi, petunjuk pengaturan, link masuk admin). Admin, admin cabang & login/daftar/lupa password tidak dikunci. customer_location.py (/api/location, /api/admin/customer-locations).
- Admin → Analisa Pelanggan (/admin/customers-map): statistik, filter waktu, tamu, peta Leaflet/OSM (WebView native, iframe web), daftar.
- Admin → WhatsApp Fonnte (/admin/fonnte): token terenkripsi, nomor pemilik, uji koneksi (/device), uji kirim OTP. Token Admin = OTP asli; tanpa token = mode uji. fonnte.py, dipakai account.py & notify.py.
- Perkiraan ukuran dus: ukuran tertulis di nama (+2 cm, kecuali barang lipat), chest freezer, sofa angin. Input P/L/T Edit Massal muat di HP.
- Kalimat privasi lokasi di Akun.
- Iter 45: Cabang terdekat otomatis dari GPS (GET /api/branches/nearest), toast "Cabang terdekat dipilih… Ganti" di atas menu bawah; pilihan manual di Pilih Toko menghentikan pergantian otomatis (pgs_store_manual), tombol "Pakai toko terdekat otomatis" untuk kembali. Tidak memilih otomatis di halaman login/daftar.
- Iter 46: Harga per cabang (store_stock.price/original_price/tier_prices; dipakai katalog, detail, keranjang & checkout cabang; tanpa = harga Sidoarjo). Admin → Salin Harga & Stok ke Cabang (/admin/branch-copy, branch_copy.py): Jombang +2.000/−3, Jember +1.000/−5 (bisa diubah), harga grosir ikut +selisih, stok min 0 (9999 juga dikurangi), menimpa data cabang, pratinjau → konfirmasi, dicatat di Riwayat (sumber "Salin dari Sidoarjo"), tanpa notifikasi pembeli. Disalin sekali (tidak ikut perubahan Sidoarjo berikutnya).
- Iter 47: Harga cabang dipakai juga untuk urutan harga (aggregate $lookup store_stock → _bp), filter rentang harga (_catalog_query), rentang harga facets; kartu beranda/katalog/kategori/rekomendasi. Layar kategori, katalog, filter & detail produk menunggu cabang tersimpan (ready) dan memuat ulang saat cabang berganti.
- Iter 49: Harga Cabang (/seller/branch-prices, branch_price.py: GET /api/branch-prices, PUT /api/branch-prices/{pid}): admin cabang Jombang/Jember ubah harga jual, harga coret & tingkat grosir tokonya sendiri; Super Admin pilih cabang; Sidoarjo & cabang lain tidak berubah; tercatat di Riwayat (sumber "Harga Cabang"). Manajemen Stok cabang menampilkan harga cabang.
- Iter 50: Salin Harga ke Cabang: mode Rupiah atau Persen (dibulatkan ke atas Rp100, juga tiap tingkat grosir), centang "Salin harga" / "Salin stok juga" (stok default tidak disalin), harga yang diubah admin cabang (store_stock.manual_price_at dari Harga Cabang) dilindungi kecuali "Timpa juga" dicentang pemilik; pratinjau menampilkan jumlah dilindungi, contoh, dan produk naik ≥50%.
- Iter 51: Edit Massal Cabang di /seller/branch-prices: Ubah massal (naik/turun % dibulatkan ke atas Rp100, atau Rp; opsi grosir; semua / hasil pencarian), Unduh Excel & Unggah Excel (kolom ID, Nama, Harga Sidoarjo info, Harga Cabang, Harga Coret, Grosir L/P/R format "6:20130; 12:19760"); pratinjau → konfirmasi → simpan, manual_price_at diset, Riwayat sumber "Edit Massal Cabang". API /api/branch-prices/bulk/preview, /export, /import, /bulk/{id}/apply. Salin ke Cabang: persen negatif (-50..100).
- Iter 52: Salin ke Cabang mode "Campuran" (threshold: harga Sidoarjo < ambang → persen, ≥ ambang → rupiah; grosir ikut aturan produknya; pratinjau by_pct/by_rp). Edit Massal Cabang Rp turun: tanpa batas -90, produk yang harga/grosirnya akan ≤0 dilewati dan dilaporkan.
- Iter 51 fixes: rentang nilai per mode (Rp tanpa batas -90), grosir tidak hilang diskonnya saat pembulatan, apply massal memakai insert_many riwayat + notifikasi pembeli di latar belakang, tombol 44px.
- Iter 53 (bug): Daftar Produk admin cabang kosong karena katalog bersama milik pgs-official. /api/product-editor/products untuk cabang Jombang/Jember kini menampilkan katalog PGS (shared=true, harga & stok cabang) + produk milik cabang; filter Stok habis memakai stok cabang. Baris katalog → Harga Cabang (auto-buka edit); baris katalog tidak bisa dipilih untuk Edit Massal, tanpa lencana berat/ukuran; Ekspor/Impor diganti tombol "Harga Cabang · Excel" untuk cabang. Menu Seller Center: Harga Cabang (cabang), Chat, Komplain, Beranda Toko.
- Belum untuk admin cabang (backlog): Voucher, Banner, Flash Sale, Pengaturan Beranda global, laporan penjualan detail per cabang, layar Pengaturan Toko, status/berat produk katalog per cabang.

## Iteration 54 — Produk khusus cabang & Flash Sale per cabang
- Admin cabang (Sidoarjo/Jombang/Jember store_admin) add products via editor, Excel import or /seller/products -> `only_branch=<store_id>`; listings/search/home/recommendations/count only show them to buyers of that branch (detail page still opens directly). Excluded from Harga Cabang, Salin ke Cabang, other branches' lists.
- Sidoarjo admin cannot delete master catalog products (only own only_branch ones). Branch admins edit only their own products.
- Flash Sale: per-branch flash price (items[].branch_prices); automatic = Sidoarjo flash + (branch price − Sidoarjo price). Flash price replaces branch price (no more min()); only grosir tiers min_qty>1 can go lower.

## Iteration 55 — Peringatan Harga Turun
- Legacy POST /seller/products & Excel import by branch admins now set only_branch (fixed).
- Branch copy preview: price_down + down_sample per branch; apply requires {confirm_down:true} when any price goes down (else 409). Rupiah field accepts negative values.
- Branch bulk edit (pct/rp/Excel): preview down + down_sample; apply requires confirm_down when down>0. UI: red warning box + "Saya mengerti" toggle before confirm.

## Iteration 56 — Jadwal Flash Sale per cabang
- settings.flash_sale.schedules[store_id] = {starts_at, ends_at}; branch without own schedule follows PGS Sidoarjo; Sidoarjo fallback = doc.ends_at. doc.active = master switch.
- promo.active_flash -> windows {branch: ends_at} of running branches; flash_for/flash_ends by buyer branch (X-Store-Id). Cart, detail, lists, /flash-sale countdown follow branch schedule.
- GET /api/flash-sale/schedules, PUT /api/flash-sale/schedules/{store_id} {follow, starts_at, ends_at}: store admin = own store only (403 otherwise), Super Admin = all.
- UI: Admin > Flash Sale "Jadwal per cabang"; Seller Center menu "Jadwal Flash Sale" (/seller/flash-schedule) for official branch admins.

## Iteration 57 — Halaman toko tiap cabang
- store_page.py: GET /api/stores/{id}/page (banner, logo, info, phone for official, featured: manual featured_ids else top sold own products in stock), GET /api/stores/{id}/own-products (branch-only products: Sidoarjo only_branch=pgs-official, others store_id; in-stock first). GET/PUT /api/store-appearance(/{id}), POST /api/store-appearance/{id}/upload — store admin own store, Super Admin all (403 otherwise).
- Frontend: /shop/[id] banner + overlapping logo, call/WhatsApp, Produk Andalan, Produk Toko + empty message. Beranda store-switch -> /pilih-toko?from=home -> after choosing, replace to /shop/{id} (back returns to Beranda). /seller/store-appearance editor (menu Tampilan Toko / Tampilan Toko Cabang for admin).
- Wishlist uses buyer branch (X-Store-Id); SellerShell shows back button on phones.
- ?branch= product search uses that branch's stock (featured picker).

## Iteration 59 — Cari dengan Foto
- image_search.py: local CLIP ViT-B/32 (fastembed ONNX, model cached /tmp/fastembed_models, no AI cost). Background loop fingerprints up to 3 photos/product (WordPress -300x300 thumbs), collection image_vectors; reruns every 5 min for new/changed photos; failed retried 3 runs.
- POST /api/products/image-search (multipart file) -> top 20 by similarity, buyer branch visibility/price/stock (X-Store-Id), in-stock first. GET /api/admin/image-index progress (admin).
- Frontend: camera icon (PhotoSearchButton) in global top bar, Beranda and Katalog search boxes -> /cari-foto (Ambil Foto / Pilih dari Galeri with crop, permission handling, "Mirip xx%" badge).

## Iteration 60 — Cari dengan Foto DIBATALKAN (owner: tidak akurat)
- Removed image_search.py, /cari-foto, PhotoSearchButton, api.imageSearch, background index loop, image_vectors collection, products.img_sig/img_tries, fastembed/onnxruntime packages. app.json permission texts restored. Do not rebuild unless owner asks.

## Iteration 61 — Saran pencarian & Cari dalam toko
- GET /api/products/suggest?q= (branch-visible products <=6 deduped, brands <=4 prefix-first, categories <=3). Frontend SearchSuggestions under search box (product -> detail, brand/category -> removable filter tag, "Cari semua").
- Store page: GET /stores/{id}/page returns categories of own products; /own-products?q=&category=. Shop page search box + category chips + no-match reset.

## Iteration 62 — Halaman toko cabang = seluruh katalog cabang
- /shop/{official} lists api.products({branch}) = shared + that branch's own products, branch price/stock, sold-out last across all pages (aggregate path in list_products when ?branch=), in_stock = stock>0. Facets accept ?branch=. product_count = whole branch catalog. /stores/{id}/own-products removed.
- Shop page: search box + Filter sheet (kategori, merek, harga, stok) + sort chips, like Katalog.

## Iteration 63 — Bagikan Halaman Toko
- /shop/[id] header share button: native Share sheet; web touch -> navigator.share; desktop -> copy link. Link /shop/{id}?toko={id} switches buyer branch on open (official stores).

## Iteration 64 — Kode QR Toko
- GET /api/stores/{id}/qr?format=png|pdf&base= (public): A4 150dpi poster (store name, city, address, logo in header + center of QR level H) via store_qr.py (qrcode + Pillow). QR -> {origin}/shop/{id}?toko={id}; origin = base only if same host as request.
- Tampilan Toko editor: 'Kode QR toko' card with Unduh PNG / Cetak PDF (admin cabang own store, Super Admin all 3).

## Iteration 63 — Halaman toko cabang = Beranda cabang
- src/components/home-feed.tsx HomeFeedSections (Kategori, Gratis Ongkir, Flash Sale, Voucher, Populer, Terbaru, Rekomendasi) shared by Beranda and /shop/[id]. Shop page (official): store banner+logo+info, featured, HomeFeedSections, then 'Semua Produk Toko' (search+filter+sort). Opening a branch shop switches buyer branch. Global search bar hidden on /shop/*.

- [Done] Halaman toko cabang: 'Rekomendasi untukmu' kini memakai susunan kartu horizontal seperti 'Produk Populer' (prop recsAsRail di HomeFeedSections; Beranda utama tetap grid). Harga/stok cabang, auto muat lebih saat geser ke ujung.

- [Done] Halaman toko cabang (Jombang/Jember) hanya menampilkan produk yang punya harga cabang (store_stock price>0, salinan massal/manual, stok 0 tampil 'Stok habis') + produk khusus cabang. Berlaku untuk semua bagian halaman toko. Header X-Shop-Page:1 dikirim per-request dari halaman toko (shop_scope.py). Rail Beranda di halaman toko memakai stok cabang sendiri. Beranda utama tidak terpengaruh.

- [Done] Ikon Kategori di halaman toko cabang (Jombang/Jember/Sidoarjo): GET /api/stores/{id}/categories, hanya kategori utama berproduk berharga cabang (stok 0 ikut), urut terbanyak; ketuk -> /category/{id}?toko={cabang} (khusus cabang). 'Lihat Semua' disembunyikan di halaman toko. Sidoarjo kini ikut aturan toko cabang (produk price>0, label & stok PGS Sidoarjo).

- [Done] Kotak 'Cari di Katalog Produk' (AppChrome) disembunyikan di /akun, /keranjang, dan /category/{id}?toko=... (ikon cari di header kategori juga disembunyikan saat dari toko cabang).

- [Done] Kotak cari kecil di halaman kategori toko cabang (/category/{id}?toko=...), testID cat-shop-search; mencari hanya produk cabang itu di kategori tsb (q + branch + X-Shop-Page).

- [Done] Pilihan sub-kategori di halaman kategori toko cabang: GET /api/stores/{id}/categories?parent=<cat> (hanya sub-kategori berproduk berharga cabang, urut terbanyak, cucu dihitung ke sub-kategori). Chip 'Semua' + sub-kategori (testID cat-sub-<id>), bisa digabung dengan cari & urutan.

- [Done] Tombol Filter (merek, rentang harga, stok cabang, grosir) di halaman kategori toko cabang; FilterSheet prop fixedCategory menyembunyikan bagian Kategori. Bug urutan spread category diperbaiki testing agent (iter 67).

- [Done] Halaman kategori dari Beranda juga punya chip sub-kategori (GET /api/categories/counts?parent=), kotak cari dalam kategori, dan tombol Filter (merek/harga/stok/grosir); harga & stok default katalog (tanpa X-Shop-Page). Iter 68 lulus.

- [Done] Kotak cari katalog global & ikon kaca pembesar disembunyikan di semua /category/* (satu kotak cari dalam halaman). Label filter stok tetap 'Tersedia di <cabang pilihan>' karena filter in_stock memang memakai stok cabang pilihan pembeli (diverifikasi: Dapur Sidoarjo 2774).

- [Done] Filter 'Ada harga grosir' = ada harga bertingkat mulai 2+ pcs (min_qty>1); cabang dengan daftar harga sendiri memakai tier_prices di store_stock cabang itu, Sidoarjo memakai tier katalog.

- [Done] Usulan kategori otomatis di editor produk: GET /api/product-editor/category-suggest?name= (kata kunci + produk mirip, indeks cache 10 menit). Kategori kosong diisi otomatis dari nama (hint pe-cat-auto) dan terus mengikuti nama sampai admin memilih manual; produk lama/draft berkategori tidak ditimpa (BasicInfo key per form).

- [Done] Menu Admin "Merek & Kategori" (/admin/catalog-master, Super Admin): CRUD merek (logo via /api/admin/upload) & kategori/sub-kategori (ikon/gambar), konfirmasi dengan jumlah produk terdampak. Hapus merek -> Tanpa merek; ganti nama merek -> produk ikut; hapus kategori -> produk tanpa kategori lain pindah ke Lainnya. Koleksi `brands` di-seed otomatis dari produk (115 merek). Editor: Merek = picker (+Tanpa merek), server tolak merek di luar daftar (422). Impor Excel: hanya Super Admin yang menambah merek baru. Logo merek di filter, kartu, detail produk (brand_logo). Iter 70-71 lulus.

- [Done] Produk Serupa di bawah halaman detail produk (rail seperti Produk Populer, testID pd-similar). GET /api/products/{id}/similar: manual (scope cabang pembeli -> toko pemilik -> 'all' Super Admin) atau otomatis (kategori/sub, merek, harga mirip; harga cabang pembeli). Atur di Ubah Produk (SimilarSection) atau /product-editor/similar?product= (admin cabang via dialog Harga Cabang 'Atur Produk Serupa'). Fix: batal ganti nama merek membuka lagi sheet dengan isian; impor Excel admin cabang dengan merek tak terdaftar disimpan sebagai Tanpa merek + catatan. Iter 72.

- [Done] Halaman Merek /brand/[name]: logo/inisial, jumlah produk, semua produk merek (harga & stok cabang pilihan via branch=storeId), cari, Filter (fixedBrand, tanpa bagian Merek), urutan Terlaris/Terbaru/Termurah/Termahal/Rating. Dibuka dari filter merek (filter-brand-page), kartu produk (card-brand-<id>, bila ada logo), detail produk (pd-brand-link). Iter 73 + perbaikan stok cabang, nama dengan %, huruf besar/kecil.

- [Done] Merek Unggulan di Beranda (featured-brands, setelah Flash Sale; tidak di halaman toko): GET /api/brands/featured (atur Super Admin, belum diatur = 10 merek produk aktif terbanyak tanpa 'No Brand'); admin tab 'Unggulan' di Merek & Kategori (GET/PUT /api/admin/featured-brands, items null = otomatis). Iter 74.

- [Done] Logo resmi dipasang: Kimplast, Advance, Apollystar (dirapikan jadi kanvas persegi 512px transparan, logo 84% lebar; diunggah lewat /api/admin/upload lalu PUT /api/admin/brands). Merek lain tetap huruf depan.

- [Done] Merek Unggulan per halaman toko cabang: GET /api/stores/{id}/featured-brands (pilihan admin cabang, belum diatur = 10 merek terbanyak di cabang; merek tanpa produk cabang disembunyikan), GET/PUT /api/store-appearance/{id}/featured-brands (admin cabang tokonya sendiri, Super Admin semua). UI: kartu di Tampilan Toko (FeaturedBrandsAdmin storeId). Beranda tetap pilihan Super Admin. Iter 75.

## Build readiness (Jun 2026)
- Android: google-services.json (Firebase project pusat-grosir-sidoarjo, package com.emergent.rumahapp.mqe765) installed at frontend/google-services.json, wired via app.json android.googleServicesFile. Push code verified against Emergent push playbook.
- iOS: postponed (no Apple Developer account yet).
- Not deployed/published (user request).

## Map pins (Jun 2026)
- OpenStreetMap/Leaflet LocationPicker (src/components/location-picker.tsx; map-frame WebView native / iframe web). Search via /api/geo/search & /api/geo/reverse (Nominatim proxy, login required, 1 req/s throttle, cache, search on submit).
- Addresses: lat/lng; pin mandatory for NEW addresses (POST 400 without); PUT without lat/lng keeps pin.
- Store appearance: branch lat/lng; shop page 'Petunjuk arah ke toko' (Apple Maps iOS, Google Maps elsewhere).
- Nearest branch (branches.point): branch pin else city coords; buyer address pin overrides area.
- Tests: backend/tests/test_iter76_map_pins.py (21 pass), iteration_76.json. NOT redeployed (owner decides).

## Admin pages: no global catalog search bar (Jun 2026)
- app-chrome.tsx ADMIN list hides TopSearch on /admin/*, /seller/*, /product-editor/*; in-page admin search boxes kept.
- UPDATE: app-chrome.tsx now uses allowlist TOP_SEARCH (only /product/*, /product-updates/*, /kategori). All 61 routes checked in preview.

## Location optional (Jun 2026, for Google Play)
- location-gate.tsx: no lock. Popup (location-popup) with Izinkan lokasi / Pilih cabang manual / Nanti saja; 'later' persisted (AsyncStorage pgs_location_later); small reminder pill (location-reminder) on /, /katalog, /keranjang reopens popup. Permission requested only on tap. Admin/store_admin/login exempt.
## Web project prompt
- /app/memory/web_project_prompt.md (for separate Full Stack web project using live API).

## Location MANDATORY again (owner decision, overrides optional)
- location-gate.tsx: lock popup (location-lock) cannot be dismissed; no Nanti saja / Pilih cabang manual; permission requested on start; admin/store_admin/login exempt. Owner aware of Google Play risk.

## Website URL for QR (Jun 2026)
- app_settings {_id:'website', url}; GET/PUT /api/admin/website-url (Super Admin, https://domain only). /api/stores/{id}/qr uses it as origin when set, else app address. UI: Tampilan Toko > Kode QR (Super Admin only, testID sa-website). Currently EMPTY.

## Chat bubbles (Jun 2026)
- app/chat/[id].tsx (shared by buyer, Seller Center, admin): mine right orange/white text; theirs left light grey (colors.border)/dark text; product card + time follow side colours; white background.

## Store opening Super Admin only (Jun 2026)
- POST /api/stores -> 403. POST /api/admin/stores (require_admin) creates store_admin user + active store. Verifikasi Toko screen + GET/PUT /admin/stores(status) removed. Akun: buyers have no store item; store_admin 'Kelola Toko'; Admin home 'Buka Toko' -> /admin/new-store. Legacy buyer-owned store acct1@pgs.id 'Toko Satu' + TEST stores remain in preview DB.

## Daftar Toko + Peta Cabang (Jun 2026)
- GET /api/admin/stores (list, owner, product_count, locked, deletable), PUT /api/admin/stores/{id}/status (active|suspended; pgs-official locked), DELETE /api/admin/stores/{id}?confirm=<name> (non-official only; deletes products, store_stock, cart items, store_admin owner; orders kept). UI app/admin/stores.tsx, Admin home 'Daftar Toko'.
- Availability rows now include lat/lng/pin_exact; BranchesMap (src/components/branches-map.tsx) on product 'Ketersediaan di toko'.
- Availability rows: 'Petunjuk arah ke toko' link per branch (pd-branch-directions-<id>) only when pin_exact; shared src/utils/directions.ts (also used by shop page).

## Cabang Resmi Baru (Jun 2026)
- Buka Toko toggle 'Jadikan cabang resmi' (branch:true) -> store_id pgs-<kota>, stores.official=True. seller.OFFICIAL/OFFICIAL_IDS extended in place by load_official(db) (startup + official_sync_loop every 60s); seller.BRANCH_IDS live view used by branch_price/marketing. SEEDED_IDS (3 originals) never deletable; later branches deletable. Frontend: src/utils/branches.ts (useOfficialBranches, isBranch) used in branch-prices, branch-copy, seller-shell, seller/index. Test branch pgs-mojokerto (ujicabang@pgs.id/Ujicabang123!) exists in preview for testing.
- Fixes after iter79: delete branch also pulls cart lines with that store_id, price_history & branch_copy docs; to_list(10)->100 for branch queries; Daftar Toko product_count for branches = store_stock priced rows; store-context falls back to pgs-official if saved branch no longer listed. Test branch pgs-mojokerto deleted.
- Known stale tests (pre-existing, not regressions): test_iter57 own-products (endpoint removed earlier), test_pgs_iter5 COD/shipping/store_name assumptions (rules changed in later iterations).
- Buka Toko form: LocationPicker (testID ns-pin); pin REQUIRED for cabang resmi (backend 400 'Pasang pin lokasi cabang di peta dulu'), optional for normal store; saved to stores.lat/lng.
- Ketersediaan di toko now matches website: highlighted 'Toko terdekat dari lokasi Anda' box (pd-branch-nearest) with address; branch map removed (branches-map.tsx deleted); useBuyerArea falls back to phone GPS when the default address has no pin.
- Tautan 'Petunjuk arah ke toko' selalu tampil di setiap cabang; cabang tanpa pin dibuka di peta berdasarkan alamat (Jun 2026)
- Login No HP + OTP WhatsApp (Fonnte; mode uji tampilkan kode): POST /api/auth/phone-login/{request,verify,complete}; nomor baru -> isi nama -> akun dibuat otomatis (email placeholder @hp.pusatgrosirsidoarjo.com, has_email=false, mailer skip). Layar app/login-phone.tsx, tombol di login.tsx. Catatan web: memory/web_phone_login.md (Jun 2026)
- Menu 'Buka Toko' dipindah dari Admin Panel ke Akun > Toko (urutan pertama, khusus Super Admin; testID menu-buka-toko). Daftar Toko tetap punya tombol '+ Buka Toko Baru'. Web: ikuti hal yang sama (Jun 2026)
- Menu 'Daftar Toko' dipindah dari Admin Panel ke Akun > Toko urutan kedua (setelah Buka Toko, khusus Super Admin; testID menu-daftar-toko) (Jun 2026)
- Biteship menggantikan RajaOngkir (Jun 2026): backend/biteship.py (rates dari pin cabang -> pin alamat, mode uji tanpa key = tarif simulasi + booking/status simulasi), shipping.py disederhanakan. Checkout kirim address_id; kurir bs:<company>:<type>. Pesan kurir otomatis saat paid (saldo/midtrans/xendit/refresh). GET /api/orders/{id}/shipment, POST .../shipment/book, webhook /api/shipping/biteship/webhook/{token}. Admin: /admin/shipping (Biteship). UI: ShipmentCard di detail pesanan pembeli/seller/admin.
- Biteship fixes: callback Midtrans/Xendit hanya ubah pesanan pending; lock booking berbasis waktu (3 menit) agar tidak dobel; batal pesanan -> batal kurir (biteship.cancel_hook dipanggil dari seller & admin).
- Retest iter81: callback/lock/cancel/kartu pengiriman OK; tes in-process tests/test_payment_callbacks_biteship.py (kunci dummy). Sisa temuan kecil di test_reports/iteration_81.json (belum dikerjakan, menunggu persetujuan).
- PGS Sidoarjo (pgs-official) pin asli: -7.3804058, 112.7165676; alamat Ritzgate Industrial Park Blok BF-1, Jl. Muncul, Bohar Timur, Gedangan, Sidoarjo 61257; postal_code 61257 (Jun 2026)
- Mitra PGS Jember (pgs-jember) pin asli: -8.165209, 113.683129; Jl. Kaca Piring No.125, Gebang Tengah, Patrang, Jember 68117 (Jun 2026)
- Pin di Pesanan (seller): GET /api/seller/orders/{id} kini berisi store_point {lat,lng,name,exact}; komponen src/components/buyer-route.tsx (peta mini pin pembeli+toko, tombol 'Buka rute' testID so-open-route -> Google/Apple Maps origin toko -> pin pembeli, fallback alamat teks) (Jun 2026)
- Fix: tombol 'Izinkan lokasi' tidak berfungsi di browser iPhone dalam WhatsApp (tanpa Permissions API, expo-location melempar error). Kini src/utils/location-permission.ts meminta lokasi langsung via navigator.geolocation; pesan gagal + langkah khusus iPhone/in-app browser (Jun 2026)
- Cek Accurate (Nov 2026): kunci tersimpan tapi token 36 karakter format UUID ditolak Accurate (401 invalid_token) -> perlu API Token baru dari Accurate (Pengaturan > API Token / Developer). Belum ada warehouse_map & shipping_item_no; customer_no=00001. Tidak ada data diubah.
- Accurate per toko (Nov 2026): settings {key:'accurate', store_id}; data lama dipindah ke pgs-official (warehouse_map -> warehouse). Semua endpoint /admin/accurate/* menerima ?store_id= (default pgs-official); GET /admin/accurate/stores (status per toko); PUT /admin/accurate/warehouse {warehouse}. Sync preview body.store_id: cabang resmi -> harga ke store_stock.price (harga cabang) & stok store_stock; toko non-resmi -> produk sendiri. Faktur memakai akun Accurate toko pesanan. UI admin/accurate.tsx: daftar toko + status, semua kartu per toko.
- Nota/Faktur Penjualan = struktur Accurate (Nov 2026): backend/nota.py build() dipakai nota pembeli, cetak HTML (GET /api/orders/{id}/nota -> print_path token 15 menit -> /nota.html) dan faktur Accurate (accurate_sync.build_invoice). Layar app/order/nota/[id].tsx, tombol NotaButton di detail pesanan pembeli/seller/admin.
- Hermes Agent API (Nov 2026): backend/agent_api.py. Kunci per toko (db.agent_keys, hash SHA-256, mode read/write) di Admin > Koneksi Hermes Agent (app/admin/agent-keys.tsx). MCP Streamable HTTP POST /api/agent/mcp + REST GET /api/agent/v1/tools, POST /api/agent/v1/tools/{name}. Tools: get_store, list_products, get_product, list_orders, get_order, sales_daily, update_order_status, set_stock, set_price, accurate_sync_preview/apply, accurate_send_sales_order (Accurate sales-order/save.do, field order.accurate_sales_order), accurate_send_invoice. Audit db.agent_audit; rate 120/menit/kunci. Admin endpoint baru POST /admin/accurate/sales-order/{id}.
- Tombol Salin Kunci & Salin Konfigurasi (expo-clipboard) di admin/agent-keys.tsx (Des 2026)
- Riwayat aksi Hermes per cabang (src/components/agent-audit.tsx) di Admin > Koneksi Hermes Agent; GET /admin/agent-audit kini menyertakan key_name (Des 2026)
- Accurate per cabang: tiap cabang wajib aplikasi Accurate sendiri (app_name, app_key terenkripsi); token/secret yang sudah dipakai cabang lain ditolak (Des 2026)
- Pengiriman ke Accurate dikerjakan Hermes Agent lewat API (bukan otomatis di aplikasi): list_orders filter accurate_sales_order/accurate_invoice (none|failed|sent), accurate_check_order (cek tanpa kirim), accurate_send_sales_order / accurate_send_invoice (Des 2026)
