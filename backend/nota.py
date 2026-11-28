"""Nota / faktur penjualan pembeli dengan struktur & format yang sama dengan Faktur Penjualan Accurate Online.

Struktur Accurate (dibaca dari akun yang terhubung, hanya baca):
  Header : number · transDate (dd/MM/yyyy, tampil "28 Nov 2026") · dueDate · customer (customerNo + name) · toAddress (baris
           alamat / kota / Indonesia) · paymentTerm · branchName · status (Lunas / Belum Lunas)
  Barang : seq · kode barang (item.no) · detailName · quantity · satuan · unitPrice · itemDiscPercent · itemCashDiscount ·
           totalPrice · gudang
  Ringkas: subTotal · cashDiscount · totalExpense (biaya lain) · tax1Amount · totalAmount
Nomor nota = nomor pesanan PGS = nomor faktur yang dikirim ke Accurate, jadi nota di aplikasi/web dan di Accurate identik.
Tiap toko memakai pengaturan Accurate-nya sendiri (kode pelanggan, gudang, kode barang ongkir)."""
import html
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Header, HTTPException
from fastapi.responses import HTMLResponse

from accurate import load_settings

WIB = timezone(timedelta(hours=7))
BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
PAID = ("paid", "processing", "shipped", "completed")
TERM = {"cod": "COD (bayar di tempat)", "saldo": "Tunai (saldo PGS)", "midtrans": "Tunai (bayar online)", "xendit": "Tunai (bayar online)"}


def date_acc(d: datetime) -> str:
    return d.astimezone(WIB).strftime("%d/%m/%Y")


def date_view(d: datetime) -> str:
    w = d.astimezone(WIB)
    return f"{w.day:02d} {BULAN[w.month - 1]} {w.year}"


def rupiah(n: float) -> str:
    return "Rp " + f"{int(round(n)):,}".replace(",", ".")


async def build(db, o: dict) -> dict:
    """The one invoice structure used by the buyer's nota, the printable copy and the Accurate sales invoice."""
    s = await load_settings(db, o["store_id"])
    wh = s.get("warehouse", "")
    created = o["created_at"] if o["created_at"].tzinfo else o["created_at"].replace(tzinfo=timezone.utc)
    lines, missing_sku = [], []
    for n, i in enumerate(o["items"], 1):
        p = await db.products.find_one({"product_id": i["product_id"]}, {"sku": 1, "variants": 1}) or {}
        sku = p.get("sku", "")
        if i.get("variant_id"):
            sku = next((v.get("sku") for v in p.get("variants") or [] if v.get("variant_id") == i["variant_id"] and v.get("sku")), sku)
        if not sku:
            missing_sku.append(i["name"])
        lines.append({"seq": n, "item_no": sku, "detail_name": i["name"] + (f" ({i['variant_name']})" if i.get("variant_name") else ""),
                      "quantity": i["quantity"], "unit": "Pcs", "unit_price": i["price"], "item_disc_percent": "", "item_cash_discount": 0,
                      "total_price": i["price"] * i["quantity"], "warehouse": wh})
    ship = int(o.get("shipping_cost") or 0) if (o.get("courier") or {}).get("code") != "pickup" else 0
    expense = 0
    if ship and s.get("shipping_item_no"):  # ongkir = a line with the store's Accurate shipping item code
        lines.append({"seq": len(lines) + 1, "item_no": s["shipping_item_no"], "detail_name": f"Ongkos kirim - {(o.get('courier') or {}).get('name', '')}".strip(" -"),
                      "quantity": 1, "unit": "", "unit_price": ship, "item_disc_percent": "", "item_cash_discount": 0, "total_price": ship, "warehouse": ""})
    elif ship:
        expense = ship  # no shipping item code: shown as biaya lain (Accurate: totalExpense)
    sub = sum(x["total_price"] for x in lines)
    disc = int(o.get("discount") or 0)
    sh = o.get("shipping") or {}
    addr = "\n".join(x for x in [sh.get("address", ""), sh.get("city", ""), "Indonesia"] if x) if (o.get("courier") or {}).get("code") != "pickup" \
        else f"Ambil di toko {o.get('store_name', '')}"
    return {"number": o["order_id"], "trans_date": date_acc(created), "trans_date_view": date_view(created),
            "due_date": date_acc(created), "due_date_view": date_view(created),
            "branch_name": o.get("store_name", ""), "store_id": o["store_id"],
            "status_name": "Lunas" if o["status"] in PAID and o.get("payment_method") != "cod" or o["status"] == "completed" else "Belum Lunas",
            "customer": {"customer_no": s.get("customer_no", ""), "name": sh.get("full_name", ""), "phone": sh.get("phone", "")},
            "to_address": addr, "payment_term": TERM.get(o.get("payment_method", ""), o.get("payment_method", "")),
            "description": f"Pesanan online PGS {o['order_id']} - {sh.get('full_name', '')}".strip(" -"),
            "detail_item": lines, "sub_total": sub, "cash_discount": disc, "total_expense": expense, "tax1_amount": 0,
            "total_amount": sub - disc + expense, "currency": "IDR", "missing_sku": missing_sku,
            "accurate": {"customer_no_set": bool(s.get("customer_no")), "connected": bool(s.get("last_test_ok")), "warehouse": wh,
                         "invoice": o.get("accurate_invoice") or {"status": "none"}}}


def render_html(n: dict) -> str:
    e = html.escape
    rows = "".join(
        f"<tr><td>{x['seq']}</td><td>{e(x['item_no'])}</td><td>{e(x['detail_name'])}</td><td class=r>{x['quantity']}</td><td>{e(x['unit'])}</td>"
        f"<td class=r>{rupiah(x['unit_price'])}</td><td class=r>{e(str(x['item_disc_percent'] or '-'))}</td><td class=r>{rupiah(x['total_price'])}</td></tr>"
        for x in n["detail_item"])
    summary = [("Sub Total", n["sub_total"]), ("Diskon", -n["cash_discount"]), ("Biaya Lain (Ongkir)", n["total_expense"]), ("PPN", n["tax1_amount"])]
    summ = "".join(f"<tr><td>{k}</td><td class=r>{rupiah(v)}</td></tr>" for k, v in summary if v or k == "Sub Total")
    return f"""<!DOCTYPE html><html lang=id><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Faktur {e(n['number'])}</title><style>
body{{font-family:Arial,sans-serif;color:#111;margin:24px;font-size:13px}} h1{{font-size:20px;margin:0}} .muted{{color:#555}}
table{{width:100%;border-collapse:collapse;margin-top:12px}} th,td{{border:1px solid #ccc;padding:6px;text-align:left;vertical-align:top}}
th{{background:#f3f3f3}} .r{{text-align:right}} .head td{{border:none;padding:2px 6px}} .sum{{width:320px;margin-left:auto}}
.tot td{{font-weight:bold;font-size:15px}} .btn{{margin-top:16px;padding:10px 18px;background:#F97316;color:#fff;border:0;border-radius:20px;font-size:14px}}
@media print{{.btn{{display:none}} body{{margin:8mm}}}}</style></head><body>
<h1>Faktur Penjualan</h1><div class=muted>Pusat Grosir Sidoarjo · {e(n['branch_name'])}</div>
<table class=head><tr><td><b>No. Faktur</b></td><td>{e(n['number'])}</td><td><b>Tanggal</b></td><td>{e(n['trans_date'])}</td></tr>
<tr><td><b>Pelanggan</b></td><td>{e(n['customer']['customer_no'])} · {e(n['customer']['name'])}</td><td><b>Jatuh Tempo</b></td><td>{e(n['due_date'])}</td></tr>
<tr><td><b>Kirim ke</b></td><td>{e(n['to_address']).replace(chr(10), '<br>')}</td><td><b>Syarat Bayar</b></td><td>{e(n['payment_term'])}</td></tr>
<tr><td><b>Cabang</b></td><td>{e(n['branch_name'])}</td><td><b>Status</b></td><td>{e(n['status_name'])}</td></tr></table>
<table><tr><th>No</th><th>Kode Barang</th><th>Nama Barang</th><th class=r>Kuantitas</th><th>Satuan</th><th class=r>@Harga</th><th class=r>Diskon %</th><th class=r>Total Harga</th></tr>{rows}</table>
<table class=sum>{summ}<tr class=tot><td>Total</td><td class=r>{rupiah(n['total_amount'])}</td></tr></table>
<p class=muted>{e(n['description'])}</p><button class=btn onclick="window.print()">Cetak / Simpan PDF</button></body></html>"""


def register(api, db, get_optional_user, secret: str, alg: str):

    async def allowed(o: dict, authorization: Optional[str], x_guest_id: Optional[str]) -> bool:
        user = await get_optional_user(authorization)
        if user and (user.get("role") == "admin" or o.get("user_id") == user["user_id"]):
            return True
        if user and await db.stores.find_one({"owner_id": user["user_id"], "store_id": o["store_id"]}):
            return True
        return bool(x_guest_id) and o.get("owner") == f"guest:{x_guest_id}"

    @api.get("/orders/{order_id}/nota")
    async def order_nota(order_id: str, authorization: Optional[str] = Header(default=None), x_guest_id: Optional[str] = Header(default=None)):
        o = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        if not o or not await allowed(o, authorization, x_guest_id):
            raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
        n = await build(db, o)
        t = jwt.encode({"purpose": "nota", "order_id": order_id, "exp": datetime.now(timezone.utc) + timedelta(minutes=15)}, secret, algorithm=alg)
        n["print_path"] = f"/api/orders/{order_id}/nota.html?t={t}"  # short-lived link for print / save as PDF
        if (await get_optional_user(authorization) or {}).get("role") != "admin":
            n.pop("accurate")  # buyers don't need the Accurate link status
        return n

    @api.get("/orders/{order_id}/nota.html")
    async def order_nota_html(order_id: str, t: str):
        try:
            c = jwt.decode(t, secret, algorithms=[alg])
        except jwt.PyJWTError:
            c = {}
        if c.get("purpose") != "nota" or c.get("order_id") != order_id:
            raise HTTPException(status_code=403, detail="Tautan nota kedaluwarsa, buka lagi dari detail pesanan")
        o = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        if not o:
            raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
        return HTMLResponse(render_html(await build(db, o)))
