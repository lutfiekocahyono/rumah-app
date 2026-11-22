# Iter79: 'Cabang Resmi Baru' - Super Admin opens an official PGS branch (shared catalog, own prices/stock)
import os
import uuid
import pytest
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
PID = "pgs-51964"
BR = "pgs-mojokerto"
CREATED = {"stores": [], "users": []}
STATE = {}


def hdr(email, pw):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=20)
    if r.status_code != 200:
        pytest.skip(f"login failed {email}: {r.status_code}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def admin():
    return hdr("admin@pgs.id", "Admin1234!")


@pytest.fixture(scope="module")
def uji():
    return hdr("ujicabang@pgs.id", "Ujicabang123!")


@pytest.fixture(scope="module", autouse=True)
def cleanup(admin):
    yield
    for sid, name in CREATED["stores"]:
        requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": name}, headers=admin, timeout=30)
    g = STATE.get("guest")
    if g:
        DB.carts.delete_one({"owner": f"guest:{g}"})
        DB.carts.delete_one({"owner": g})


def official_ids():
    return [s["store_id"] for s in requests.get(f"{API}/official-stores", timeout=20).json()]


def avail_ids():
    r = requests.get(f"{API}/products/{PID}/availability", timeout=20).json()
    rows = r if isinstance(r, list) else (r.get("stores") or [])
    return [x.get("store_id") for x in rows]


# ---- existing test branch visible everywhere ----
class TestVisibility:
    def test_official_includes_branch(self):
        assert BR in official_ids()

    def test_availability_includes_branch(self):
        assert BR in avail_ids()

    def test_admin_stores_flags(self, admin):
        rows = {s["store_id"]: s for s in requests.get(f"{API}/admin/stores", headers=admin, timeout=20).json()}
        assert rows[BR]["official"] is True and rows[BR]["deletable"] is True and rows[BR]["locked"] is False
        for sid in ("pgs-official", "pgs-jombang", "pgs-jember"):
            assert rows[sid]["deletable"] is False


# ---- branch admin: Harga Cabang for own branch ----
class TestBranchAdmin:
    def test_list_own(self, uji):
        r = requests.get(f"{API}/branch-prices", headers=uji, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["store_id"] == BR and d["store_name"] == "TEST Cabang Mojokerto" and len(d["items"]) > 0

    def test_other_branch_forbidden(self, uji):
        r = requests.get(f"{API}/branch-prices", params={"store_id": "pgs-jombang"}, headers=uji, timeout=20)
        assert r.status_code == 403

    def test_set_price(self, uji):
        r = requests.put(f"{API}/branch-prices/{PID}", json={"price": 161000}, headers=uji, timeout=20)
        assert r.status_code == 200, r.text
        row = DB.store_stock.find_one({"store_id": BR, "product_id": PID})
        assert row and row["price"] == 161000 and row.get("manual_price_at")


# ---- Super Admin: Salin Harga ke Cabang for the new branch ----
class TestBranchCopy:
    def test_preview_jombang_jember_only(self, admin):
        r = requests.post(f"{API}/admin/branch-copy/preview", json={"rules": [
            {"store_id": "pgs-jombang", "price_add": 2000, "stock_sub": 3}, {"store_id": "pgs-jember", "price_add": 1000, "stock_sub": 5}]},
            headers=admin, timeout=120)
        assert r.status_code == 200, r.text
        assert [b["store_id"] for b in r.json()["branches"]] == ["pgs-jombang", "pgs-jember"]

    def test_preview_apply_new_branch(self, admin):
        r = requests.post(f"{API}/admin/branch-copy/preview", json={"rules": [{"store_id": BR}]}, headers=admin, timeout=120)
        assert r.status_code == 200, r.text
        b = r.json()["branches"][0]
        assert b["store_id"] == BR and b["store_name"] == "TEST Cabang Mojokerto" and b["total"] > 1000
        assert b["protected"] >= 1  # manual price from TestBranchAdmin is kept
        a = requests.post(f"{API}/admin/branch-copy/{r.json()['preview_id']}/apply", json={"confirm_down": True}, headers=admin, timeout=180)
        assert a.status_code == 200, a.text
        assert a.json()["branches"][0]["updated"] > 1000
        assert DB.store_stock.count_documents({"store_id": BR, "price": {"$gt": 0}}) > 1000
        assert DB.store_stock.find_one({"store_id": BR, "product_id": PID})["price"] == 161000  # manual kept

    def test_non_branch_rejected(self, admin):
        r = requests.post(f"{API}/admin/branch-copy/preview", json={"rules": [{"store_id": "pgs-official"}]}, headers=admin, timeout=30)
        assert r.status_code == 400


# ---- buyer catalog / detail / cart with the branch ----
class TestBuyer:
    def test_shop_page_branch_prices(self):
        r = requests.get(f"{API}/products", params={"branch": BR, "limit": 40}, headers={"X-Store-Id": BR, "X-Shop-Page": "1"}, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        items = d if isinstance(d, list) else d.get("items", d.get("products", []))
        assert len(items) > 0
        ids = [p["product_id"] for p in items]
        rows = {x["product_id"]: x for x in DB.store_stock.find({"store_id": BR, "product_id": {"$in": ids}})}
        missing = [i for i in ids if not (rows.get(i) or {}).get("price")]
        assert not missing, f"products without branch price on shop page: {missing[:5]}"
        bad = [p["product_id"] for p in items if p["price"] != rows[p["product_id"]]["price"]]
        assert not bad, f"price != branch price: {bad[:5]}"

    def test_detail_uses_branch_price(self):
        r = requests.get(f"{API}/products/{PID}", headers={"X-Store-Id": BR}, timeout=20)
        assert r.status_code == 200 and r.json()["price"] == 161000, r.text[:300]

    def test_catalog_branch_price(self):
        r = requests.get(f"{API}/products", params={"q": "WRC-1212", "limit": 10}, headers={"X-Store-Id": BR}, timeout=30)
        d = r.json()
        items = d if isinstance(d, list) else d.get("items", d.get("products", []))
        hit = [p for p in items if p["product_id"] == PID]
        assert hit and hit[0]["price"] == 161000

    def test_cart_add(self):
        g = f"TEST_guest_{uuid.uuid4().hex[:8]}"
        STATE["guest"] = g
        r = requests.post(f"{API}/cart/items", json={"product_id": PID, "quantity": 1}, headers={"X-Store-Id": BR, "X-Guest-Id": g}, timeout=20)
        assert r.status_code == 200, r.text
        it = [i for i in r.json()["items"] if i["product_id"] == PID][0]
        assert it.get("store_id") == BR
        assert (it.get("price") or it.get("product", {}).get("price")) == 161000, it


# ---- Daftar Toko: suspend / reactivate the branch ----
class TestStatus:
    def test_suspend_hides(self, admin):
        r = requests.put(f"{API}/admin/stores/{BR}/status", json={"status": "suspended"}, headers=admin, timeout=20)
        assert r.status_code == 200, r.text
        try:
            assert BR not in official_ids()
            assert BR not in avail_ids()
        finally:
            r = requests.put(f"{API}/admin/stores/{BR}/status", json={"status": "active"}, headers=admin, timeout=20)
            assert r.status_code == 200
        assert BR in official_ids() and BR in avail_ids()

    def test_seeded_not_deletable(self, admin):
        for sid, n in (("pgs-official", "PGS Sidoarjo"), ("pgs-jombang", "Mitra PGS Jombang"), ("pgs-jember", "Mitra PGS Jember")):
            assert requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": n}, headers=admin, timeout=20).status_code == 400


# ---- create another branch (toggle ON) and a normal store (toggle OFF) ----
class TestCreate:
    def test_create_branch_and_delete(self, admin):
        s = uuid.uuid4().hex[:5]
        name = f"TEST Cabang Kediri {s}"
        r = requests.post(f"{API}/admin/stores", json={"name": name, "city": f"Kediri {s}", "admin_name": "TEST Adm", "admin_email": f"test_br79_{s}@example.com",
                                                     "admin_password": "TestPass123", "branch": True}, headers=admin, timeout=20)
        assert r.status_code == 200, r.text
        sid = r.json()["store_id"]
        CREATED["stores"].append((sid, name))
        assert sid == f"pgs-kediri-{s}" and r.json()["official"] is True
        assert sid in official_ids() and sid in avail_ids()
        p = requests.post(f"{API}/admin/branch-copy/preview", json={"rules": [{"store_id": sid}]}, headers=admin, timeout=120)
        assert p.status_code == 200, p.text
        # new branch admin can read its own branch prices
        t = hdr(f"test_br79_{s}@example.com", "TestPass123")
        assert requests.get(f"{API}/branch-prices", headers=t, timeout=30).json()["store_id"] == sid
        d = requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": name}, headers=admin, timeout=30)
        assert d.status_code == 200, d.text
        CREATED["stores"].remove((sid, name))
        assert sid not in official_ids() and sid not in avail_ids()
        assert requests.post(f"{API}/admin/branch-copy/preview", json={"rules": [{"store_id": sid}]}, headers=admin, timeout=30).status_code == 400

    def test_duplicate_city_suffix(self, admin):
        s = uuid.uuid4().hex[:5]
        name = f"TEST Cabang Mojo2 {s}"
        r = requests.post(f"{API}/admin/stores", json={"name": name, "city": "Mojokerto", "admin_name": "TEST Adm", "admin_email": f"test_br79b_{s}@example.com",
                                                     "admin_password": "TestPass123", "branch": True}, headers=admin, timeout=20)
        assert r.status_code == 200, r.text
        CREATED["stores"].append((r.json()["store_id"], name))
        assert r.json()["store_id"].startswith("pgs-mojokerto-")

    def test_create_normal_store(self, admin):
        s = uuid.uuid4().hex[:5]
        name = f"TEST Toko Biasa {s}"
        r = requests.post(f"{API}/admin/stores", json={"name": name, "city": "Surabaya", "admin_name": "TEST Adm", "admin_email": f"test_st79_{s}@example.com",
                                                     "admin_password": "TestPass123", "branch": False}, headers=admin, timeout=20)
        assert r.status_code == 200, r.text
        sid = r.json()["store_id"]
        CREATED["stores"].append((sid, name))
        assert sid.startswith("st_") and r.json()["official"] is False
        assert sid not in official_ids()
