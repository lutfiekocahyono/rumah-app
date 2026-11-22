# Iter78: Super Admin 'Daftar Toko' (list / suspend / delete) + branch map coords in product availability
import os
import uuid
from datetime import datetime, timezone
import pytest
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
PID = "pgs-51964"

CREDS = {
    "admin": ("admin@pgs.id", "Admin1234!"),
    "demo": ("demo@pgs.id", "Demo1234!"),
    "jombang": ("jombang@pgs.id", "Jombang123!"),
}
CREATED = {"stores": [], "users": [], "products": [], "names": []}
START = datetime.now(timezone.utc)


def login(email, pw):
    return requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=20)


def hdr(email, pw):
    r = login(email, pw)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def tok():
    return {k: hdr(*v) for k, v in CREDS.items()}


@pytest.fixture(scope="module")
def db():
    return MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


@pytest.fixture(scope="module", autouse=True)
def cleanup(db):
    yield
    # always restore Jombang
    db.stores.update_one({"store_id": "pgs-jombang"}, {"$set": {"status": "active"}})
    db.activity_logs.delete_many({"detail": {"$regex": "^(Menonaktifkan|Mengaktifkan) toko 'Mitra PGS Jombang'$"}, "created_at": {"$gte": START}})
    for pid in CREATED["products"]:
        db.products.delete_one({"product_id": pid})
    for sid in CREATED["stores"]:
        db.stores.delete_one({"store_id": sid})
    for uid in CREATED["users"]:
        db.users.delete_one({"user_id": uid, "role": "store_admin"})
        db.activity_logs.delete_many({"user_id": uid})
    for name in CREATED["names"]:
        db.activity_logs.delete_many({"detail": {"$regex": f"toko '{name}'"}})


def new_store(tok, db):
    s = uuid.uuid4().hex[:6]
    p = {"name": f"TEST Hapus {s}", "city": "Mojokerto", "address": "Jl. Test 1", "phone": "081234567890",
         "pickup_hours": "Senin-Sabtu 08.00-16.00", "admin_name": "TEST Admin", "admin_email": f"test_del_{s}@example.com",
         "admin_password": "TestPass123"}
    r = requests.post(f"{API}/admin/stores", json=p, headers=tok["admin"])
    assert r.status_code == 200, r.text
    st = r.json()
    CREATED["stores"].append(st["store_id"])
    CREATED["names"].append(p["name"])
    uid = db.stores.find_one({"store_id": st["store_id"]})["owner_id"]
    CREATED["users"].append(uid)
    return st, p, uid


# --- GET /admin/stores ---
class TestListStores:
    def test_admin_list(self, tok):
        r = requests.get(f"{API}/admin/stores", headers=tok["admin"])
        assert r.status_code == 200, r.text
        rows = {s["store_id"]: s for s in r.json()}
        assert {"pgs-official", "pgs-jombang", "pgs-jember"} <= set(rows)
        for s in rows.values():
            for k in ("owner_name", "owner_email", "product_count", "locked", "deletable", "status", "name"):
                assert k in s, (k, s)
            assert "_id" not in s
            assert isinstance(s["product_count"], int)
        assert rows["pgs-official"]["locked"] is True
        assert all(not s["locked"] for sid, s in rows.items() if sid != "pgs-official")
        for sid in ("pgs-official", "pgs-jombang", "pgs-jember"):
            assert rows[sid]["deletable"] is False
        others = [s for sid, s in rows.items() if sid not in ("pgs-official", "pgs-jombang", "pgs-jember")]
        assert all(s["deletable"] for s in others)
        assert rows["pgs-official"]["product_count"] > 0
        # official first ordering
        ids = [s["store_id"] for s in r.json()]
        assert ids[:3] == ["pgs-official", "pgs-jombang", "pgs-jember"]

    @pytest.mark.parametrize("who", ["jombang", "demo"])
    def test_forbidden(self, tok, who):
        assert requests.get(f"{API}/admin/stores", headers=tok[who]).status_code == 403

    def test_unauth(self):
        assert requests.get(f"{API}/admin/stores").status_code in (401, 403)


# --- PUT /admin/stores/{id}/status ---
class TestStatus:
    def test_official_locked(self, tok):
        r = requests.put(f"{API}/admin/stores/pgs-official/status", json={"status": "suspended"}, headers=tok["admin"])
        assert r.status_code == 400
        assert "tidak bisa" in r.json()["detail"]

    def test_bad_status_422(self, tok):
        r = requests.put(f"{API}/admin/stores/pgs-jombang/status", json={"status": "deleted"}, headers=tok["admin"])
        assert r.status_code == 422

    def test_unknown_404(self, tok):
        r = requests.put(f"{API}/admin/stores/st_nope/status", json={"status": "active"}, headers=tok["admin"])
        assert r.status_code == 404

    def test_non_admin_403(self, tok):
        r = requests.put(f"{API}/admin/stores/pgs-jombang/status", json={"status": "suspended"}, headers=tok["jombang"])
        assert r.status_code == 403

    def test_suspend_and_restore_jombang(self, tok):
        try:
            r = requests.put(f"{API}/admin/stores/pgs-jombang/status", json={"status": "suspended"}, headers=tok["admin"])
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "suspended"
            lst = {s["store_id"]: s for s in requests.get(f"{API}/admin/stores", headers=tok["admin"]).json()}
            assert lst["pgs-jombang"]["status"] == "suspended"
            av = requests.get(f"{API}/products/{PID}/availability").json()
            assert "pgs-jombang" not in [s["store_id"] for s in av["stores"]]
            nr = requests.get(f"{API}/branches/nearest", params={"lat": -7.546, "lng": 112.233}).json()
            assert "pgs-jombang" not in [s["store_id"] for s in nr["stores"]]
            assert nr["nearest"]["store_id"] != "pgs-jombang"
        finally:
            r = requests.put(f"{API}/admin/stores/pgs-jombang/status", json={"status": "active"}, headers=tok["admin"])
        assert r.status_code == 200 and r.json()["status"] == "active"
        av = requests.get(f"{API}/products/{PID}/availability").json()
        assert "pgs-jombang" in [s["store_id"] for s in av["stores"]]
        nr = requests.get(f"{API}/branches/nearest", params={"lat": -7.546, "lng": 112.233}).json()
        assert nr["nearest"]["store_id"] == "pgs-jombang"


# --- DELETE /admin/stores/{id} ---
class TestDelete:
    @pytest.mark.parametrize("sid,name", [("pgs-official", "PGS Sidoarjo"), ("pgs-jombang", "Mitra PGS Jombang"), ("pgs-jember", "Mitra PGS Jember")])
    def test_official_not_deletable(self, tok, sid, name):
        r = requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": name}, headers=tok["admin"])
        assert r.status_code == 400

    def test_non_admin_403(self, tok):
        r = requests.delete(f"{API}/admin/stores/st_nope", params={"confirm": "x"}, headers=tok["demo"])
        assert r.status_code == 403

    def test_unknown_404(self, tok):
        r = requests.delete(f"{API}/admin/stores/st_nope", params={"confirm": "x"}, headers=tok["admin"])
        assert r.status_code == 404

    def test_full_delete_flow(self, tok, db):
        st, p, uid = new_store(tok, db)
        sid = st["store_id"]
        sh = hdr(p["admin_email"], p["admin_password"])
        # store admin adds a product
        r = requests.post(f"{API}/seller/products", headers=sh, json={"name": "TEST Produk Hapus", "category": "dapur",
                          "price": 10000, "stock": 5, "images": ["https://example.com/a.jpg"]})
        assert r.status_code == 200, r.text
        prod_id = r.json()["product_id"]
        CREATED["products"].append(prod_id)
        lst = {s["store_id"]: s for s in requests.get(f"{API}/admin/stores", headers=tok["admin"]).json()}
        assert lst[sid]["product_count"] == 1 and lst[sid]["deletable"] is True and lst[sid]["locked"] is False
        assert lst[sid]["owner_email"] == p["admin_email"]
        # wrong confirm
        r = requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": "salah"}, headers=tok["admin"])
        assert r.status_code == 400
        r = requests.delete(f"{API}/admin/stores/{sid}", headers=tok["admin"])
        assert r.status_code == 400
        assert db.stores.find_one({"store_id": sid})
        # correct confirm, case-insensitive with spaces
        r = requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": "  " + p["name"].upper() + " "}, headers=tok["admin"])
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True and body["products_deleted"] == 1 and body["owner_deleted"] is True
        assert db.stores.find_one({"store_id": sid}) is None
        assert db.products.find_one({"product_id": prod_id}) is None
        assert db.users.find_one({"user_id": uid}) is None
        assert login(p["admin_email"], p["admin_password"]).status_code in (400, 401)
        assert requests.get(f"{API}/products/{prod_id}").status_code == 404
        assert sid not in [s["store_id"] for s in requests.get(f"{API}/admin/stores", headers=tok["admin"]).json()]
        # second delete -> 404
        assert requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": p["name"]}, headers=tok["admin"]).status_code == 404

    def test_buyer_owner_kept(self, tok, db):
        # buyer-owned TEST store inserted directly (buyers can no longer open stores)
        s = uuid.uuid4().hex[:6]
        uid = f"user_test{s}"
        db.users.insert_one({"user_id": uid, "email": f"test_buyer_{s}@example.com", "name": "TEST Buyer", "role": "customer"})
        sid, name = f"st_test{s}", f"TEST Buyer Toko {s}"
        db.stores.insert_one({"store_id": sid, "owner_id": uid, "name": name, "name_lower": name.lower(), "status": "active", "city": "Sidoarjo"})
        CREATED["stores"].append(sid)
        CREATED["names"].append(name)
        try:
            r = requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": name}, headers=tok["admin"])
            assert r.status_code == 200, r.text
            assert r.json()["owner_deleted"] is False
            assert db.users.find_one({"user_id": uid}) is not None
        finally:
            db.users.delete_one({"user_id": uid})


# --- availability rows include map coords ---
class TestAvailabilityCoords:
    def test_lat_lng_pin_exact(self):
        r = requests.get(f"{API}/products/{PID}/availability")
        assert r.status_code == 200
        rows = r.json()["stores"]
        assert len(rows) == 3
        for s in rows:
            assert isinstance(s["lat"], float) and isinstance(s["lng"], float)
            assert isinstance(s["pin_exact"], bool)
            assert -9 < s["lat"] < -6 and 111 < s["lng"] < 115
