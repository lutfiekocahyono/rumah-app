"""API untuk Hermes Agent (Nous Research) dan agen AI lain: kunci akses per toko/cabang, dibuat Super Admin.

Dua cara terhubung, tool yang sama:
  • MCP (Streamable HTTP, JSON-RPC)  POST /api/agent/mcp          -> ~/.hermes/config.yaml: mcp_servers.pgs.url + headers
  • REST                             GET  /api/agent/v1/tools      -> daftar tool
                                     POST /api/agent/v1/tools/{name} body = argumen JSON
Header: Authorization: Bearer pgsa_...   (kunci hanya ditampilkan sekali; disimpan sebagai hash SHA-256)
Kunci "read" hanya membaca; kunci "write" juga boleh aksi (status pesanan, stok, harga, Accurate). Semua aksi dicatat."""
import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

import accurate
import accurate_sync
import history
import seller

WIB = timezone(timedelta(hours=7))
PAID = ["paid", "processing", "shipped", "completed"]
PROTOCOL = "2025-06-18"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(k: str) -> str:
    return hashlib.sha256(k.encode()).hexdigest()


class KeyIn(BaseModel):
    store_id: str
    name: str = Field(min_length=1, max_length=60)
    mode: str = Field(default="read", pattern="^(read|write)$")


def _s(props: dict, req: list = ()) -> dict:
    return {"type": "object", "properties": props, "required": list(req), "additionalProperties": False}


STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
TOOLS = {
    # name: (write?, description, input schema)
    "get_store": (False, "Info toko/cabang yang terhubung dengan kunci ini (nama, alamat, status Accurate).", _s({})),
    "list_products": (False, "Cari produk katalog toko ini beserta SKU (kode barang Accurate), harga & stok cabang. 20 per halaman.",
                      _s({"q": STR, "page": INT, "only_active": BOOL})),
    "get_product": (False, "Detail satu produk (harga, stok, varian, SKU).", _s({"product_id": STR}, ["product_id"])),
    "list_orders": (False, "Daftar pesanan toko ini (terbaru dulu). status: pending|paid|processing|shipped|completed|cancelled|expired. "
                           "accurate_sales_order / accurate_invoice: none|failed|sent untuk mencari pesanan yang belum/gagal dikirim ke Accurate.",
                    _s({"status": STR, "accurate_sales_order": STR, "accurate_invoice": STR, "page": INT})),
    "get_order": (False, "Detail pesanan: barang, pembeli (nama & no HP), alamat, kurir, status pengiriman, status Accurate.",
                  _s({"order_id": STR}, ["order_id"])),
    "accurate_check_order": (False, "Periksa sebelum kirim ke Accurate: nomor, pelanggan, baris barang (SKU, gudang), total, dan daftar masalah yang harus "
                                    "diperbaiki dulu. Tidak mengirim apa pun.", _s({"order_id": STR}, ["order_id"])),
    "sales_daily": (False, "Ringkasan penjualan harian (jumlah pesanan & omzet, WIB) toko ini.", _s({"days": INT})),
    "update_order_status": (True, "Ubah status pesanan: processing | shipped (wajib tracking_number kecuali ambil di toko) | completed | cancelled.",
                            _s({"order_id": STR, "status": STR, "tracking_number": STR}, ["order_id", "status"])),
    "set_stock": (True, "Ubah stok produk di toko ini (produk tanpa varian).", _s({"product_id": STR, "stock": INT}, ["product_id", "stock"])),
    "set_price": (True, "Ubah harga jual produk di toko ini (cabang resmi: harga cabang; harga Sidoarjo tidak berubah).",
                  _s({"product_id": STR, "price": INT}, ["product_id", "price"])),
    "accurate_sync_preview": (True, "Pratinjau tarik dari Accurate toko ini: harga, stok gudang toko, barang baru (dibuat nonaktif). Belum mengubah apa pun.",
                              _s({"prices": BOOL, "stocks": BOOL, "new_products": BOOL})),
    "accurate_sync_apply": (True, "Terapkan pratinjau Accurate (preview_id dari accurate_sync_preview) ke produk/harga/stok PGS. Accurate tidak diubah.",
                            _s({"preview_id": STR}, ["preview_id"])),
    "accurate_send_sales_order": (True, "Kirim pesanan dari aplikasi/web sebagai Pesanan Penjualan ke Accurate toko ini (sekali per pesanan).",
                                  _s({"order_id": STR}, ["order_id"])),
    "accurate_send_invoice": (True, "Kirim Faktur Penjualan pesanan yang sudah dibayar/selesai ke Accurate toko ini (sekali per pesanan).",
                              _s({"order_id": STR}, ["order_id"])),
}


def register(api, db, require_admin, rate_limit):

    # ---------------- keys (Super Admin) ----------------
    def key_out(k: dict, names: dict) -> dict:
        return {"key_id": k["key_id"], "store_id": k["store_id"], "store_name": names.get(k["store_id"], k["store_id"]), "name": k["name"],
                "mode": k["mode"], "hint": k["hint"], "active": k.get("active", True), "created_at": k["created_at"],
                "last_used_at": k.get("last_used_at")}

    @api.get("/admin/agent-keys")
    async def list_keys(_=Depends(require_admin)):
        names = await seller.store_names(db)
        return [key_out(k, names) for k in await db.agent_keys.find({"active": True}, {"_id": 0}).sort("created_at", -1).to_list(200)]

    @api.post("/admin/agent-keys")
    async def create_key(body: KeyIn, admin=Depends(require_admin)):
        st = await accurate.store_or_404(db, body.store_id)
        raw = f"pgsa_{secrets.token_urlsafe(32)}"
        k = {"key_id": f"ak_{uuid.uuid4().hex[:10]}", "store_id": st["store_id"], "name": body.name.strip(), "mode": body.mode,
             "hash": _hash(raw), "hint": f"pgsa_…{raw[-4:]}", "active": True, "created_at": _now(), "by": admin["user_id"]}
        await db.agent_keys.insert_one(k)
        return {**key_out(k, {st["store_id"]: st["name"]}), "api_key": raw}  # shown once

    @api.delete("/admin/agent-keys/{key_id}")
    async def revoke_key(key_id: str, _=Depends(require_admin)):
        r = await db.agent_keys.update_one({"key_id": key_id, "active": True}, {"$set": {"active": False, "revoked_at": _now()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Kunci tidak ditemukan")
        return {"ok": True}

    @api.get("/admin/agent-audit")
    async def audit(store_id: Optional[str] = None, _=Depends(require_admin)):
        q = {"store_id": store_id} if store_id else {}
        rows = await db.agent_audit.find(q, {"_id": 0}).sort("at", -1).to_list(100)
        names = {k["key_id"]: k["name"] for k in await db.agent_keys.find({"key_id": {"$in": list({r["key_id"] for r in rows})}}, {"key_id": 1, "name": 1}).to_list(200)}
        return [{**r, "key_name": names.get(r["key_id"], "")} for r in rows]

    # ---------------- auth ----------------
    async def agent(authorization: Optional[str] = Header(default=None), x_agent_key: Optional[str] = Header(default=None)) -> dict:
        raw = x_agent_key or (authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else "")
        k = await db.agent_keys.find_one({"hash": _hash(raw), "active": True}, {"_id": 0}) if raw.startswith("pgsa_") else None
        if not k:
            raise HTTPException(status_code=401, detail="Kunci agen tidak valid atau sudah dicabut")
        store = await db.stores.find_one({"store_id": k["store_id"], "status": "active"}, {"_id": 0})
        if not store:
            raise HTTPException(status_code=403, detail="Toko kunci ini tidak aktif")
        await rate_limit("agent", k["key_id"], 120, 60)
        await db.agent_keys.update_one({"key_id": k["key_id"]}, {"$set": {"last_used_at": _now()}})
        user = {"user_id": f"agent:{k['key_id']}", "name": f"Hermes · {k['name']}", "email": "", "role": "agent"}
        return {"key": k, "store": store, "user": user}

    # ---------------- tools ----------------
    def branch_of(sid: str) -> bool:
        return sid in seller.OFFICIAL_IDS and sid != seller.PGS_STORE_ID

    def catalog_of(sid: str) -> str:
        return seller.PGS_STORE_ID if sid in seller.OFFICIAL_IDS else sid

    async def product_rows(sid: str, docs: list) -> list:
        ids = [d["product_id"] for d in docs]
        stock = await seller.branch_stocks(db, sid, ids) if branch_of(sid) else {}
        price = await seller.branch_prices(db, sid, ids) if branch_of(sid) else {}
        return [{"product_id": d["product_id"], "name": d["name"], "sku": d.get("sku", ""), "status": d.get("status", "active"),
                 "price": price.get(d["product_id"], {}).get("price", d.get("price", 0)),
                 "stock": stock.get(d["product_id"], 0) if branch_of(sid) else d.get("stock", 0),
                 "variants": [{"variant_id": v.get("variant_id"), "name": v.get("name"), "sku": v.get("sku", ""), "price": v.get("price"),
                               "stock": v.get("stock")} for v in d.get("variants") or []]} for d in docs]

    async def own_product(sid: str, product_id: str) -> dict:
        p = await db.products.find_one({"product_id": product_id, "store_id": catalog_of(sid)}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Produk tidak ditemukan di katalog toko ini")
        return p

    async def own_order(sid: str, order_id: str) -> dict:
        o = await db.orders.find_one({"order_id": order_id, "store_id": sid}, {"_id": 0})
        if not o:
            raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan di toko ini")
        return o

    def order_row(o: dict) -> dict:
        sh = o.get("shipping") or {}
        return {"order_id": o["order_id"], "status": o["status"], "created_at": o["created_at"], "total": o["total"],
                "payment_method": o.get("payment_method"), "buyer": {"name": sh.get("full_name", ""), "phone": sh.get("phone", "")},
                "courier": (o.get("courier") or {}).get("name"), "tracking_number": o.get("tracking_number", ""), "items": len(o.get("items", [])),
                "accurate_sales_order": (o.get("accurate_sales_order") or {}).get("status", "none"),
                "accurate_invoice": (o.get("accurate_invoice") or {}).get("status", "none")}

    async def run_tool(ctx: dict, name: str, a: dict) -> Any:
        sid, store, user = ctx["store"]["store_id"], ctx["store"], ctx["user"]
        if name == "get_store":
            s = await accurate.load_settings(db, sid)
            return {"store_id": sid, "name": store["name"], "city": store.get("city", ""), "address": store.get("address", ""),
                    "official_branch": branch_of(sid), "key_mode": ctx["key"]["mode"],
                    "accurate": {"connected": bool(s.get("last_test_ok")), "database": s.get("database_name", ""), "warehouse": s.get("warehouse", "")}}
        if name == "list_products":
            page = max(1, int(a.get("page") or 1))
            q: dict = {"store_id": catalog_of(sid)}
            if a.get("only_active"):
                q["status"] = {"$ne": "inactive"}
            if a.get("q"):
                rx = {"$regex": re.escape(str(a["q"])[:80]), "$options": "i"}
                q["$or"] = [{"name": rx}, {"sku": rx}]
            total = await db.products.count_documents(q)
            docs = await db.products.find(q, {"_id": 0}).sort("name", 1).skip((page - 1) * 20).limit(20).to_list(20)
            return {"total": total, "page": page, "items": await product_rows(sid, docs)}
        if name == "get_product":
            return (await product_rows(sid, [await own_product(sid, a["product_id"])]))[0]
        if name == "list_orders":
            page = max(1, int(a.get("page") or 1))
            q = {"store_id": sid, **({"status": a["status"]} if a.get("status") else {})}
            for f in ("accurate_sales_order", "accurate_invoice"):
                if a.get(f) == "none":
                    q[f"{f}.status"] = {"$nin": ["sent", "sending", "failed"]}
                elif a.get(f):
                    q[f"{f}.status"] = a[f]
            docs = await db.orders.find(q, {"_id": 0}).sort("created_at", -1).skip((page - 1) * 20).limit(20).to_list(20)
            return {"total": await db.orders.count_documents(q), "page": page, "items": [order_row(o) for o in docs]}
        if name == "get_order":
            o = await own_order(sid, a["order_id"])
            sh = o.get("shipping") or {}
            return {**order_row(o), "items": [{k: i.get(k) for k in ("product_id", "name", "variant_name", "price", "quantity")} for i in o["items"]],
                    "subtotal": o.get("subtotal"), "shipping_cost": o.get("shipping_cost"), "discount": o.get("discount"),
                    "address": {"address": sh.get("address", ""), "city": sh.get("city", ""), "lat": sh.get("lat"), "lng": sh.get("lng")},
                    "status_history": o.get("status_history", []), "shipment": o.get("biteship"),
                    "accurate_sales_order": o.get("accurate_sales_order"), "accurate_invoice": o.get("accurate_invoice")}
        if name == "accurate_check_order":
            inv = await accurate_sync.HANDLERS["build_invoice"](await own_order(sid, a["order_id"]))
            return {**inv, "can_send_sales_order": not [p for p in inv["problems"] if not p.startswith("Pesanan belum dibayar")]
                    and (await own_order(sid, a["order_id"]))["status"] not in ("cancelled", "expired", "failed"),
                    "can_send_invoice": not inv["problems"]}
        if name == "sales_daily":
            days = min(90, max(1, int(a.get("days") or 7)))
            start = (datetime.now(WIB) - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
            rows = await db.orders.aggregate([
                {"$match": {"store_id": sid, "status": {"$in": PAID}, "created_at": {"$gte": start.astimezone(timezone.utc)}}},
                {"$group": {"_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$created_at", "timezone": "+07:00"}},
                            "orders": {"$sum": 1}, "revenue": {"$sum": "$total"}}}, {"$sort": {"_id": 1}}]).to_list(100)
            return {"store": store["name"], "days": [{"date": r["_id"], "orders": r["orders"], "revenue": r["revenue"]} for r in rows],
                    "total_orders": sum(r["orders"] for r in rows), "total_revenue": sum(r["revenue"] for r in rows)}
        # ---- actions ----
        if ctx["key"]["mode"] != "write":
            raise HTTPException(status_code=403, detail="Kunci ini hanya untuk membaca. Buat kunci mode 'write' untuk aksi")
        if name == "update_order_status":
            body = seller.SellerOrderStatusIn(status=a["status"], tracking_number=a.get("tracking_number") or "")
            await seller.HANDLERS["order_status"](a["order_id"], body, {"user": user, "store": store})
            return order_row(await own_order(sid, a["order_id"]))
        if name == "set_stock":
            return await seller.HANDLERS["set_stock"](a["product_id"], seller.StockIn(stock=int(a["stock"])), {"user": user, "store": store})
        if name == "set_price":
            price = int(a["price"])
            if not 1 <= price <= 1_000_000_000:
                raise HTTPException(status_code=400, detail="Harga tidak valid")
            p = await own_product(sid, a["product_id"])
            if p.get("variants"):
                raise HTTPException(status_code=400, detail="Produk bervariasi: ubah harga per variasi lewat Seller Center")
            if branch_of(sid):  # branch price row only, tier prices kept
                row = await db.store_stock.find_one({"store_id": sid, "product_id": p["product_id"]}, {"_id": 0}) or {}
                before = row["price"] if row.get("price") else p.get("price", 0)
                orig = max(price, (row.get("original_price") if row.get("price") else p.get("original_price")) or 0)
                await db.store_stock.update_one({"store_id": sid, "product_id": p["product_id"]},
                                                {"$set": {"price": price, "original_price": orig, "price_set_at": _now(), "manual_price_at": _now()},
                                                 "$setOnInsert": {"stock": 0}}, upsert=True)
            else:
                before, orig = p.get("price", 0), max(price, p.get("original_price") or 0)
                await db.products.update_one({"product_id": p["product_id"]}, {"$set": {"price": price, "original_price": orig, "updated_at": _now()}})
            await history.record(db, user, sid, p, {"price": before}, {"price": price}, "agent")
            return {"product_id": p["product_id"], "price_before": before, "price": price}
        if name == "accurate_sync_preview":
            body = accurate_sync.PreviewIn(store_id=sid, prices=a.get("prices", True), stocks=a.get("stocks", True), new_products=a.get("new_products", False))
            d = await accurate_sync.HANDLERS["preview"](body, user)
            return {k: d.get(k) for k in ("preview_id", "accurate_total", "matched", "counts")} | {
                "changes": (d.get("changes") or [])[:50], "new_items": (d.get("new_items") or [])[:50],
                "note": "Belum ada yang berubah. Panggil accurate_sync_apply dengan preview_id ini untuk menerapkan."}
        if name == "accurate_sync_apply":
            if not await db.accurate_sync.find_one({"preview_id": a["preview_id"], "store_id": sid}):
                raise HTTPException(status_code=404, detail="Pratinjau tidak ditemukan untuk toko ini")
            return await accurate_sync.HANDLERS["apply"](a["preview_id"], accurate_sync.ApplyIn(), user)
        if name in ("accurate_send_sales_order", "accurate_send_invoice"):
            await own_order(sid, a["order_id"])
            so = name == "accurate_send_sales_order"
            r = await accurate_sync.HANDLERS["send"](a["order_id"], user, "accurate_sales_order" if so else "accurate_invoice",
                                                    accurate_sync.SALES_ORDER_SAVE if so else accurate.INVOICE_SAVE, any_status=so)
            return {"order_id": a["order_id"], "number": r["number"], "result": r.get("accurate_sales_order" if so else "accurate_invoice")}
        raise HTTPException(status_code=404, detail=f"Tool tidak dikenal: {name}")

    async def call(ctx: dict, name: str, args: dict) -> Any:
        if name not in TOOLS:
            raise HTTPException(status_code=404, detail=f"Tool tidak dikenal: {name}")
        ok, err = False, "Kesalahan server"
        try:
            res = await run_tool(ctx, name, args or {})
            ok, err = True, ""
            return res
        except HTTPException as e:
            ok, err = False, str(e.detail)
            raise
        except (KeyError, ValueError, TypeError) as e:
            ok, err = False, f"Argumen tidak valid: {e}"
            raise HTTPException(status_code=400, detail=err)
        finally:
            if TOOLS[name][0] or not ok:  # actions and failures are audited
                await db.agent_audit.insert_one({"key_id": ctx["key"]["key_id"], "store_id": ctx["store"]["store_id"], "tool": name,
                                                 "args": {k: v for k, v in (args or {}).items()}, "ok": ok, "error": err, "at": _now()})

    def tool_list(mode: str) -> list:
        return [{"name": n, "description": d + ("" if not w else " (aksi; butuh kunci write)"), "inputSchema": s}
                for n, (w, d, s) in TOOLS.items() if mode == "write" or not w]

    # ---------------- REST ----------------
    @api.get("/agent/v1/tools")
    async def rest_tools(ctx=Depends(agent)):
        return {"store": ctx["store"]["name"], "mode": ctx["key"]["mode"], "tools": tool_list(ctx["key"]["mode"])}

    @api.post("/agent/v1/tools/{name}")
    async def rest_call(name: str, request: Request, ctx=Depends(agent)):
        try:
            args = await request.json()
        except Exception:
            args = {}
        return {"ok": True, "result": await call(ctx, name, args if isinstance(args, dict) else {})}

    # ---------------- MCP (Streamable HTTP, stateless JSON-RPC) ----------------
    @api.post("/agent/mcp")
    async def mcp(request: Request, ctx=Depends(agent)):
        try:
            msg = await request.json()
        except Exception:
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status_code=400)

        async def one(m: dict) -> Optional[dict]:
            mid, method, params = m.get("id"), m.get("method"), m.get("params") or {}
            if mid is None:  # notification (e.g. notifications/initialized)
                return None
            if method == "initialize":
                res = {"protocolVersion": params.get("protocolVersion") or PROTOCOL, "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": "pgs-marketplace", "version": "1.0.0"},
                       "instructions": f"Alat untuk toko {ctx['store']['name']} (Pusat Grosir Sidoarjo). Mode kunci: {ctx['key']['mode']}. "
                                       "Selalu pratinjau Accurate dulu (accurate_sync_preview) sebelum accurate_sync_apply."}
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": tool_list(ctx["key"]["mode"])}
            elif method == "tools/call":
                import json
                try:
                    out = await call(ctx, params.get("name", ""), params.get("arguments") or {})
                    res = {"content": [{"type": "text", "text": json.dumps(out, default=str, ensure_ascii=False)}], "isError": False}
                except HTTPException as e:
                    res = {"content": [{"type": "text", "text": str(e.detail)}], "isError": True}
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
            return {"jsonrpc": "2.0", "id": mid, "result": res}

        if isinstance(msg, list):
            out = [r for r in [await one(m) for m in msg] if r]
            return JSONResponse(out) if out else Response(status_code=202)
        r = await one(msg)
        return JSONResponse(r) if r else Response(status_code=202)

    @api.get("/agent/mcp")
    async def mcp_get():
        return JSONResponse({"detail": "Gunakan POST (MCP Streamable HTTP)"}, status_code=405)
