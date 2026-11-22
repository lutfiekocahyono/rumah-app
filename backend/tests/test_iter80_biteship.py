# Iteration 80: Biteship shipping (TEST MODE) - rates, admin settings, checkout auto-booking, shipment tracking, webhook
import asyncio
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api"
sys.path.insert(0, "/app/backend")

from pymongo import MongoClient  # noqa: E402

MDB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
PRODUCT = "pgs-9955"
STORE = "pgs-official"
PIN = {"lat": -7.4478, "lng": 112.7183}  # Sidoarjo
BS_ALL = ["bs:gojek:instant", "bs:gojek:same_day", "bs:grab:instant", "bs:lalamove:motorcycle",
          "bs:jne:reg", "bs:jnt:ez", "bs:sicepat:reg", "bs:anteraja:reg"]
CREATED_USERS, CREATED_ORDERS = [], []


def login(email, pw):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw})
    if r.status_code != 200:
        pytest.skip(f"login failed {email}: {r.status_code}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


def credit(user_id, amount):
    async def go():
        from motor.motor_asyncio import AsyncIOMotorClient
        import support
        db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
        await support.credit(db, user_id, amount, "topup", "test", "uji")
    asyncio.run(go())


def new_user(pin=True):
    email = f"test_bs_{uuid.uuid4().hex[:8]}@example.com"
    r = requests.post(f"{API}/auth/register", json={"email": email, "password": "Test1234!", "name": "TEST_BS"})
    assert r.status_code == 200, r.text
    d = r.json()
    h = {"Authorization": f"Bearer {d['token']}"}
    uid = d["user"]["user_id"]
    CREATED_USERS.append(uid)
    addr = {"label": "Rumah", "recipient": "TEST_BS", "phone": "081234567890", "address": "Jl. Uji Coba No 1 Sidoarjo",
            "city": "Sidoarjo", "postal_code": "61211", "is_default": True}
    aid = None
    if pin:
        addr.update(PIN)
    a = requests.post(f"{API}/me/addresses", json=addr, headers=h) if pin else None
    if a is not None:
        assert a.status_code in (200, 201), a.text
        aid = [x for x in requests.get(f"{API}/me/addresses", headers=h).json()][0]["address_id"]
    c = requests.post(f"{API}/cart/items", json={"product_id": PRODUCT, "quantity": 1}, headers={**h, "X-Store-Id": STORE})
    assert c.status_code == 200, c.text
    return h, uid, aid
    a = requests.post(f"{API}/me/addresses", json=addr, headers=h)
    assert a.status_code in (200, 201), a.text
    aj = a.json()
    aid = aj.get("address_id") if isinstance(aj, dict) and "address_id" in aj else [x for x in requests.get(f"{API}/me/addresses", headers=h).json()][0]["address_id"]
    c = requests.post(f"{API}/cart/items", json={"product_id": PRODUCT, "quantity": 1}, headers={**h, "X-Store-Id": STORE})
    assert c.status_code == 200, c.text
    return h, uid, aid


def rates(h, aid=None):
    r = requests.post(f"{API}/shipping/rates", json={"store_id": STORE, **({"address_id": aid} if aid else {})}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def checkout(h, aid, courier, cost, pay="saldo"):
    return requests.post(f"{API}/checkout", headers=h, json={
        "full_name": "TEST_BS", "phone": "081234567890", "address": "Jl. Uji Coba No 1 Sidoarjo", "city": "Sidoarjo",
        "payment_method": pay, "store_id": STORE, "courier": courier, "address_id": aid, "expected_shipping_cost": cost})


@pytest.fixture(scope="module")
def admin():
    h = login("admin@pgs.id", "Admin1234!")
    orig = requests.get(f"{API}/admin/biteship", headers=h).json()
    yield h
    requests.put(f"{API}/admin/biteship", headers=h, json={"enabled": orig["enabled"], "couriers": orig["couriers"]})
    for oid in CREATED_ORDERS:  # give the reserved stock back, then remove the test order
        o = MDB.orders.find_one({"order_id": oid})
        if o:
            for i in o["items"]:
                MDB.products.update_one({"product_id": i["product_id"], "stock": {"$lt": 9999}}, {"$inc": {"stock": i["quantity"]}})
            MDB.orders.delete_one({"order_id": oid})
    for uid in CREATED_USERS:
        MDB.users.delete_one({"user_id": uid, "email": {"$regex": "^test_bs_"}})
        MDB.addresses.delete_many({"user_id": uid})
        for c in ("wallets", "wallet_tx", "notifications", "activity_logs", "activity"):
            MDB[c].delete_many({"user_id": uid})
        MDB.carts.delete_many({"owner": f"user:{uid}"})


@pytest.fixture(scope="module")
def buyer(admin):
    return new_user()


class TestRates:
    def test_rates_with_pin(self, buyer):
        h, _, aid = buyer
        opts = rates(h, aid)
        codes = [o["code"] for o in opts]
        assert "pickup" in codes
        for c in BS_ALL:
            assert c in codes, f"{c} missing: {codes}"
        bs = [o for o in opts if o.get("source") == "biteship"]
        assert all(o["test"] is True for o in bs)
        assert all(isinstance(o["cost"], int) and o["cost"] > 0 for o in bs)
        assert not any(c in codes for c in ("jne", "jnt", "sicepat")), codes

    def test_rates_without_address(self, buyer):
        h, _, _ = buyer
        opts = rates(h)
        assert not any(o.get("source") == "biteship" for o in opts)
        assert any(o["code"] == "pickup" for o in opts)

    def test_address_without_pin_rejected(self, buyer):
        h, _, _ = buyer
        r = requests.post(f"{API}/me/addresses", headers=h, json={"label": "X", "recipient": "TEST_BS", "phone": "081234567890",
                                                                 "address": "Jl. Tanpa Pin 1", "city": "Sidoarjo"})
        assert r.status_code == 400


class TestAdminSettings:
    def test_get(self, admin):
        r = requests.get(f"{API}/admin/biteship", headers=admin)
        assert r.status_code == 200
        d = r.json()
        assert d["mode"] == "test" and d["configured"] is False
        assert d["webhook_path"].startswith("/api/shipping/biteship/webhook/") and len(d["webhook_path"]) > 35
        assert "api_key_enc" not in d

    def test_non_admin_403(self, buyer):
        h, _, _ = buyer
        assert requests.get(f"{API}/admin/biteship", headers=h).status_code == 403
        assert requests.put(f"{API}/admin/biteship", headers=h, json={"couriers": ["jne"]}).status_code == 403
        assert requests.get(f"{API}/admin/biteship").status_code in (401, 403)

    def test_disable_lalamove(self, admin, buyer):
        h, _, aid = buyer
        r = requests.put(f"{API}/admin/biteship", headers=admin, json={"enabled": True, "couriers": [c for c in ["gojek", "grab", "jne", "jnt", "sicepat", "anteraja"]]})
        assert r.status_code == 200 and "lalamove" not in r.json()["couriers"]
        codes = [o["code"] for o in rates(h, aid)]
        assert not any("lalamove" in c for c in codes) and "bs:gojek:instant" in codes

    def test_empty_couriers_400(self, admin):
        assert requests.put(f"{API}/admin/biteship", headers=admin, json={"enabled": True, "couriers": []}).status_code == 400
        assert requests.put(f"{API}/admin/biteship", headers=admin, json={"enabled": True, "couriers": ["bogus"]}).status_code == 400

    def test_disabled_manual_only(self, admin, buyer):
        h, _, aid = buyer
        assert requests.put(f"{API}/admin/biteship", headers=admin, json={"enabled": False, "couriers": ["gojek"]}).status_code == 200
        opts = rates(h, aid)
        assert not any(o.get("source") == "biteship" for o in opts)

    def test_fake_key_then_remove(self, admin):
        r = requests.put(f"{API}/admin/biteship", headers=admin, json={"enabled": True, "couriers": ["gojek"], "api_key": "TEST_fake_key_abcd"})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["configured"] is True and d["mode"] == "live" and d["key_hint"].endswith("abcd")
        assert d["key_status"]["state"] in ("invalid", "unknown")
        r2 = requests.put(f"{API}/admin/biteship", headers=admin, json={"enabled": True, "couriers": ["gojek"], "api_key": ""})
        d2 = r2.json()
        assert d2["configured"] is False and d2["mode"] == "test" and d2["key_status"] is None

    def test_restore_all(self, admin):
        r = requests.put(f"{API}/admin/biteship", headers=admin, json={"enabled": True, "couriers": ["gojek", "grab", "lalamove", "jne", "jnt", "sicepat", "anteraja"]})
        assert r.status_code == 200 and len(r.json()["couriers"]) == 7


class TestWebhook:
    def test_webhook(self, admin):
        path = requests.get(f"{API}/admin/biteship", headers=admin).json()["webhook_path"]
        r = requests.post(f"{BASE_URL}{path}")
        assert r.status_code == 200 and r.json() == {"ok": True}
        r = requests.post(f"{BASE_URL}{path}", json={"order_id": "nonexistent"})
        assert r.status_code == 200
        assert requests.post(f"{API}/shipping/biteship/webhook/wrongtoken").status_code == 404


class TestCheckoutBooking:
    order_id = None

    def test_409_mismatch(self, buyer):
        h, _, aid = buyer
        r = checkout(h, aid, "bs:gojek:instant", 1)
        assert r.status_code == 409, r.text

    def test_saldo_checkout_autobook(self, admin, buyer):
        h, uid, aid = buyer
        gj = next(o for o in rates(h, aid) if o["code"] == "bs:gojek:instant")
        credit(uid, 5_000_000)
        r = checkout(h, aid, "bs:gojek:instant", gj["cost"])
        assert r.status_code == 200, r.text
        oid = r.json()["order_id"]
        CREATED_ORDERS.append(oid)
        TestCheckoutBooking.order_id = oid
        import time
        time.sleep(3)
        o = MDB.orders.find_one({"order_id": oid})
        assert o["status"] == "processing", o["status"]
        assert o["tracking_number"].startswith("TEST")
        assert o["biteship"]["order_id"] == f"test-{oid}"
        assert o["biteship"]["status"] == "confirmed"
        assert any("dipesan otomatis (mode uji)" in (s.get("note") or "") for s in o["status_history"])
        assert o["shipping"].get("lat") == PIN["lat"]
        assert o["courier"]["source"] == "biteship" and o["shipping_cost"] == gj["cost"]
        # API view
        g = requests.get(f"{API}/orders/{oid}", headers=h).json()
        assert g["status"] == "processing" and g["tracking_number"].startswith("TEST")

    def test_shipment_access(self, admin, buyer):
        oid = TestCheckoutBooking.order_id
        assert oid
        h, _, _ = buyer
        r = requests.get(f"{API}/orders/{oid}/shipment", headers=h)
        assert r.status_code == 200 and r.json()["order_id"] == f"test-{oid}"
        assert requests.get(f"{API}/orders/{oid}/shipment").status_code == 404
        other, _, _ = new_user(pin=False)
        assert requests.get(f"{API}/orders/{oid}/shipment", headers=other).status_code == 404
        assert requests.get(f"{API}/orders/{oid}/shipment", headers=admin).status_code == 200
        sa = login("sidoarjo@pgs.id", "Sidoarjo123!")
        assert requests.get(f"{API}/orders/{oid}/shipment", headers=sa).status_code == 200
        jb = login("jombang@pgs.id", "Jombang123!")
        assert requests.get(f"{API}/orders/{oid}/shipment", headers=jb).status_code == 404

    def test_rebook_idempotent(self, admin):
        oid = TestCheckoutBooking.order_id
        bid = MDB.orders.find_one({"order_id": oid})["biteship"]["tracking_id"]
        r = requests.post(f"{API}/orders/{oid}/shipment/book", headers=admin)
        assert r.status_code == 400, r.text
        assert MDB.orders.find_one({"order_id": oid})["biteship"]["tracking_id"] == bid

    def test_progression_picked_shipped(self, buyer):
        oid = TestCheckoutBooking.order_id
        h, _, _ = buyer
        MDB.orders.update_one({"order_id": oid}, {"$set": {"biteship.booked_at": datetime.now(timezone.utc) - timedelta(minutes=7)}})
        r = requests.get(f"{API}/orders/{oid}/shipment", headers=h)
        assert r.status_code == 200
        assert r.json()["status"] == "picked", r.json()
        assert len(r.json()["history"]) == 4
        o = MDB.orders.find_one({"order_id": oid})
        assert o["status"] == "shipped"
        assert sum(1 for s in o["status_history"] if s["status"] == "shipped") == 1
        # call again - no duplicate history
        requests.get(f"{API}/orders/{oid}/shipment", headers=h)
        o = MDB.orders.find_one({"order_id": oid})
        assert sum(1 for s in o["status_history"] if s["status"] == "shipped") == 1

    def test_progression_delivered(self, buyer):
        oid = TestCheckoutBooking.order_id
        h, _, _ = buyer
        MDB.orders.update_one({"order_id": oid}, {"$set": {"biteship.booked_at": datetime.now(timezone.utc) - timedelta(minutes=25)}})
        r = requests.get(f"{API}/orders/{oid}/shipment", headers=h)
        assert r.json()["status"] == "delivered"
        assert MDB.orders.find_one({"order_id": oid})["status"] == "shipped"


class TestRegression:
    def test_pickup_cod(self, admin):
        h, _, aid = new_user()
        r = requests.post(f"{API}/checkout", headers=h, json={"full_name": "TEST_BS", "phone": "081234567890",
                                                             "payment_method": "cod", "store_id": STORE, "courier": "pickup"})
        assert r.status_code == 200, r.text
        CREATED_ORDERS.append(r.json()["order_id"])
        assert r.json()["status"] == "cod" and r.json().get("pickup_code")

    def test_cod_with_biteship_rejected(self, admin):
        h, _, aid = new_user()
        gj = next(o for o in rates(h, aid) if o["code"] == "bs:gojek:instant")
        r = checkout(h, aid, "bs:gojek:instant", gj["cost"], pay="cod")
        assert r.status_code == 400
