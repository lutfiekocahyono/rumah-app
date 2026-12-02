"""Accurate Online Tahap 2.

A. Tarik dari Accurate -> PGS: harga jual (katalog bersama) & stok per cabang (gudang yang dipetakan), plus barang baru
   (dibuat nonaktif). Selalu lewat pratinjau; tidak ada yang tersimpan sebelum pemilik menekan Terapkan.
B. Kirim pesanan online -> Accurate sebagai faktur penjualan, satu per satu, hanya setelah pemilik konfirmasi.
   Nomor faktur = nomor pesanan PGS, jadi pesanan yang sama tidak bisa masuk dua kali."""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

import history
import nota
import seller
from accurate import INVOICE_SAVE, PGS, SALES_ORDER_SAVE, key, load_settings, make_client, store_or_404

log = logging.getLogger("accurate_sync")
HANDLERS: dict = {}  # reused by the Hermes agent API

WIB = timezone(timedelta(hours=7))
PAGE_SIZE = 100
MAX_PAGES = 150  # 15.000 barang
INVOICE_OK = ("paid", "processing", "shipped", "completed")  # COD masuk setelah selesai (uang diterima)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def change_key(c: dict) -> str:
    return f"{c['product_id']}:{c['field']}:{c.get('store_id') or ''}"


class PreviewIn(BaseModel):
    store_id: str = PGS  # each store syncs from its OWN Accurate account
    prices: bool = True
    stocks: bool = True
    new_products: bool = False


class ApplyIn(BaseModel):
    skip: List[str] = []  # change keys the owner unticked
    skip_new: List[str] = []  # Accurate item codes not to create


class InvoiceSettingsIn(BaseModel):
    customer_no: str = Field(min_length=1, max_length=60)
    shipping_item_no: str = Field(default="", max_length=60)


class AutoIn(BaseModel):
    enabled: bool


class SendIn(BaseModel):
    confirm: bool


def register(api, db, require_admin):

    async def fetch_items(c, warehouse: str = "") -> List[dict]:
        out: List[dict] = []
        for page in range(1, MAX_PAGES + 1):
            params = {"fields": "id,no,name,unitPrice,availableToSell,itemType,unit1Name", "sp.page": page, "sp.pageSize": PAGE_SIZE}
            if warehouse:
                params["warehouseName"] = warehouse
            data = await c.call("GET", "/accurate/api/item/list.do", params)
            out += [i for i in data.get("d") or [] if i.get("no")]
            if page >= int((data.get("sp") or {}).get("pageCount") or 1):
                break
        return out

    # ============================================================ A. tarik dari Accurate
    @api.post("/admin/accurate/sync/preview")
    async def sync_preview(body: PreviewIn, admin=Depends(require_admin)):
        sid = body.store_id
        st = await store_or_404(db, sid)
        s = await load_settings(db, sid)
        if not s.get("api_token"):
            raise HTTPException(status_code=400, detail=f"{st['name']} belum terhubung ke Accurate")
        if not s.get("last_test_ok"):
            raise HTTPException(status_code=400, detail="Jalankan Uji Koneksi toko ini dulu")
        wh = s.get("warehouse", "")
        if body.stocks and not wh:
            raise HTTPException(status_code=400, detail="Pilih gudang Accurate toko ini dulu untuk mengambil stok")
        branch = sid in seller.OFFICIAL_IDS and sid != PGS  # official branch: shared catalog, own price & stock rows
        if body.new_products and branch:
            raise HTTPException(status_code=400, detail="Cabang resmi memakai katalog bersama; barang baru hanya dari Accurate PGS Sidoarjo")
        catalog = PGS if sid in seller.OFFICIAL_IDS else sid
        st_name = st["name"]
        c = await make_client(db, sid)
        items = await fetch_items(c)
        by_no = {i["no"]: i for i in items}
        products = await db.products.find({"store_id": catalog, "sku": {"$in": list(by_no)}},
                                          {"_id": 0, "product_id": 1, "name": 1, "sku": 1, "price": 1, "stock": 1, "variants": 1}).to_list(len(by_no) + 10)
        matched = {p["sku"]: p for p in products}
        changes, skipped = [], []
        for p in products:
            if p.get("variants"):
                skipped.append({"sku": p["sku"], "name": p["name"], "reason": "Punya variasi, atur lewat Ubah Produk"})
        plain = [p for p in products if not p.get("variants")]
        if body.prices:
            own = {k: v["price"] for k, v in (await seller.branch_prices(db, sid, [p["product_id"] for p in plain])).items()} if branch else {}
            for p in plain:
                price = by_no[p["sku"]].get("unitPrice")
                before = own.get(p["product_id"], p.get("price", 0))
                if price is not None and int(round(price)) > 0 and int(round(price)) != before:
                    changes.append({"product_id": p["product_id"], "name": p["name"], "sku": p["sku"], "field": "price",
                                    "store_id": sid if branch else "", "before": before, "after": int(round(price))})
        if body.stocks:
            stock_of = {i["no"]: i.get("availableToSell") for i in await fetch_items(c, wh)}
            if branch:
                current = await seller.branch_stocks(db, sid, [p["product_id"] for p in plain])
            else:
                current = {p["product_id"]: p.get("stock", 0) for p in plain}
            for p in plain:
                st = stock_of.get(p["sku"])
                if st is None:
                    continue
                st, before = max(0, int(st)), current.get(p["product_id"], 0)
                if st != before:
                    changes.append({"product_id": p["product_id"], "name": p["name"], "sku": p["sku"], "field": "stock",
                                    "store_id": sid, "store_name": st_name, "warehouse": wh, "before": before, "after": st})
        new = []
        if body.new_products:
            new = [{"no": i["no"], "name": i.get("name") or i["no"], "price": int(round(i.get("unitPrice") or 0)),
                    "unit": i.get("unit1Name") or ""} for i in items
                   if i["no"] not in matched and i.get("itemType") in (None, "INVENTORY") and i.get("name")]
        for ch in changes:
            ch["key"] = change_key(ch)
        doc = {"preview_id": f"acs_{uuid.uuid4().hex[:12]}", "store_id": sid, "branch": branch, "created_at": _now(), "by": admin["user_id"], "status": "preview",
               "options": body.model_dump(), "changes": changes, "new_items": new, "skipped": skipped,
               "accurate_total": len(items), "matched": len(matched)}
        await db.accurate_sync.insert_one({**doc})
        return preview_out(doc)

    def preview_out(d: dict) -> dict:
        ch = d["changes"]
        return {k: d.get(k) for k in ("preview_id", "store_id", "created_at", "status", "options", "accurate_total", "matched", "result")} | {
            "counts": {"price": sum(c["field"] == "price" for c in ch), "stock": sum(c["field"] == "stock" for c in ch),
                       "new": len(d["new_items"]), "skipped": len(d["skipped"])},
            "changes": ch[:500], "new_items": d["new_items"][:300], "skipped": d["skipped"][:100], "truncated": len(ch) > 500 or len(d["new_items"]) > 300}

    @api.get("/admin/accurate/sync/{preview_id}")
    async def sync_get(preview_id: str, _=Depends(require_admin)):
        d = await db.accurate_sync.find_one({"preview_id": preview_id}, {"_id": 0})
        if not d:
            raise HTTPException(status_code=404, detail="Pratinjau tidak ditemukan")
        return preview_out(d)

    @api.post("/admin/accurate/sync/{preview_id}/apply")
    async def sync_apply(preview_id: str, body: ApplyIn, admin=Depends(require_admin)):
        d = await db.accurate_sync.find_one_and_update(
            {"preview_id": preview_id, "status": "preview", "created_at": {"$gte": _now() - timedelta(hours=2)}},
            {"$set": {"status": "applying"}}, projection={"_id": 0})
        if not d:
            raise HTTPException(status_code=400, detail="Pratinjau sudah dipakai atau kedaluwarsa (2 jam). Buat pratinjau baru")
        skip = set(body.skip)
        sid, branch = d.get("store_id") or PGS, d.get("branch", False)
        done = {"price": 0, "stock": 0, "new": 0, "conflict": 0}
        actor = {**admin, "name": f"{admin.get('name') or admin.get('email', '')} (Accurate)"}
        for ch in d["changes"]:
            if ch["key"] in skip:
                continue
            p = await db.products.find_one({"product_id": ch["product_id"]}, {"_id": 0})
            if not p:
                continue
            if ch["field"] == "price" and branch:  # official branch: its own price row, Sidoarjo price untouched
                q = {"store_id": sid, "product_id": p["product_id"]}
                row = await db.store_stock.find_one(q, {"_id": 0}) or {}
                cur = row["price"] if row.get("price") else p.get("price", 0)
                if cur != ch["before"]:
                    done["conflict"] += 1
                    continue
                orig = max(ch["after"], row.get("original_price") or 0) if row.get("price") else max(ch["after"], p.get("original_price") or 0)
                await db.store_stock.update_one(q, {"$set": {"price": ch["after"], "original_price": orig, "price_set_at": _now()},
                                                    "$setOnInsert": {"stock": 0}}, upsert=True)
                await history.record(db, actor, sid, p, {"price": cur}, {"price": ch["after"], "original_price": orig}, "accurate")
                done["price"] += 1
            elif ch["field"] == "price":
                if p.get("price", 0) != ch["before"]:
                    done["conflict"] += 1  # changed in PGS after the preview: leave it
                    continue
                orig = p.get("original_price") or 0
                orig = ch["after"] if orig <= ch["after"] or orig == ch["before"] else orig
                disc = round((orig - ch["after"]) * 100 / orig) if orig > ch["after"] else 0
                await db.products.update_one({"product_id": p["product_id"], "price": ch["before"]},
                                             {"$set": {"price": ch["after"], "original_price": orig, "discount": disc, "updated_at": _now()}})
                await history.record(db, actor, sid, p, history.snap(p),
                                     {"price": ch["after"], "original_price": orig}, "accurate")
                done["price"] += 1
            else:
                if not branch:
                    res = await db.products.update_one({"product_id": p["product_id"], "stock": ch["before"]},
                                                       {"$set": {"stock": ch["after"], "in_stock": ch["after"] > 0, "updated_at": _now()}})
                else:
                    q = {"store_id": sid, "product_id": p["product_id"]}
                    row = await db.store_stock.find_one(q, {"stock": 1})
                    if (row or {}).get("stock", 0) != ch["before"]:
                        done["conflict"] += 1
                        continue
                    res = await db.store_stock.update_one(q, {"$set": {"stock": ch["after"]}}, upsert=True)
                if not (res.modified_count or res.upserted_id):
                    done["conflict"] += 1
                    continue
                if ch["after"] > ch["before"]:
                    await db.products.update_one({"product_id": p["product_id"]}, {"$set": {"restocked_at": _now()}})
                await history.record(db, actor, sid, p, {"stock": ch["before"]}, {"stock": ch["after"]}, "accurate")
                done["stock"] += 1
        skip_new = set(body.skip_new)
        store = await db.stores.find_one({"store_id": sid}, {"name": 1})
        for it in d["new_items"]:
            if it["no"] in skip_new or await db.products.find_one({"sku": it["no"], "store_id": sid}, {"_id": 1}):
                continue
            await db.products.insert_one({
                "product_id": f"acc-{uuid.uuid4().hex[:10]}", "name": it["name"][:200], "sku": it["no"], "barcode": "",
                "price": it["price"], "original_price": it["price"], "discount": 0, "stock": 0, "in_stock": False,
                "status": "inactive", "category": "", "categories": [], "image": "", "images": [], "description": "",
                "store_id": sid, "store_name": (store or {}).get("name", ""), "rating": 0, "sold": 0,
                "views": 0, "source": "accurate", "created_at": _now(), "updated_at": _now()})
            done["new"] += 1
        await db.accurate_sync.update_one({"preview_id": preview_id}, {"$set": {"status": "applied", "applied_at": _now(), "result": done}})
        await db.settings.update_one(key(sid), {"$set": {"last_sync_at": _now()}})
        return {"preview_id": preview_id, "result": done}

    # ============================================================ B. faktur penjualan
    @api.put("/admin/accurate/invoice-settings")
    async def invoice_settings(body: InvoiceSettingsIn, store_id: str = PGS, _=Depends(require_admin)):
        await store_or_404(db, store_id)
        if not (await load_settings(db, store_id)).get("api_token"):
            raise HTTPException(status_code=400, detail="Toko ini belum terhubung ke Accurate")
        await db.settings.update_one(key(store_id), {"$set": {"customer_no": body.customer_no.strip(), "shipping_item_no": body.shipping_item_no.strip()}})
        s = await load_settings(db, store_id)
        return {"customer_no": s["customer_no"], "shipping_item_no": s.get("shipping_item_no", "")}

    def eligible(o: dict) -> bool:
        return o["status"] in INVOICE_OK and (o.get("payment_method") != "cod" or o["status"] == "completed")

    def inv_state(o: dict) -> dict:
        return o.get("accurate_invoice") or {"status": "none"}

    @api.get("/admin/accurate/orders")
    async def invoice_orders(sent: bool = False, page: int = 1, store_id: str = PGS, _=Depends(require_admin)):
        q: dict = {"store_id": store_id, "status": {"$in": list(INVOICE_OK)}, "$or": [{"payment_method": {"$ne": "cod"}}, {"status": "completed"}]}
        q["accurate_invoice.status"] = "sent" if sent else {"$ne": "sent"}
        total = await db.orders.count_documents(q)
        docs = await db.orders.find(q, {"_id": 0, "order_id": 1, "store_name": 1, "store_id": 1, "total": 1, "status": 1, "created_at": 1,
                                        "payment_method": 1, "shipping.full_name": 1, "accurate_invoice": 1, "items": 1}) \
            .sort("created_at", -1).skip((max(1, page) - 1) * 20).limit(20).to_list(20)
        return {"total": total, "page": max(1, page), "items": [{**{k: v for k, v in o.items() if k != "items"}, "item_count": len(o.get("items") or []),
                                                                  "buyer": (o.get("shipping") or {}).get("full_name", ""), "accurate_invoice": inv_state(o)} for o in docs]}

    async def build_invoice(o: dict) -> dict:
        s = await load_settings(db, o["store_id"])  # the invoice goes to the Accurate account of the store that sold it
        problems, lines = [], []
        if not s.get("api_token"):
            problems.append(f"{o.get('store_name', o['store_id'])} belum terhubung ke Accurate")
        elif not s.get("last_test_ok"):
            problems.append(f"Uji Koneksi Accurate {o.get('store_name', o['store_id'])} belum berhasil")
        if not s.get("customer_no"):
            problems.append("Isi Kode Pelanggan Accurate di pengaturan faktur toko ini")
        n = await nota.build(db, o)  # same structure as the buyer's nota -> identical in the app/web and in Accurate
        if not n["accurate"]["warehouse"]:
            problems.append(f"Pilih gudang Accurate untuk {o.get('store_name', o['store_id'])}")
        problems += [f"{name} belum punya SKU (kode barang Accurate)" for name in n["missing_sku"]]
        lines = [{"item_no": x["item_no"], "name": x["detail_name"], "quantity": x["quantity"], "unit": x["unit"], "unit_price": x["unit_price"],
                  "warehouse": x["warehouse"], "amount": x["total_price"]} for x in n["detail_item"]]
        notes = ["Ongkir tampil sebagai Biaya Lain di nota tetapi tidak masuk faktur Accurate (isi Kode Barang Ongkir agar identik)"] if n["total_expense"] else []
        if not eligible(o):
            problems.append("Pesanan belum dibayar / belum selesai (COD)")
        return {"order_id": o["order_id"], "store_id": o["store_id"], "number": n["number"], "customer_no": n["customer"]["customer_no"],
                "date": n["trans_date"], "store_name": n["branch_name"], "buyer": n["customer"]["name"], "lines": lines,
                "discount": n["cash_discount"], "total": n["sub_total"] - n["cash_discount"], "order_total": o["total"], "notes": notes,
                "problems": problems, "description": n["description"], "accurate_invoice": inv_state(o)}

    async def order_or_404(order_id: str) -> dict:
        o = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        if not o:
            raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
        return o

    @api.get("/admin/accurate/invoice/{order_id}")
    async def invoice_preview(order_id: str, _=Depends(require_admin)):
        return await build_invoice(await order_or_404(order_id))

    @api.post("/admin/accurate/invoice/{order_id}")
    async def invoice_send(order_id: str, body: SendIn, admin=Depends(require_admin)):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Konfirmasi dulu sebelum mengirim faktur")
        return await send(order_id, admin, "accurate_invoice", INVOICE_SAVE)

    @api.post("/admin/accurate/sales-order/{order_id}")
    async def sales_order_send(order_id: str, body: SendIn, admin=Depends(require_admin)):
        """Pesanan dari aplikasi/web -> Pesanan Penjualan (sales order) di Accurate toko itu."""
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Konfirmasi dulu sebelum mengirim pesanan penjualan")
        return await send(order_id, admin, "accurate_sales_order", SALES_ORDER_SAVE, any_status=True)

    async def send(order_id: str, admin: dict, field: str, path: str, any_status: bool = False) -> dict:
        """Write one order to Accurate once (idempotent: number = order id, lock while sending)."""
        o = await order_or_404(order_id)
        inv = await build_invoice(o)
        if any_status:  # a sales order may be made before payment, only cancelled/expired orders are refused
            inv["problems"] = [p for p in inv["problems"] if not p.startswith("Pesanan belum dibayar")]
            if o["status"] in ("cancelled", "expired", "failed"):
                inv["problems"].append("Pesanan sudah dibatalkan / kedaluwarsa")
        if inv["problems"]:
            raise HTTPException(status_code=400, detail="; ".join(inv["problems"]))
        locked = await db.orders.find_one_and_update(
            {"order_id": order_id, "$or": [{f"{field}.status": {"$nin": ["sent", "sending"]}},  # a send that died >5 min ago may retry
                                           {f"{field}.status": "sending", f"{field}.at": {"$lt": _now() - timedelta(minutes=5)}}]},
            {"$set": {field: {"status": "sending", "at": _now(), "by": admin["user_id"]}}})
        if not locked:
            raise HTTPException(status_code=409, detail="Pesanan ini sudah/ sedang dikirim ke Accurate")
        form = {"customerNo": inv["customer_no"], "transDate": inv["date"], "number": inv["number"], "description": inv["description"][:250]}
        for n, ln in enumerate(inv["lines"]):
            form |= {f"detailItem[{n}].itemNo": ln["item_no"], f"detailItem[{n}].quantity": str(ln["quantity"]),
                     f"detailItem[{n}].unitPrice": str(ln["unit_price"]), f"detailItem[{n}].detailName": ln["name"][:100]}
            if ln["warehouse"]:
                form[f"detailItem[{n}].warehouseName"] = ln["warehouse"]
        if inv["discount"]:
            form["cashDiscount"] = str(inv["discount"])
        try:
            c = await make_client(db, inv["store_id"])
            data = await c.call("POST", path, form=form)
        except HTTPException as e:
            if "sudah" in str(e.detail).lower() and ("dipakai" in str(e.detail).lower() or "digunakan" in str(e.detail).lower()):
                # number = order id already exists: an earlier attempt reached Accurate (e.g. reply timed out) -> it is there
                data = {"r": {"number": inv["number"]}}
            else:
                await db.orders.update_one({"order_id": order_id}, {"$set": {field: {"status": "failed", "error": e.detail, "at": _now(), "by": admin["user_id"]}}})
                raise
        except Exception as e:
            await db.orders.update_one({"order_id": order_id}, {"$set": {field: {"status": "failed", "error": e.__class__.__name__, "at": _now(), "by": admin["user_id"]}}})
            raise
        r = data.get("r") or {}
        state = {"status": "sent", "number": r.get("number") or inv["number"], "id": r.get("id"), "at": _now(), "by": admin["user_id"],
                 "total": inv["total"]}
        await db.orders.update_one({"order_id": order_id}, {"$set": {field: state}})
        return {**inv, field: state}

    # ============================================================ C. pesanan penjualan otomatis
    SYSTEM = {"user_id": "auto-accurate"}

    @api.put("/admin/accurate/auto-sales-order")
    async def auto_sales_order_set(body: AutoIn, store_id: str = PGS, _=Depends(require_admin)):
        await store_or_404(db, store_id)
        s = await load_settings(db, store_id)
        if body.enabled and not (s.get("api_token") and s.get("last_test_ok")):
            raise HTTPException(status_code=400, detail="Hubungkan dan uji koneksi Accurate toko ini dulu")
        await db.settings.update_one(key(store_id), {"$set": {"auto_sales_order": body.enabled}})
        return {"auto_sales_order": body.enabled}

    @api.get("/admin/accurate/sales-orders")
    async def sales_orders(store_id: str = PGS, _=Depends(require_admin)):
        """Pesanan terbaru toko ini beserta status Pesanan Penjualan di Accurate."""
        docs = await db.orders.find({"store_id": store_id}, {"_id": 0, "order_id": 1, "total": 1, "status": 1, "created_at": 1,
                                                            "shipping.full_name": 1, "accurate_sales_order": 1}).sort("created_at", -1).to_list(20)
        return {"items": [{"order_id": o["order_id"], "total": o["total"], "status": o["status"], "created_at": o["created_at"],
                           "buyer": (o.get("shipping") or {}).get("full_name", ""),
                           "accurate_sales_order": o.get("accurate_sales_order") or {"status": "none"}} for o in docs]}

    async def auto_sales_order(order_id: str) -> None:
        """Called after every new order: if the selling store switched it on, send it to its own Accurate as a sales order."""
        o = await db.orders.find_one({"order_id": order_id}, {"_id": 0, "store_id": 1})
        if not o or not (await load_settings(db, o["store_id"])).get("auto_sales_order"):
            return
        try:
            await send(order_id, SYSTEM, "accurate_sales_order", SALES_ORDER_SAVE, any_status=True)
        except HTTPException as e:  # data problems are refused before sending -> keep the reason so the admin can fix and resend
            await db.orders.update_one({"order_id": order_id, "accurate_sales_order.status": {"$nin": ["sent", "sending", "failed"]}},
                                       {"$set": {"accurate_sales_order": {"status": "failed", "error": e.detail, "at": _now(), "by": SYSTEM["user_id"]}}})
        except Exception:
            log.exception("auto sales order %s", order_id)

    HANDLERS.update({"preview": sync_preview, "apply": sync_apply, "build_invoice": build_invoice, "send": send, "auto_so": auto_sales_order})
