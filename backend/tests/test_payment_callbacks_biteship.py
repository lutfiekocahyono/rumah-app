"""Payment callback -> paid -> Biteship auto-booking, and late/repeated callbacks never move a booked order back.

Runs the app in-process with dummy Midtrans/Xendit keys (preview has no real payment keys), against the real DB."""
import asyncio
import hashlib
import os
import sys
import uuid
from datetime import datetime, timezone

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["MIDTRANS_SERVER_KEY"] = "SB-Mid-server-TESTDUMMY"
os.environ["XENDIT_WEBHOOK_TOKEN"] = "xendit-test-token"
import server  # noqa: E402

TOTAL = 100000


def _order(method: str) -> dict:
    oid = f"TEST-PAY-{uuid.uuid4().hex[:8].upper()}"
    now = datetime.now(timezone.utc)
    return {"order_id": oid, "user_id": None, "owner": f"guest:{oid}", "items": [{"product_id": "pgs-9955", "name": "Uji", "price": 90000, "quantity": 1, "image": ""}],
            "subtotal": 90000, "shipping_cost": 10000, "discount": 0, "total": TOTAL, "balance_used": 0,
            "shipping": {"full_name": "Uji Bayar", "phone": "081200009999", "address": "Jl. Uji 1", "city": "Surabaya", "lat": -7.265, "lng": 112.75},
            "ship_weight_grams": 1000, "store_id": "pgs-official", "store_name": "PGS Sidoarjo",
            "courier": {"code": "bs:jne:reg", "name": "JNE Reguler", "cost": 10000, "eta": "1 - 2 hari", "source": "biteship", "company": "jne", "type": "reg", "instant": False, "test": True},
            "tracking_number": "", "status_history": [{"status": "pending", "at": now, "note": "Pesanan dibuat"}],
            "payment_method": method, "customer_type": "langsung", "status": "pending", "created_at": now}


def _mt(oid: str, ts: str) -> dict:
    gross = f"{TOTAL}.00"
    sig = hashlib.sha512(f"{oid}200{gross}{os.environ['MIDTRANS_SERVER_KEY']}".encode()).hexdigest()
    return {"order_id": oid, "status_code": "200", "gross_amount": gross, "transaction_status": ts, "fraud_status": "accept", "signature_key": sig}


async def _run(method: str):
    db = server.db
    o = _order(method)
    await db.orders.insert_one(dict(o))
    oid = o["order_id"]
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
            if method == "midtrans":
                send = lambda ts: c.post("/api/payments/midtrans/notification", json=_mt(oid, ts))
                paid, late = "settlement", "pending"
            else:
                send = lambda st: c.post("/api/payments/xendit/callback", headers={"x-callback-token": "xendit-test-token"},
                                         json={"external_id": oid, "amount": TOTAL, "status": st})
                paid, late = "PAID", "PENDING"
            r = await send(paid)
            assert r.status_code == 200, r.text
            d = await db.orders.find_one({"order_id": oid})
            assert d["status"] == "processing", d["status"]  # paid -> courier booked -> processing
            assert d["biteship"]["order_id"] == f"test-{oid}" and d["tracking_number"].startswith("TEST")
            first = d["biteship"]["order_id"]
            for ts in (paid, late, "expire" if method == "midtrans" else "EXPIRED"):  # repeated / late / out-of-order callbacks
                assert (await send(ts)).status_code == 200
            d = await db.orders.find_one({"order_id": oid})
            assert d["status"] == "processing" and d["biteship"]["order_id"] == first
            assert sum("dipesan otomatis" in h["note"] for h in d["status_history"]) == 1
            # bad signature / token rejected
            if method == "midtrans":
                bad = {**_mt(oid, "settlement"), "signature_key": "x"}
                assert (await c.post("/api/payments/midtrans/notification", json=bad)).status_code == 403
            else:
                assert (await c.post("/api/payments/xendit/callback", headers={"x-callback-token": "wrong"},
                                     json={"external_id": oid, "amount": TOTAL, "status": "PAID"})).status_code == 401
    finally:
        await db.orders.delete_one({"order_id": oid})


def test_callback_books_once_and_never_reverts():
    async def both():  # one event loop: the shared Motor client is bound to it
        await _run("midtrans")
        await _run("xendit")
    asyncio.run(both())
