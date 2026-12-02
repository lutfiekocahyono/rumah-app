# Iter84: Pesanan Penjualan otomatis ke Accurate (per store, default off) + per-branch Accurate app fields / duplicate key guard.
# Requires mock Accurate host: `python tests/accurate_mock.py 9912 &`. NEVER touches pgs-official settings or real Accurate.
import os
import time
import uuid
from datetime import datetime, timezone

import pytest
import requests
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
MOCK = "http://127.0.0.1:9912"
S1, S2 = "st_c789b1a7c3", "st_ec55e73baf"  # Toko Satu, TEST_Toko 09880 (no Accurate settings before)
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
F = Fernet(os.environ["KEY_ENCRYPTION_SECRET"].encode())
T0 = datetime.now(timezone.utc)
PRODS, ORDERS, GUESTS = [], [], []
PGS_BEFORE = db.settings.find_one({"key": "accurate", "store_id": "pgs-official"}, {"_id": 0})


def admin_h():
    r = requests.post(f"{API}/auth/login", json={"email": "admin@pgs.id", "password": "Admin1234!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def ah():
    return admin_h()


def mk_product(store, sku="SGCTK7CKGD"):
    pid = f"TEST-p84-{uuid.uuid4().hex[:8]}"
    st = db.stores.find_one({"store_id": store}, {"name": 1})
    db.products.insert_one({"product_id": pid, "name": f"TEST_Produk84 {pid[-4:]}", "sku": sku, "barcode": "", "price": 10000,
                            "original_price": 10000, "discount": 0, "stock": 50, "in_stock": True, "status": "active", "category": "TEST",
                            "categories": [], "image": "", "images": [], "description": "TEST", "store_id": store, "store_name": st["name"],
                            "rating": 0, "sold": 0, "views": 0, "min_order": 1, "created_at": T0, "updated_at": T0})
    PRODS.append(pid)
    return pid


def checkout(store, pid):
    g = f"TEST_g84_{uuid.uuid4().hex[:8]}"
    GUESTS.append(f"guest:{g}")
    h = {"X-Guest-Id": g}
    r = requests.post(f"{API}/cart/items", headers=h, json={"product_id": pid, "quantity": 1})
    assert r.status_code == 200, r.text
    r = requests.post(f"{API}/checkout", headers=h, json={"full_name": "TEST_Buyer84", "phone": "081200000084", "payment_method": "cod",
                                                          "courier": "pickup", "store_id": store})
    assert r.status_code == 200, f"checkout must always succeed: {r.status_code} {r.text}"
    oid = r.json()["order_id"]
    ORDERS.append(oid)
    return oid


def so_state(oid, wait=8):
    end = time.time() + wait
    while time.time() < end:
        s = (db.orders.find_one({"order_id": oid}) or {}).get("accurate_sales_order")
        if s and s.get("status") not in ("sending",):
            return s
        time.sleep(0.5)
    return (db.orders.find_one({"order_id": oid}) or {}).get("accurate_sales_order")


def mock_settings(store, **kw):
    doc = {"key": "accurate", "store_id": store, "api_token": F.encrypt(f"TEST_tok_{store}".encode()).decode(),
           "signature_secret": F.encrypt(f"TEST_sec_{store}".encode()).decode(), "host": MOCK, "session": "", "last_test_ok": True,
           "warehouse": "GUDANG SIDOARJO", "customer_no": "C-TEST84", "database_name": "TEST MOCK"} | kw
    db.settings.replace_one({"key": "accurate", "store_id": store}, doc, upsert=True)


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    assert requests.get(f"{MOCK}/_sales_orders", timeout=3).status_code == 200, "start tests/accurate_mock.py 9912"
    for s in (S1, S2):
        assert not db.settings.find_one({"key": "accurate", "store_id": s}), f"{s} already has Accurate settings; refusing"
    yield
    for s in (S1, S2):
        db.settings.delete_one({"key": "accurate", "store_id": s})
    for oid in ORDERS:
        db.orders.delete_one({"order_id": oid})
        db.notifications.delete_many({"link": f"/order/{oid}"})
    for pid in PRODS:
        db.products.delete_one({"product_id": pid})
    for g in GUESTS:
        db.carts.delete_one({"owner": g})
        db.activity.delete_one({"owner": g})
    assert db.settings.find_one({"key": "accurate", "store_id": "pgs-official"}, {"_id": 0}) == PGS_BEFORE, "pgs-official settings changed!"


# ---------- switch gate ----------
def test_auto_rejected_when_not_connected(ah):
    r = requests.put(f"{API}/admin/accurate/auto-sales-order", headers=ah, params={"store_id": S1}, json={"enabled": True})
    assert r.status_code == 400 and "uji koneksi" in r.json()["detail"].lower()
    # configured but not tested
    mock_settings(S1, last_test_ok=None)
    r = requests.put(f"{API}/admin/accurate/auto-sales-order", headers=ah, params={"store_id": S1}, json={"enabled": True})
    assert r.status_code == 400
    assert requests.get(f"{API}/admin/accurate/settings", headers=ah, params={"store_id": S1}).json()["auto_sales_order"] is False
    assert requests.put(f"{API}/admin/accurate/auto-sales-order", headers=ah, params={"store_id": "nope-xyz"}, json={"enabled": False}).status_code == 404


def test_auto_accepted_when_connected(ah):
    mock_settings(S1)
    r = requests.put(f"{API}/admin/accurate/auto-sales-order", headers=ah, params={"store_id": S1}, json={"enabled": True})
    assert r.status_code == 200 and r.json() == {"auto_sales_order": True}
    g = requests.get(f"{API}/admin/accurate/settings", headers=ah, params={"store_id": S1}).json()
    assert g["auto_sales_order"] is True
    st = [x for x in requests.get(f"{API}/admin/accurate/stores", headers=ah).json()["items"] if x["store_id"] == S1]
    assert st and st[0]["auto_sales_order"] is True and st[0]["state"] == "connected"


def test_non_admin_forbidden():
    r = requests.post(f"{API}/auth/login", json={"email": "jember@pgs.id", "password": "Jember123!"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert requests.put(f"{API}/admin/accurate/auto-sales-order", headers=h, params={"store_id": S1}, json={"enabled": True}).status_code == 403
    assert requests.get(f"{API}/admin/accurate/sales-orders", headers=h, params={"store_id": S1}).status_code == 403


# ---------- auto send on checkout ----------
def test_checkout_auto_on_sends(ah):
    mock_settings(S1, auto_sales_order=True)
    pid = mk_product(S1)
    oid = checkout(S1, pid)
    s = so_state(oid)
    assert s and s["status"] == "sent", s
    assert s["number"] == oid and s["by"] == "auto-accurate"
    sos = [x for x in requests.get(f"{MOCK}/_sales_orders").json() if x["number"] == oid]
    assert len(sos) == 1 and sos[0]["customerNo"] == "C-TEST84" and sos[0]["detailItem[0].itemNo"] == "SGCTK7CKGD"
    assert sos[0]["detailItem[0].warehouseName"] == "GUDANG SIDOARJO"
    # listed
    lst = requests.get(f"{API}/admin/accurate/sales-orders", headers=ah, params={"store_id": S1}).json()["items"]
    me = [x for x in lst if x["order_id"] == oid]
    assert me and me[0]["accurate_sales_order"]["status"] == "sent" and me[0]["buyer"] == "TEST_Buyer84" and len(lst) <= 20
    # manual resend of an already-sent one -> 409
    r = requests.post(f"{API}/admin/accurate/sales-order/{oid}", headers=ah, json={"confirm": True})
    assert r.status_code == 409


def test_other_store_unaffected(ah):
    pid = mk_product(S2)
    oid = checkout(S2, pid)
    time.sleep(3)
    assert "accurate_sales_order" not in db.orders.find_one({"order_id": oid})
    lst = requests.get(f"{API}/admin/accurate/sales-orders", headers=ah, params={"store_id": S2}).json()["items"]
    me = [x for x in lst if x["order_id"] == oid]
    assert me and me[0]["accurate_sales_order"] == {"status": "none"}
    assert not [x for x in requests.get(f"{MOCK}/_sales_orders").json() if x["number"] == oid]


def test_checkout_auto_off_nothing_sent(ah):
    r = requests.put(f"{API}/admin/accurate/auto-sales-order", headers=ah, params={"store_id": S1}, json={"enabled": False})
    assert r.status_code == 200 and r.json()["auto_sales_order"] is False
    oid = checkout(S1, PRODS[0])
    time.sleep(3)
    assert "accurate_sales_order" not in db.orders.find_one({"order_id": oid})
    assert not [x for x in requests.get(f"{MOCK}/_sales_orders").json() if x["number"] == oid]


# ---------- data problems -> failed, checkout still OK; resend ----------
def test_missing_customer_no_records_failed_then_resend(ah):
    mock_settings(S1, auto_sales_order=True, customer_no="")
    oid = checkout(S1, PRODS[0])
    s = so_state(oid)
    assert s and s["status"] == "failed" and "Kode Pelanggan" in s["error"], s
    assert not [x for x in requests.get(f"{MOCK}/_sales_orders").json() if x["number"] == oid]
    # resend still refused with same problem
    r = requests.post(f"{API}/admin/accurate/sales-order/{oid}", headers=ah, json={"confirm": True})
    assert r.status_code == 400 and "Kode Pelanggan" in r.json()["detail"]
    # fix data -> resend succeeds
    db.settings.update_one({"key": "accurate", "store_id": S1}, {"$set": {"customer_no": "C-TEST84"}})
    assert requests.post(f"{API}/admin/accurate/sales-order/{oid}", headers=ah, json={"confirm": False}).status_code == 400
    r = requests.post(f"{API}/admin/accurate/sales-order/{oid}", headers=ah, json={"confirm": True})
    assert r.status_code == 200, r.text
    assert r.json()["accurate_sales_order"]["status"] == "sent"
    assert db.orders.find_one({"order_id": oid})["accurate_sales_order"]["status"] == "sent"


def test_missing_warehouse_and_sku_failed(ah):
    mock_settings(S1, auto_sales_order=True, warehouse="")
    oid = checkout(S1, PRODS[0])
    s = so_state(oid)
    assert s and s["status"] == "failed" and "gudang" in s["error"].lower(), s
    mock_settings(S1, auto_sales_order=True)
    pid = mk_product(S1, sku="")
    oid2 = checkout(S1, pid)
    s2 = so_state(oid2)
    assert s2 and s2["status"] == "failed" and "SKU" in s2["error"], s2


def test_accurate_unreachable_failed(ah):
    mock_settings(S1, auto_sales_order=True, host="http://127.0.0.1:9")  # nothing listens -> 502
    oid = checkout(S1, PRODS[0])
    s = so_state(oid)
    assert s and s["status"] == "failed" and "Tidak bisa menghubungi" in s["error"], s


# ---------- token save resets switch; per-branch app fields; duplicate key guard ----------
def test_new_token_resets_auto_and_app_fields(ah):
    mock_settings(S1, auto_sales_order=True)
    tok = f"TEST_tok84_{uuid.uuid4().hex[:6]}"
    r = requests.put(f"{API}/admin/accurate/settings", headers=ah, params={"store_id": S1},
                     json={"api_token": tok, "signature_secret": f"TEST_sec84_{uuid.uuid4().hex[:6]}", "app_name": "TEST App Toko Satu",
                           "app_key": "TEST-appkey-1234"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["auto_sales_order"] is False and d["last_test_ok"] is None and d["app_name"] == "TEST App Toko Satu"
    assert d["app_key_hint"] == "••••1234" and d["token_hint"] == "••••" + tok[-4:]
    assert "app_key" not in d and "api_token" not in d
    # saving without new keys keeps app_key, does not reset (no token given)
    r2 = requests.put(f"{API}/admin/accurate/settings", headers=ah, params={"store_id": S1}, json={"app_name": "TEST App 2"})
    assert r2.status_code == 200 and r2.json()["app_key_hint"] == "••••1234" and r2.json()["app_name"] == "TEST App 2"
    # same token on another store -> rejected
    r3 = requests.put(f"{API}/admin/accurate/settings", headers=ah, params={"store_id": S2},
                      json={"api_token": tok, "signature_secret": "TEST_other_secret"})
    assert r3.status_code == 400 and "sudah dipakai Toko Satu" in r3.json()["detail"] and "Setiap cabang wajib memakai aplikasi Accurate sendiri" in r3.json()["detail"]
    assert not db.settings.find_one({"key": "accurate", "store_id": S2})
    # same token re-saved on its own store is fine
    r4 = requests.put(f"{API}/admin/accurate/settings", headers=ah, params={"store_id": S1}, json={"api_token": tok})
    assert r4.status_code == 200
