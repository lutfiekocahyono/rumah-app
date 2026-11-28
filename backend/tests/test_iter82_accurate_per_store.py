# PGS iteration 82: Accurate per-store connection (each store/branch its own Accurate account).
# Requires mock Accurate host: cd /app/backend && python tests/accurate_mock.py 9911 &
# Safe: never calls real Accurate write endpoints, never applies sync to real products, never touches pgs-official's settings doc.
import os
import uuid
from datetime import datetime, timezone

import pytest
import requests
from cryptography.fernet import Fernet
from pymongo import MongoClient

BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
MOCK = "http://127.0.0.1:9911"


def _env(k):
    for line in open("/app/backend/.env"):
        if line.startswith(k + "="):
            return line.split("=", 1)[1].strip().strip('"')


DB = MongoClient(_env("MONGO_URL"))[_env("DB_NAME")]
FER = Fernet(_env("KEY_ENCRYPTION_SECRET").encode())
TEST_STORE = f"TEST_acc_{uuid.uuid4().hex[:6]}"
CREATED_ORDERS, CREATED_PREVIEWS = [], []
OFFICIAL_SNAPSHOT = DB.settings.find_one({"key": "accurate", "store_id": "pgs-official"}, {"_id": 0})


def _login(email, pw):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=20)
    if r.status_code != 200:
        pytest.skip(f"login failed for {email}: {r.status_code}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def admin():
    return _login("admin@pgs.id", "Admin1234!")


@pytest.fixture(scope="module")
def demo():
    return _login("demo@pgs.id", "Demo1234!")


@pytest.fixture(scope="module", autouse=True)
def setup_cleanup():
    DB.stores.insert_one({"store_id": TEST_STORE, "name": "TEST Accurate Store", "status": "active", "created_at": datetime.now(timezone.utc)})
    yield
    DB.stores.delete_one({"store_id": TEST_STORE})
    DB.settings.delete_one({"key": "accurate", "store_id": TEST_STORE})
    DB.settings.delete_one({"key": "accurate", "store_id": "pgs-jombang"})  # temporary mock doc
    if CREATED_ORDERS:
        DB.orders.delete_many({"order_id": {"$in": CREATED_ORDERS}})
    if CREATED_PREVIEWS:
        DB.accurate_sync.delete_many({"preview_id": {"$in": CREATED_PREVIEWS}})


def _official_unchanged():
    now = DB.settings.find_one({"key": "accurate", "store_id": "pgs-official"}, {"_id": 0})
    return now == OFFICIAL_SNAPSHOT


def _mk_order(store_id, store_name, pid="pgs-9955", name="Casserole 32 Cm Suggo SG-CS32"):
    oid = f"TEST_ORD_{uuid.uuid4().hex[:8].upper()}"
    DB.orders.insert_one({"order_id": oid, "user_id": "TEST_u", "items": [{"product_id": pid, "name": name, "price": 213000, "quantity": 2}],
                          "subtotal": 426000, "shipping_cost": 10000, "discount": 6000, "total": 430000, "store_id": store_id, "store_name": store_name,
                          "courier": {"code": "jne"}, "shipping": {"full_name": "TEST Buyer"}, "payment_method": "transfer", "status": "paid",
                          "created_at": datetime.now(timezone.utc)})
    CREATED_ORDERS.append(oid)
    return oid


# ---------------- store list & secrets
class TestStoresList:
    def test_non_admin_forbidden(self, demo):
        assert requests.get(f"{API}/admin/accurate/stores", headers=demo, timeout=20).status_code == 403
        assert requests.get(f"{API}/admin/accurate/settings", params={"store_id": "pgs-jember"}, headers=demo, timeout=20).status_code == 403

    def test_states(self, admin):
        r = requests.get(f"{API}/admin/accurate/stores", headers=admin, timeout=20)
        assert r.status_code == 200, r.text
        items = {x["store_id"]: x for x in r.json()["items"]}
        assert r.json()["items"][0]["store_id"] == "pgs-official"
        o = items["pgs-official"]
        # NOTE: the owner re-saved real keys during this run (was failed/••••96ec) -> compare with the live doc, never call real Accurate
        exp = "connected" if OFFICIAL_SNAPSHOT.get("last_test_ok") else "failed" if OFFICIAL_SNAPSHOT.get("last_test_ok") is False else "untested"
        assert o["state"] == exp and o["token_hint"] == OFFICIAL_SNAPSHOT["token_hint"] and o["branch"] is False
        assert "api_token" not in o and "signature_secret" not in o and "session" not in o
        for b in ("pgs-jember", "pgs-jombang"):
            assert items[b]["state"] == "not_connected" and items[b]["branch"] is True and items[b]["token_hint"] == ""

    def test_unknown_store_404(self, admin):
        assert requests.get(f"{API}/admin/accurate/settings", params={"store_id": "no-such"}, headers=admin, timeout=20).status_code == 404
        assert requests.put(f"{API}/admin/accurate/settings", params={"store_id": "no-such"}, json={"api_token": "a", "signature_secret": "b"},
                            headers=admin, timeout=20).status_code == 404


# ---------------- per-store isolation
class TestIsolation:
    def test_save_requires_both_keys(self, admin):
        r = requests.put(f"{API}/admin/accurate/settings", params={"store_id": TEST_STORE}, json={"api_token": "only-token"}, headers=admin, timeout=20)
        assert r.status_code == 400

    def test_save_encrypted_hints_only(self, admin):
        tok, sec = "TEST_dummy_token_abcd1234", "TEST_dummy_secret_wxyz9876"
        r = requests.put(f"{API}/admin/accurate/settings", params={"store_id": TEST_STORE}, json={"api_token": tok, "signature_secret": sec}, headers=admin, timeout=20)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["configured"] is True and d["token_hint"] == "••••1234" and d["secret_hint"] == "••••9876" and d["store_id"] == TEST_STORE
        assert tok not in r.text and sec not in r.text
        doc = DB.settings.find_one({"key": "accurate", "store_id": TEST_STORE})
        assert doc["api_token"] != tok and FER.decrypt(doc["api_token"].encode()).decode() == tok
        assert FER.decrypt(doc["signature_secret"].encode()).decode() == sec
        g = requests.get(f"{API}/admin/accurate/settings", params={"store_id": TEST_STORE}, headers=admin, timeout=20)
        assert tok not in g.text and g.json()["token_hint"] == "••••1234"
        st = {x["store_id"]: x for x in requests.get(f"{API}/admin/accurate/stores", headers=admin, timeout=20).json()["items"]}
        assert st[TEST_STORE]["state"] == "untested" and st["pgs-official"]["token_hint"] == OFFICIAL_SNAPSHOT["token_hint"]
        assert _official_unchanged()

    def test_delete_only_this_store(self, admin):
        r = requests.delete(f"{API}/admin/accurate/settings", params={"store_id": TEST_STORE}, headers=admin, timeout=20)
        assert r.status_code == 200 and r.json()["configured"] is False
        assert DB.settings.find_one({"key": "accurate", "store_id": TEST_STORE}) is None
        assert _official_unchanged()


# ---------------- not connected store -> 400, no effect on others
class TestNotConnected:
    @pytest.mark.parametrize("method,path,kw", [
        ("post", "/admin/accurate/test", {}),
        ("get", "/admin/accurate/warehouses", {}),
        ("get", "/admin/accurate/items", {}),
        ("put", "/admin/accurate/invoice-settings", {"json": {"customer_no": "C-X"}}),
        ("put", "/admin/accurate/warehouse", {"json": {"warehouse": "X"}}),
    ])
    def test_endpoints_400(self, admin, method, path, kw):
        r = getattr(requests, method)(f"{API}{path}", params={"store_id": "pgs-jember"}, headers=admin, timeout=20, **kw)
        assert r.status_code == 400, r.text
        assert "belum terhubung" in r.json()["detail"]
        assert DB.settings.find_one({"key": "accurate", "store_id": "pgs-jember"}) is None
        assert _official_unchanged()

    def test_sync_preview_400(self, admin):
        r = requests.post(f"{API}/admin/accurate/sync/preview", json={"store_id": "pgs-jember", "prices": True, "stocks": True}, headers=admin, timeout=20)
        assert r.status_code == 400 and "belum terhubung" in r.json()["detail"]


# ---------------- branch with its own (mock) Accurate account
@pytest.fixture(scope="class")
def jombang_mock():
    try:
        requests.get(f"{MOCK}/accurate/api/_invoices", timeout=3)
    except requests.RequestException:
        pytest.skip("mock Accurate not running on 9911")
    assert DB.settings.find_one({"key": "accurate", "store_id": "pgs-jombang"}) is None
    DB.settings.insert_one({"key": "accurate", "store_id": "pgs-jombang", "api_token": FER.encrypt(b"TEST_jbg_token_0001").decode(),
                            "signature_secret": FER.encrypt(b"TEST_jbg_secret_0002").decode(), "token_hint": "••••0001", "secret_hint": "••••0002",
                            "host": MOCK, "last_test_ok": True, "last_test_message": "Terhubung ke TEST", "warehouse": "GUDANG JOMBANG", "customer_no": "C-JBG"})
    yield
    DB.settings.delete_one({"key": "accurate", "store_id": "pgs-jombang"})


@pytest.mark.usefixtures("jombang_mock")
class TestBranchOwnAccount:
    def test_state_connected(self, admin):
        st = {x["store_id"]: x for x in requests.get(f"{API}/admin/accurate/stores", headers=admin, timeout=20).json()["items"]}
        assert st["pgs-jombang"]["state"] == "connected" and st["pgs-jember"]["state"] == "not_connected"

    def test_items_preview_from_own_host(self, admin):
        r = requests.get(f"{API}/admin/accurate/items", params={"store_id": "pgs-jombang", "warehouse": "GUDANG JOMBANG"}, headers=admin, timeout=20)
        assert r.status_code == 200, r.text
        it = {i["no"]: i for i in r.json()["items"]}
        assert it["SGCTK7CKGD"]["stock"] == 3 and it["SGCTK7CKGD"]["pgs_product_id"] == "pgs-9957"

    def test_sync_preview_branch_rows(self, admin):
        before_p = DB.products.find_one({"product_id": "pgs-9957"}, {"_id": 0, "price": 1, "stock": 1})
        before_s = DB.store_stock.find_one({"store_id": "pgs-jombang", "product_id": "pgs-9957"}, {"_id": 0, "price": 1, "stock": 1})
        r = requests.post(f"{API}/admin/accurate/sync/preview", json={"store_id": "pgs-jombang", "prices": True, "stocks": True}, headers=admin, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        CREATED_PREVIEWS.append(d["preview_id"])
        assert d["store_id"] == "pgs-jombang" and d["changes"]
        assert all(c["store_id"] == "pgs-jombang" for c in d["changes"]), d["changes"]
        price = next(c for c in d["changes"] if c["field"] == "price")
        stock = next(c for c in d["changes"] if c["field"] == "stock")
        assert price["before"] == (before_s or {}).get("price", before_p["price"]) and price["after"] == 920000
        assert stock["before"] == (before_s or {}).get("stock", 0) and stock["after"] == 3 and stock["warehouse"] == "GUDANG JOMBANG"
        assert d["counts"]["new"] == 0
        # preview only: nothing saved
        assert DB.products.find_one({"product_id": "pgs-9957"}, {"_id": 0, "price": 1, "stock": 1}) == before_p
        assert DB.store_stock.find_one({"store_id": "pgs-jombang", "product_id": "pgs-9957"}, {"_id": 0, "price": 1, "stock": 1}) == before_s

    def test_new_products_rejected_for_branch(self, admin):
        r = requests.post(f"{API}/admin/accurate/sync/preview", json={"store_id": "pgs-jombang", "prices": False, "stocks": False, "new_products": True},
                          headers=admin, timeout=20)
        assert r.status_code == 400 and "katalog bersama" in r.json()["detail"]

    def test_invoice_preview_uses_store_settings(self, admin):
        oid = _mk_order("pgs-jombang", "Mitra PGS Jombang")
        pv = requests.get(f"{API}/admin/accurate/invoice/{oid}", headers=admin, timeout=20).json()
        assert pv["customer_no"] == "C-JBG" and pv["problems"] == [], pv
        assert pv["lines"][0]["warehouse"] == "GUDANG JOMBANG" and pv["lines"][0]["item_no"] == "SGCS32"
        oo = _mk_order("pgs-official", "PGS Sidoarjo")
        po = requests.get(f"{API}/admin/accurate/invoice/{oo}", headers=admin, timeout=20).json()
        assert po["customer_no"] == OFFICIAL_SNAPSHOT.get("customer_no", "") and all(l["warehouse"] != "GUDANG JOMBANG" for l in po["lines"])
        if not OFFICIAL_SNAPSHOT.get("last_test_ok"):
            assert any("Uji Koneksi" in p for p in po["problems"]), po["problems"]
        if not OFFICIAL_SNAPSHOT.get("warehouse"):
            assert any("gudang" in p.lower() for p in po["problems"]), po["problems"]
        oj = _mk_order("pgs-jember", "Mitra PGS Jember")
        pj = requests.get(f"{API}/admin/accurate/invoice/{oj}", headers=admin, timeout=20).json()
        assert any("belum terhubung" in p for p in pj["problems"]), pj["problems"]

    def test_invoice_send_goes_to_own_mock_account(self, admin):
        oid = _mk_order("pgs-jombang", "Mitra PGS Jombang")
        r = requests.post(f"{API}/admin/accurate/invoice/{oid}", json={"confirm": True}, headers=admin, timeout=30)
        assert r.status_code == 200, r.text
        inv = [i for i in requests.get(f"{MOCK}/accurate/api/_invoices", timeout=5).json() if i.get("number") == oid]
        assert inv and inv[0]["customerNo"] == "C-JBG" and inv[0]["detailItem[0].warehouseName"] == "GUDANG JOMBANG"

    def test_orders_list_per_store(self, admin):
        j = requests.get(f"{API}/admin/accurate/orders", params={"store_id": "pgs-jombang"}, headers=admin, timeout=20).json()["items"]
        assert all(o["store_id"] == "pgs-jombang" for o in j)

    def test_official_doc_untouched(self):
        assert _official_unchanged()
