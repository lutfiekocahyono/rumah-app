"""Accurate Online integration — Tahap 1: pengaturan kunci API, uji koneksi, pratinjau baca-saja.
Tahap 2 (accurate_sync.py): tarik produk/harga/stok dengan pratinjau, dan faktur penjualan per pesanan setelah konfirmasi.

Kunci API diisi pemilik di halaman Admin (bukan lewat chat) dan disimpan terenkripsi.
Tahap ini TIDAK PERNAH menulis ke Accurate: setiap endpoint save/delete ditolak oleh klien.
Arah sinkron yang direncanakan: Accurate -> PGS (produk, harga, stok per cabang/gudang),
PGS -> Accurate (pesanan online jadi faktur penjualan) — tahap berikutnya, dengan konfirmasi."""
import asyncio
import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

ACCOUNT_HOST = "https://account.accurate.id"
WIB = timezone(timedelta(hours=7))
PGS = "pgs-official"


def key(store_id: str) -> dict:
    """Each store/branch connects its OWN Accurate account: one settings document per store."""
    return {"key": "accurate", "store_id": store_id}
INVOICE_SAVE = "/accurate/api/sales-invoice/save.do"
SALES_ORDER_SAVE = "/accurate/api/sales-order/save.do"
WRITES_ALLOWED = (INVOICE_SAVE, SALES_ORDER_SAVE)  # the only writes: a new invoice / sales order for one confirmed order


def _fernet() -> Fernet:
    return Fernet(os.environ["KEY_ENCRYPTION_SECRET"].encode())


def _hint(v: str) -> str:
    return f"••••{v[-4:]}" if v else ""


class AccurateClient:
    """Signed requests (Bearer API token + X-Api-Timestamp + HMAC-SHA256 signature). Read-only in phase 1."""

    def __init__(self, token: str, secret: str, host: Optional[str] = None, session: Optional[str] = None):
        self.token, self.secret, self.host, self.session = token, secret, host, session

    def headers(self) -> Dict[str, str]:
        ts = datetime.now(WIB).strftime("%d/%m/%Y %H:%M:%S")
        sig = base64.b64encode(hmac.new(self.secret.encode(), ts.encode(), hashlib.sha256).digest()).decode()
        h = {"Authorization": f"Bearer {self.token}", "X-Api-Timestamp": ts, "X-Api-Signature": sig}
        if self.session:
            h["X-Session-ID"] = self.session
        return h

    async def call(self, method: str, path: str, params: Optional[dict] = None, form: Optional[dict] = None) -> dict:
        """Read-only, except creating a sales invoice / sales order for one order the owner (or agent with a write key) sends."""
        if any(w in path for w in ("save.do", "delete.do", "bulk-save", "transfer")) and not (form is not None and path in WRITES_ALLOWED):
            raise HTTPException(status_code=403, detail="Aplikasi hanya membaca data Accurate, kecuali faktur / pesanan penjualan yang Anda kirim")
        base = ACCOUNT_HOST if path.startswith("/api/") else self.host
        if not base:
            raise HTTPException(status_code=400, detail="Jalankan Uji Koneksi dulu")
        async with httpx.AsyncClient(timeout=25, follow_redirects=False) as x:
            try:
                r = await x.request(method, base + path, headers=self.headers(), params=params, data=form)
                if r.status_code == 308 and method == "GET" and r.headers.get("location"):  # database moved host
                    self.host = r.headers["location"].split("/accurate")[0]
                    r = await x.request(method, self.host + path, headers=self.headers(), params=params)
            except httpx.HTTPError as e:
                raise HTTPException(status_code=502, detail=f"Tidak bisa menghubungi Accurate: {e.__class__.__name__}")
        if r.status_code in (401, 403):
            raise HTTPException(status_code=400, detail="Kunci API ditolak Accurate. Periksa API Token & Signature Secret, dan izin (scope) aplikasinya")
        try:
            data = r.json()
        except ValueError:
            raise HTTPException(status_code=502, detail=f"Respon Accurate tidak valid (HTTP {r.status_code})")
        if r.status_code >= 400 or data.get("s") is False:
            d = data.get("d")
            msg = "; ".join(d) if isinstance(d, list) else (d if isinstance(d, str) else data.get("error_description") or f"HTTP {r.status_code}")
            raise HTTPException(status_code=502, detail=f"Accurate: {msg}")
        return data


class SettingsIn(BaseModel):
    api_token: str = Field(default="", max_length=500)  # blank = keep the saved one
    signature_secret: str = Field(default="", max_length=500)
    database_id: str = Field(default="", max_length=40)
    app_name: str = Field(default="", max_length=100)  # nama aplikasi Accurate milik cabang ini
    app_key: str = Field(default="", max_length=200)  # App Key / Client ID aplikasi cabang (blank = keep)


class WarehouseIn(BaseModel):
    warehouse: str = Field(default="", max_length=100)  # gudang di akun Accurate toko ini


async def load_settings(db, store_id: str) -> dict:
    return await db.settings.find_one(key(store_id), {"_id": 0}) or {}


async def make_client(db, store_id: str) -> AccurateClient:
    s = await load_settings(db, store_id)
    if not s.get("api_token"):
        raise HTTPException(status_code=400, detail="Toko ini belum terhubung ke Accurate. Isi API Token & Signature Secret toko ini dulu")
    try:
        f = _fernet()
        return AccurateClient(f.decrypt(s["api_token"].encode()).decode(), f.decrypt(s["signature_secret"].encode()).decode(),
                              s.get("host"), s.get("session"))
    except InvalidToken:
        raise HTTPException(status_code=400, detail="Kunci tersimpan tidak bisa dibaca, simpan ulang kuncinya")


async def store_or_404(db, store_id: str) -> dict:
    st = await db.stores.find_one({"store_id": store_id}, {"_id": 0, "store_id": 1, "name": 1, "status": 1})
    if not st:
        raise HTTPException(status_code=404, detail="Toko tidak ditemukan")
    return st


def register(api, db, require_admin):

    def seller_official() -> list:
        import seller  # late import: seller extends its official list at runtime
        return seller.OFFICIAL_IDS

    async def migrate() -> None:
        """Old single shared account -> belongs to PGS Sidoarjo; its gudang map becomes PGS Sidoarjo's own gudang."""
        old = await db.settings.find_one({"key": "accurate", "store_id": {"$exists": False}})
        if old and not await db.settings.find_one(key(PGS)):
            await db.settings.update_one({"_id": old["_id"]}, {"$set": {"store_id": PGS, "warehouse": (old.get("warehouse_map") or {}).get(PGS, "")},
                                                           "$unset": {"warehouse_map": ""}})
    asyncio.get_event_loop().create_task(migrate())

    async def load(sid: str) -> dict:
        return await load_settings(db, sid)

    async def client(sid: str) -> AccurateClient:
        return await make_client(db, sid)

    def public(s: dict, sid: str = "") -> dict:
        return {"store_id": s.get("store_id") or sid, "configured": bool(s.get("api_token")), "token_hint": s.get("token_hint", ""), "secret_hint": s.get("secret_hint", ""),
                "database_id": s.get("database_id", ""), "database_name": s.get("database_name", ""), "host": s.get("host", ""),
                "last_test_at": s.get("last_test_at"), "last_test_ok": s.get("last_test_ok"), "last_test_message": s.get("last_test_message", ""),
                "warehouse": s.get("warehouse", ""), "updated_at": s.get("updated_at"),
                "customer_no": s.get("customer_no", ""), "shipping_item_no": s.get("shipping_item_no", ""),
                "auto_sales_order": bool(s.get("auto_sales_order")), "app_name": s.get("app_name", ""), "app_key_hint": s.get("app_key_hint", ""),
                "last_sync_at": s.get("last_sync_at"), "phase": 2, "write_enabled": True}

    @api.get("/admin/accurate/stores")
    async def accurate_stores(_=Depends(require_admin)):
        """Every store with its own Accurate connection status (keys never returned, only the last 4 characters)."""
        stores = await db.stores.find({"status": "active"}, {"_id": 0, "store_id": 1, "name": 1, "status": 1, "official": 1}).to_list(500)
        sets = {d["store_id"]: d for d in await db.settings.find({"key": "accurate", "store_id": {"$exists": True}}, {"_id": 0}).to_list(500)}
        out = []
        for st in stores:
            pub = public(sets.get(st["store_id"], {}), st["store_id"])
            state = "connected" if pub["configured"] and pub["last_test_ok"] else "failed" if pub["configured"] and pub["last_test_ok"] is False \
                else "untested" if pub["configured"] else "not_connected"
            out.append({**pub, "name": st["name"], "store_status": st.get("status", "active"), "state": state,
                        "branch": st["store_id"] != PGS and (st.get("official") or st["store_id"] in seller_official())})
        out.sort(key=lambda x: (x["store_id"] != PGS, x["name"]))
        return {"items": out}

    @api.get("/admin/accurate/settings")
    async def get_settings(store_id: str = PGS, _=Depends(require_admin)):
        await store_or_404(db, store_id)
        return public(await load(store_id), store_id)

    async def ensure_own_app(store_id: str, f: Fernet, tok: str, sec: str) -> None:
        """Every branch must use its own Accurate app: refuse a token/secret already saved for another store."""
        if not (tok or sec):
            return
        others = await db.settings.find({"key": "accurate", "store_id": {"$exists": True, "$ne": store_id}}, {"_id": 0}).to_list(500)
        for o in others:
            for field, val, label in (("api_token", tok, "API Token"), ("signature_secret", sec, "Signature Secret")):
                try:
                    same = bool(val) and bool(o.get(field)) and f.decrypt(o[field].encode()).decode() == val
                except InvalidToken:
                    same = False
                if same:
                    st = await db.stores.find_one({"store_id": o["store_id"]}, {"_id": 0, "name": 1}) or {}
                    raise HTTPException(status_code=400, detail=f"{label} ini sudah dipakai {st.get('name', o['store_id'])}. "
                                                                "Setiap cabang wajib memakai aplikasi Accurate sendiri")

    @api.put("/admin/accurate/settings")
    async def save_settings(body: SettingsIn, store_id: str = PGS, admin=Depends(require_admin)):
        await store_or_404(db, store_id)
        s, f = await load(store_id), _fernet()
        upd: dict = {"database_id": body.database_id.strip(), "app_name": body.app_name.strip(), "updated_at": datetime.now(timezone.utc), "updated_by": admin["user_id"]}
        tok, sec = body.api_token.strip(), body.signature_secret.strip()
        if not s.get("api_token") and not (tok and sec):
            raise HTTPException(status_code=400, detail="API Token dan Signature Secret wajib diisi")
        await ensure_own_app(store_id, f, tok, sec)
        if body.app_key.strip():
            upd |= {"app_key": f.encrypt(body.app_key.strip().encode()).decode(), "app_key_hint": _hint(body.app_key.strip())}
        if tok:
            upd |= {"api_token": f.encrypt(tok.encode()).decode(), "token_hint": _hint(tok)}
        if sec:
            upd |= {"signature_secret": f.encrypt(sec.encode()).decode(), "secret_hint": _hint(sec)}
        if tok or sec:  # new keys: the old host/session/test result no longer apply
            upd |= {"host": "", "session": "", "auto_sales_order": False, "last_test_ok": None, "last_test_message": "", "database_name": ""}
        await db.settings.update_one(key(store_id), {"$set": upd}, upsert=True)
        return public(await load(store_id), store_id)

    @api.delete("/admin/accurate/settings")
    async def delete_settings(store_id: str = PGS, _=Depends(require_admin)):
        """Disconnect only this store (removes its keys from PGS; nothing changes in Accurate)."""
        await store_or_404(db, store_id)
        await db.settings.delete_one(key(store_id))
        return public({}, store_id)

    @api.post("/admin/accurate/test")
    async def test_connection(store_id: str = PGS, _=Depends(require_admin)):
        await store_or_404(db, store_id)
        c = await client(store_id)
        now = datetime.now(timezone.utc)
        try:
            data = await c.call("POST", "/api/api-token.do")
            d = data.get("d") or {}
            dbs = d.get("database") or d.get("data") or {}
            if isinstance(dbs, list):  # token linked to several databases: use the chosen one
                want = (await load(store_id)).get("database_id")
                dbs = next((x for x in dbs if str(x.get("id")) == want), dbs[0] if dbs else {})
            host = dbs.get("host") or d.get("host")
            if not host:
                raise HTTPException(status_code=502, detail="Accurate tidak mengirim alamat database. Pastikan token terhubung ke satu database")
            info = {"host": host.rstrip("/"), "session": d.get("session") or dbs.get("session") or "",
                    "database_name": dbs.get("alias") or dbs.get("name") or "", "last_test_at": now, "last_test_ok": True,
                    "last_test_message": f"Terhubung ke {dbs.get('alias') or dbs.get('name') or 'database Accurate'}"}
            if dbs.get("id") and not (await load(store_id)).get("database_id"):
                info["database_id"] = str(dbs["id"])
            await db.settings.update_one(key(store_id), {"$set": info})
        except HTTPException as e:
            await db.settings.update_one(key(store_id), {"$set": {"last_test_at": now, "last_test_ok": False, "auto_sales_order": False, "last_test_message": e.detail}})
            raise
        return public(await load(store_id), store_id)

    @api.get("/admin/accurate/warehouses")
    async def warehouses(store_id: str = PGS, _=Depends(require_admin)):
        c = await client(store_id)
        data = await c.call("GET", "/accurate/api/warehouse/list.do", {"fields": "id,name,description,suspended", "sp.pageSize": 100})
        return {"items": [{"id": w.get("id"), "name": w.get("name", ""), "description": w.get("description") or "", "suspended": bool(w.get("suspended"))}
                          for w in data.get("d") or []]}

    @api.put("/admin/accurate/warehouse")
    async def save_warehouse(body: WarehouseIn, store_id: str = PGS, _=Depends(require_admin)):
        """The gudang (in this store's own Accurate) whose stock is this store's stock and that its invoices use."""
        if not (await load(store_id)).get("api_token"):
            raise HTTPException(status_code=400, detail="Toko ini belum terhubung ke Accurate")
        await db.settings.update_one(key(store_id), {"$set": {"warehouse": body.warehouse.strip()}})
        return public(await load(store_id), store_id)

    @api.get("/admin/accurate/items")
    async def items_preview(page: int = 1, warehouse: str = "", store_id: str = PGS, _=Depends(require_admin)):
        """Read-only preview of the store's Accurate items with selling price (and stock of one warehouse if chosen)."""
        c = await client(store_id)
        params = {"fields": "id,no,name,unitPrice,unit1Name,availableToSell,itemType", "sp.page": max(1, page), "sp.pageSize": 25}
        if warehouse:
            params["warehouseName"] = warehouse
        data = await c.call("GET", "/accurate/api/item/list.do", params)
        sp = data.get("sp") or {}
        items = [{"id": i.get("id"), "no": i.get("no", ""), "name": i.get("name", ""), "price": i.get("unitPrice"), "unit": i.get("unit1Name", ""),
                  "stock": i.get("availableToSell"), "type": i.get("itemType", "")} for i in data.get("d") or []]
        nos = [i["no"] for i in items if i["no"]]
        linked = {p["sku"]: p["product_id"] for p in await db.products.find({"sku": {"$in": nos}}, {"sku": 1, "product_id": 1}).to_list(100)}
        for i in items:
            i["pgs_product_id"] = linked.get(i["no"])  # matched by Accurate item code = PGS SKU
        return {"items": items, "page": sp.get("page", page), "page_count": sp.get("pageCount", 1), "total": sp.get("rowCount", len(items))}

    @api.get("/accurate/callback")
    async def oauth_callback():
        """Callback URL registered in the Accurate developer area; the API-Token flow doesn't need it, so just point back to Admin."""
        return HTMLResponse("<html><body style='font-family:sans-serif;padding:24px'><h3>Aplikasi PGS di Accurate</h3>"
                            "<p>Pemasangan selesai. Kembali ke aplikasi PGS → Admin → Integrasi Accurate Online, lalu tempel API Token dan Signature Secret.</p></body></html>")
