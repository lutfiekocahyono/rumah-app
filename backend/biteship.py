"""Pengiriman lewat Biteship: ongkir (kurir instan Gojek/Grab/Lalamove + reguler JNE/J&T/SiCepat/AnterAja) dari pin
cabang ke pin alamat pembeli, pesan kurir otomatis setelah pesanan dibayar, dan lacak status.

Kunci API diisi Super Admin di Admin > Pengaturan Pengiriman (terenkripsi, tidak pernah dikembalikan).
Tanpa kunci = MODE UJI: tarif simulasi dari jarak & berat, pesanan kurir & status pengiriman disimulasikan."""
import logging
import math
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import httpx
from cryptography.fernet import Fernet
from fastapi import Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

import branches

log = logging.getLogger("biteship")
BASE = "https://api.biteship.com"
ALL_COURIERS = ["gojek", "grab", "lalamove", "jne", "jnt", "sicepat", "anteraja"]
INSTANT = {"gojek", "grab", "lalamove"}
CACHE_TTL = 600
_cache: Dict[tuple, tuple] = {}

STATUS_LABEL = {
    "confirmed": "Pesanan kurir dikonfirmasi", "scheduled": "Penjemputan dijadwalkan", "allocated": "Kurir ditugaskan",
    "picking_up": "Kurir menuju toko", "picked": "Paket diambil kurir", "dropping_off": "Paket menuju alamat Anda",
    "delivered": "Paket diterima", "on_hold": "Pengiriman ditahan", "cancelled": "Pengiriman dibatalkan",
    "rejected": "Ditolak kurir", "courier_not_found": "Kurir tidak ditemukan", "return_in_transit": "Paket dikembalikan ke toko",
    "returned": "Paket kembali ke toko", "disposed": "Paket dimusnahkan",
}
IN_TRANSIT = {"picked", "dropping_off", "delivered", "on_hold"}
# Test-mode simulation: minutes after booking -> status
LOCK_STALE = timedelta(minutes=3)  # a booking lock older than this belongs to a crashed attempt
FINAL = {"cancelled", "delivered", "returned", "disposed"}


async def _noop(order_id: str) -> None:
    return None


cancel_hook = _noop  # replaced in register(); called when a store/admin cancels an order
MOCK_STEPS = [(0, "confirmed"), (1, "allocated"), (3, "picking_up"), (6, "picked"), (10, "dropping_off"), (20, "delivered")]


def _fernet() -> Fernet:
    return Fernet(os.environ["KEY_ENCRYPTION_SECRET"].encode())


def _postal(*texts: str) -> Optional[int]:
    for t in texts:
        m = re.search(r"\b(\d{5})\b", t or "")
        if m:
            return int(m.group(1))
    return None


def _round(n: float) -> int:
    return int(math.ceil(n / 500.0) * 500)


def _mock_rates(km: float, grams: int) -> List[dict]:
    """Deterministic simulated tariffs (only in test mode)."""
    kg = max(1, math.ceil(grams / 1000))
    out = []
    if km <= 40:
        base = max(12000, 2600 * km)
        if grams <= 20000:
            out += [("gojek", "GoSend", "instant", "Instant", base, "1 - 3 jam"),
                    ("gojek", "GoSend", "same_day", "Same Day", base * 0.75, "6 - 8 jam"),
                    ("grab", "GrabExpress", "instant", "Instant", base * 1.05, "1 - 3 jam"),
                    ("lalamove", "Lalamove", "motorcycle", "Motor", base * 0.95, "1 - 3 jam")]
        elif grams <= 300000:
            out.append(("lalamove", "Lalamove", "mpv", "Mobil", base * 3, "1 - 3 jam"))
    per = 8000 if km < 30 else 11000 if km < 150 else 17000 if km < 600 else 28000
    eta = "1 - 2 hari" if km < 150 else "2 - 4 hari" if km < 600 else "3 - 6 hari"
    out += [("jne", "JNE", "reg", "Reguler", per * kg, eta), ("jnt", "J&T", "ez", "EZ", per * kg * 0.97, eta),
            ("sicepat", "SiCepat", "reg", "REG", per * kg * 0.95, eta), ("anteraja", "AnterAja", "reg", "Reguler", per * kg * 0.98, eta)]
    return [{"company": c, "courier_name": n, "type": t, "service": s, "price": _round(p), "eta": e} for c, n, t, s, p, e in out]


class BiteshipSettingsIn(BaseModel):
    api_key: Optional[str] = Field(default=None, max_length=300)  # None = keep, "" = remove
    enabled: bool = True
    couriers: List[str] = Field(default_factory=lambda: list(ALL_COURIERS))


def register(api, db, require_admin, get_current_user, get_optional_user, notify_user):

    async def settings() -> dict:
        return await db.settings.find_one({"key": "biteship"}, {"_id": 0}) or {}

    async def api_key() -> Optional[str]:
        s = await settings()
        if not s.get("api_key_enc"):
            return None
        try:
            return _fernet().decrypt(s["api_key_enc"].encode()).decode()
        except Exception:
            log.error("cannot decrypt biteship key")
            return None

    async def _call(method: str, path: str, key: str, **kw) -> dict:
        async with httpx.AsyncClient(base_url=BASE, timeout=20) as c:
            r = await c.request(method, path, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, **kw)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code >= 400 or data.get("success") is False:
            log.warning("Biteship %s %s -> %s %s", method, path, r.status_code, str(data)[:300])
            raise HTTPException(status_code=502, detail=f"Biteship: {data.get('error') or 'permintaan gagal'}")
        return data

    def _public(s: dict) -> dict:
        return {"configured": bool(s.get("api_key_enc")), "key_hint": s.get("key_hint", ""), "enabled": s.get("enabled", True),
                "mode": "live" if s.get("api_key_enc") else "test", "couriers": s.get("couriers") or ALL_COURIERS,
                "all_couriers": ALL_COURIERS, "key_status": s.get("key_status") if s.get("api_key_enc") else None,
                "webhook_path": f"/api/shipping/biteship/webhook/{s.get('webhook_token', '')}"}

    async def _ensure_token() -> None:
        await db.settings.update_one({"key": "biteship", "webhook_token": {"$exists": False}},
                                     {"$set": {"webhook_token": secrets.token_urlsafe(18)}}, upsert=False)

    async def _verify(key: str) -> dict:
        try:
            async with httpx.AsyncClient(base_url=BASE, timeout=10) as c:
                r = await c.get("/v1/couriers", headers={"Authorization": f"Bearer {key}"})
            st = ({"state": "valid", "message": "Kunci valid dan terhubung ke Biteship"} if r.status_code < 400 else
                  {"state": "invalid", "message": "Kunci ditolak Biteship (tidak valid / dinonaktifkan)"} if r.status_code in (401, 403) else
                  {"state": "unknown", "message": f"Biteship error {r.status_code}, coba lagi nanti"})
        except Exception:
            st = {"state": "unknown", "message": "Tidak bisa menghubungi Biteship, coba lagi nanti"}
        st["checked_at"] = datetime.now(timezone.utc)
        await db.settings.update_one({"key": "biteship"}, {"$set": {"key_status": st}})
        return st

    @api.get("/admin/biteship")
    async def get_biteship(_=Depends(require_admin)):
        if not await db.settings.find_one({"key": "biteship"}):
            await db.settings.insert_one({"key": "biteship", "enabled": True, "couriers": ALL_COURIERS})
        await _ensure_token()
        return _public(await settings())

    @api.put("/admin/biteship")
    async def put_biteship(body: BiteshipSettingsIn, _=Depends(require_admin)):
        upd: dict = {"enabled": body.enabled, "couriers": [c for c in ALL_COURIERS if c in body.couriers]}
        if not upd["couriers"]:
            raise HTTPException(status_code=400, detail="Pilih minimal satu kurir")
        if body.api_key is not None:
            k = body.api_key.strip()
            upd["api_key_enc"] = _fernet().encrypt(k.encode()).decode() if k else None
            upd["key_hint"] = f"••••{k[-4:]}" if k else ""
        await db.settings.update_one({"key": "biteship"}, {"$set": upd}, upsert=True)
        await _ensure_token()
        _cache.clear()
        if body.api_key is not None and body.api_key.strip():
            await _verify(body.api_key.strip())
        elif body.api_key is not None:
            await db.settings.update_one({"key": "biteship"}, {"$unset": {"key_status": ""}})
        return _public(await settings())

    @api.post("/admin/biteship/verify")
    async def verify_biteship(_=Depends(require_admin)):
        key = await api_key()
        if not key:
            raise HTTPException(status_code=400, detail="Isi API key Biteship dulu")
        await _verify(key)
        return _public(await settings())

    # ---------------- rates ----------------
    async def rates(store: dict, dest: dict, grams: int, value: int = 0) -> Optional[List[dict]]:
        """Courier options from the branch pin to the buyer pin. None = Biteship off / unusable (caller uses manual tariffs)."""
        s = await settings()
        if not s.get("enabled", True):
            return None
        origin = branches.point(store)
        if not origin or dest.get("lat") is None or dest.get("lng") is None:
            return None
        couriers = s.get("couriers") or ALL_COURIERS
        key = await api_key()
        ck = (store["store_id"], round(dest["lat"], 5), round(dest["lng"], 5), grams, ",".join(couriers), bool(key))
        hit = _cache.get(ck)
        if hit and hit[0] > time.time():
            return hit[1]
        if key:
            body = {"origin_latitude": origin[0], "origin_longitude": origin[1],
                    "destination_latitude": dest["lat"], "destination_longitude": dest["lng"], "couriers": ",".join(couriers),
                    "items": [{"name": "Paket Pusat Grosir Sidoarjo", "value": max(1, value), "weight": grams, "quantity": 1}]}
            op, dp = _postal(store.get("postal_code", ""), store.get("address", "")), _postal(dest.get("postal_code", ""), dest.get("address", ""))
            if op:
                body["origin_postal_code"] = op
            if dp:
                body["destination_postal_code"] = dp
            try:
                data = await _call("POST", "/v1/rates/couriers", key, json=body)
            except Exception:
                return None
            raw = [{"company": p.get("courier_code") or p.get("company"), "courier_name": p.get("courier_name") or p.get("company", "").upper(),
                    "type": p.get("courier_service_code") or p.get("type"), "service": p.get("courier_service_name") or "",
                    "price": int(p.get("price") or 0), "eta": (p.get("duration") or "").replace("days", "hari").replace("hours", "jam")}
                   for p in data.get("pricing") or [] if p.get("price")]
        else:
            raw = [r for r in _mock_rates(branches._km(origin, (dest["lat"], dest["lng"])), grams) if r["company"] in couriers]
        out = [{"code": f"bs:{r['company']}:{r['type']}", "name": f"{r['courier_name']} {r['service']}".strip(), "cost": r["price"],
                "eta": r["eta"], "active": True, "source": "biteship", "company": r["company"], "type": r["type"],
                "instant": r["company"] in INSTANT, "test": not key} for r in raw]
        out.sort(key=lambda c: (not c["instant"], c["cost"]))
        _cache[ck] = (time.time() + CACHE_TTL, out)
        return out

    # ---------------- booking & tracking ----------------
    async def _push(order: dict, bs: dict, note: str, status: Optional[str] = None) -> None:
        upd: dict = {"biteship": bs, "updated_at": datetime.now(timezone.utc)}
        if bs.get("waybill_id"):
            upd["tracking_number"] = bs["waybill_id"]
        push = None
        if status and status != order["status"]:
            upd["status"] = status
            push = {"status": status, "at": datetime.now(timezone.utc), "note": note}
        await db.orders.update_one({"order_id": order["order_id"]}, {"$set": upd, **({"$push": {"status_history": push}} if push else {})})
        order.update(upd)
        if push:
            order.setdefault("status_history", []).append(push)

    async def _apply_status(order: dict, bs: dict, new: str, history: Optional[list] = None) -> None:
        if new == bs.get("status") and history is None:
            return
        bs = {**bs, "status": new, "status_label": STATUS_LABEL.get(new, new), "updated_at": datetime.now(timezone.utc)}
        if history is not None:
            bs["history"] = history
        to = "shipped" if new in IN_TRANSIT and order["status"] in ("paid", "processing") else None
        await _push(order, bs, f"Dikirim {order['courier']['name']}" + (f" · resi {bs['waybill_id']}" if bs.get("waybill_id") else ""), to)
        if to:
            await notify_user(order.get("user_id"), "order", f"Pesanan {order['order_id']} sedang dikirim",
                              f"{order['courier']['name']} sudah mengambil paket Anda.", f"/order/{order['order_id']}")

    async def book(order_id: str) -> Optional[dict]:
        """Order the courier for a paid Biteship order. Idempotent: never books twice."""
        order = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        if not order or (order.get("courier") or {}).get("source") != "biteship" or order["status"] != "paid":
            return None
        if (order.get("biteship") or {}).get("order_id"):
            return order["biteship"]
        now = datetime.now(timezone.utc)
        lock = await db.orders.find_one_and_update(
            {"order_id": order_id, "$or": [{"biteship_lock": {"$exists": False}}, {"biteship_lock": {"$lt": now - LOCK_STALE}}]},
            {"$set": {"biteship_lock": now}})
        if not lock:
            return order.get("biteship")
        c, ship = order["courier"], order.get("shipping") or {}
        store = await db.stores.find_one({"store_id": order["store_id"]}, {"_id": 0}) or {"store_id": order["store_id"]}
        origin = branches.point(store)
        key = await api_key()
        bs: dict = {"mode": "live" if key else "test", "company": c.get("company"), "type": c.get("type"), "history": []}
        try:
            if key:
                phone = store.get("phone") or os.environ.get("OWNER_WHATSAPP", "")
                body = {"shipper_contact_name": "Pusat Grosir Sidoarjo", "shipper_contact_phone": phone,
                        "origin_contact_name": store.get("name", "PGS"), "origin_contact_phone": phone,
                        "origin_address": store.get("address") or store.get("city", ""),
                        "origin_coordinate": {"latitude": origin[0], "longitude": origin[1]},
                        "destination_contact_name": ship.get("full_name", ""), "destination_contact_phone": ship.get("phone", ""),
                        "destination_address": f"{ship.get('address', '')}, {ship.get('city', '')}",
                        "destination_coordinate": {"latitude": ship.get("lat"), "longitude": ship.get("lng")},
                        "courier_company": c.get("company"), "courier_type": c.get("type"), "delivery_type": "now",
                        "reference_id": order_id, "order_note": f"Pesanan {order_id}",
                        "items": [{"name": i["name"][:100], "value": i["price"], "quantity": i["quantity"], "weight": max(1, int(order.get("ship_weight_grams") or 1000) // max(1, sum(x["quantity"] for x in order["items"])))}
                                  for i in order["items"]]}
                op, dp = _postal(store.get("postal_code", ""), store.get("address", "")), _postal(ship.get("postal_code", ""), ship.get("address", ""))
                if op:
                    body["origin_postal_code"] = op
                if dp:
                    body["destination_postal_code"] = dp
                data = await _call("POST", "/v1/orders", key, json=body)
                cr = data.get("courier") or {}
                bs.update({"order_id": data.get("id"), "tracking_id": cr.get("tracking_id"), "waybill_id": cr.get("waybill_id") or "",
                           "driver_name": cr.get("name") or cr.get("driver_name") or "", "driver_phone": cr.get("phone") or cr.get("driver_phone") or "",
                           "link": cr.get("link") or ""})
                first = data.get("status") or "confirmed"
            else:
                bs.update({"order_id": f"test-{order_id}", "tracking_id": f"TRK{secrets.token_hex(4).upper()}",
                           "waybill_id": f"TEST{secrets.token_hex(4).upper()}", "driver_name": "", "driver_phone": "", "link": ""})
                first = "confirmed"
            bs.update({"status": first, "status_label": STATUS_LABEL.get(first, first), "booked_at": datetime.now(timezone.utc),
                       "updated_at": datetime.now(timezone.utc), "error": ""})
            bs["history"] = [{"status": first, "note": STATUS_LABEL.get(first, first), "at": bs["booked_at"]}]
            await _push(order, bs, f"Kurir {c['name']} dipesan otomatis" + (" (mode uji)" if not key else ""), "processing")
        except Exception as e:
            log.exception("Biteship booking failed for %s", order_id)
            bs["error"] = getattr(e, "detail", None) or "Gagal memesan kurir, coba lagi"
            await db.orders.update_one({"order_id": order_id}, {"$set": {"biteship": bs}, "$unset": {"biteship_lock": ""}})
            return bs
        return bs

    async def refresh(order: dict) -> dict:
        """Latest courier status (live: from Biteship; test: simulated by elapsed time)."""
        bs = order.get("biteship") or {}
        if not bs.get("order_id"):
            return bs
        if bs.get("mode") == "test":
            booked = bs["booked_at"].replace(tzinfo=timezone.utc) if bs["booked_at"].tzinfo is None else bs["booked_at"]
            mins = (datetime.now(timezone.utc) - booked).total_seconds() / 60
            steps = [(m, s) for m, s in MOCK_STEPS if mins >= m]
            if bs.get("status") not in FINAL and steps[-1][1] != bs.get("status"):
                hist = [{"status": s, "note": STATUS_LABEL[s], "at": datetime.fromtimestamp(booked.timestamp() + m * 60, timezone.utc)} for m, s in steps]
                await _apply_status(order, bs, steps[-1][1], hist)
            return order.get("biteship") or bs
        key = await api_key()
        if not key:
            return bs
        data = await _call("GET", f"/v1/orders/{bs['order_id']}", key)
        cr = data.get("courier") or {}
        bs = {**bs, "waybill_id": cr.get("waybill_id") or bs.get("waybill_id", ""), "driver_name": cr.get("name") or bs.get("driver_name", ""),
              "driver_phone": cr.get("phone") or bs.get("driver_phone", ""), "link": cr.get("link") or bs.get("link", "")}
        hist = [{"status": h.get("status"), "note": h.get("note") or STATUS_LABEL.get(h.get("status"), ""), "at": h.get("updated_at")}
                for h in cr.get("history") or []]
        await _apply_status(order, bs, data.get("status") or bs.get("status"), hist or bs.get("history"))
        return order.get("biteship") or bs

    async def cancel(order_id: str) -> None:
        """Order cancelled by the store/admin -> cancel the courier booking too."""
        order = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        bs = (order or {}).get("biteship") or {}
        if not bs.get("order_id") or bs.get("status") in FINAL:
            return
        err = ""
        if bs.get("mode") == "live":
            key = await api_key()
            try:
                if not key:
                    raise RuntimeError("no key")
                await _call("POST", f"/v1/orders/{bs['order_id']}/cancel", key,
                            json={"cancellation_reason_code": "others", "cancellation_reason": "Pesanan dibatalkan toko"})
            except Exception:
                log.exception("Biteship cancel failed for %s", order_id)
                err = "Gagal membatalkan kurir di Biteship, batalkan manual di dashboard Biteship"
        now = datetime.now(timezone.utc)
        await db.orders.update_one({"order_id": order_id}, {"$set": {
            "biteship.status": "cancelled", "biteship.status_label": STATUS_LABEL["cancelled"], "biteship.updated_at": now, "biteship.error": err},
            "$push": {"biteship.history": {"status": "cancelled", "note": STATUS_LABEL["cancelled"], "at": now}}})

    global cancel_hook
    cancel_hook = cancel

    async def _can_see(order: dict, authorization: Optional[str], x_guest_id: Optional[str]) -> bool:
        user = await get_optional_user(authorization)
        if user and (user.get("role") == "admin" or order.get("user_id") == user["user_id"]):
            return True
        if user and await db.stores.find_one({"owner_id": user["user_id"], "store_id": order["store_id"]}):
            return True
        return bool(x_guest_id) and order.get("owner") == f"guest:{x_guest_id}"

    @api.get("/orders/{order_id}/shipment")
    async def order_shipment(order_id: str, authorization: Optional[str] = Header(default=None), x_guest_id: Optional[str] = Header(default=None)):
        order = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        if not order or not await _can_see(order, authorization, x_guest_id):
            raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
        return await refresh(order)

    @api.post("/orders/{order_id}/shipment/book")
    async def rebook(order_id: str, user=Depends(get_current_user)):
        order = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        if not order or not (user.get("role") == "admin" or await db.stores.find_one({"owner_id": user["user_id"], "store_id": order["store_id"]})):
            raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
        if order["status"] != "paid" or (order.get("courier") or {}).get("source") != "biteship":
            raise HTTPException(status_code=400, detail="Kurir hanya bisa dipesan untuk pesanan Biteship yang sudah dibayar")
        bs = await book(order_id)  # a running booking keeps its lock, so a double tap never books twice
        if bs and bs.get("error"):
            raise HTTPException(status_code=502, detail=bs["error"])
        return bs

    @api.post("/shipping/biteship/webhook/{token}")
    async def webhook(token: str, request: Request):
        s = await settings()
        if not s.get("webhook_token") or not secrets.compare_digest(token, s["webhook_token"]):
            raise HTTPException(status_code=404, detail="Not found")
        try:
            body = await request.json()
        except Exception:
            body = {}
        oid = body.get("order_id")  # empty body = Biteship's installation check
        if oid:
            order = await db.orders.find_one({"biteship.order_id": oid}, {"_id": 0})
            if order:
                try:
                    await refresh(order)  # re-read from Biteship instead of trusting the webhook body
                except Exception:
                    log.exception("Biteship webhook refresh failed for %s", oid)
        return {"ok": True}

    return rates, book
