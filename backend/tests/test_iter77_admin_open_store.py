# Iter77: Super Admin-only store opening (POST /api/admin/stores), buyer POST /api/stores blocked, removed verify endpoints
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

CREDS = {
    "admin": ("admin@pgs.id", "Admin1234!"),
    "demo": ("demo@pgs.id", "Demo1234!"),
    "jombang": ("jombang@pgs.id", "Jombang123!"),
    "jember": ("jember@pgs.id", "Jember123!"),
}
CREATED = {"stores": [], "users": [], "names": []}


def login(email, pw):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=20)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def tok():
    return {k: login(*v) for k, v in CREDS.items()}


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    for sid in CREATED["stores"]:
        db.stores.delete_one({"store_id": sid})
    for uid in CREATED["users"]:
        db.users.delete_one({"user_id": uid, "role": "store_admin"})
        db.activity_logs.delete_many({"user_id": uid})
    for name in CREATED["names"]:
        db.activity_logs.delete_many({"detail": {"$regex": f"^Membuka toko '{name}'"}})


def payload(**kw):
    s = uuid.uuid4().hex[:6]
    p = {"name": f"TEST Toko {s}", "city": "Mojokerto", "address": "Jl. Test 1", "phone": "081234567890",
         "pickup_hours": "Senin-Sabtu 08.00-16.00", "admin_name": "TEST Admin", "admin_email": f"test_{s}@example.com",
         "admin_password": "TestPass123"}
    p.update(kw)
    return p


class TestBuyerOpenStoreBlocked:
    def test_post_stores_buyer_403(self, tok):
        r = requests.post(f"{API}/stores", json={"name": "TEST Buyer Store", "city": "Sidoarjo"}, headers=tok["demo"])
        assert r.status_code == 403
        assert r.json()["detail"] == "Pembukaan toko baru hanya dilakukan oleh Super Admin"

    def test_post_stores_admin_403(self, tok):
        r = requests.post(f"{API}/stores", json={"name": "TEST Adm Store", "city": "Sidoarjo"}, headers=tok["admin"])
        assert r.status_code == 403
        assert "Super Admin" in r.json()["detail"]

    def test_post_stores_unauth(self):
        r = requests.post(f"{API}/stores", json={"name": "TEST X Store", "city": "Sidoarjo"})
        assert r.status_code in (401, 403)


class TestAdminOpenStore:
    def test_buyer_forbidden(self, tok):
        r = requests.post(f"{API}/admin/stores", json=payload(), headers=tok["demo"])
        assert r.status_code == 403

    def test_branch_admin_forbidden(self, tok):
        r = requests.post(f"{API}/admin/stores", json=payload(), headers=tok["jombang"])
        assert r.status_code == 403

    def test_short_password_422(self, tok):
        r = requests.post(f"{API}/admin/stores", json=payload(admin_password="short"), headers=tok["admin"])
        assert r.status_code == 422

    def test_bad_email_422(self, tok):
        r = requests.post(f"{API}/admin/stores", json=payload(admin_email="notanemail"), headers=tok["admin"])
        assert r.status_code == 422

    def test_create_login_and_me_store(self, tok):
        p = payload()
        r = requests.post(f"{API}/admin/stores", json=p, headers=tok["admin"])
        assert r.status_code == 200, r.text
        d = r.json()
        CREATED["stores"].append(d["store_id"])
        CREATED["users"].append(d["owner_id"])
        CREATED["names"].append(d["name"])
        assert d["status"] == "active"
        assert d["name"] == p["name"] and d["city"] == "Mojokerto"
        assert d["owner_email"] == p["admin_email"]
        assert d["official"] is False
        assert "_id" not in d
        # public store page shows it active
        pub = requests.get(f"{API}/stores/{d['store_id']}")
        assert pub.status_code == 200 and pub.json()["name"] == p["name"]
        # new admin logs in
        lr = requests.post(f"{API}/auth/login", json={"email": p["admin_email"], "password": p["admin_password"]})
        assert lr.status_code == 200, lr.text
        assert lr.json()["user"]["role"] == "store_admin"
        h = {"Authorization": f"Bearer {lr.json()['token']}"}
        me = requests.get(f"{API}/me/store", headers=h)
        assert me.status_code == 200 and me.json()["store_id"] == d["store_id"]
        assert me.json()["status"] == "active"
        # seller endpoints accessible
        assert requests.get(f"{API}/seller/report", headers=h).status_code == 200
        assert requests.get(f"{API}/seller/orders", headers=h).status_code == 200
        TestAdminOpenStore.created = p

    def test_duplicate_name_400(self, tok):
        p0 = getattr(TestAdminOpenStore, "created", None)
        if not p0:
            pytest.skip("create failed")
        r = requests.post(f"{API}/admin/stores", json=payload(name=p0["name"].upper()), headers=tok["admin"])
        assert r.status_code == 400
        assert r.json()["detail"] == "Nama toko sudah dipakai"

    def test_duplicate_email_400(self, tok):
        p0 = getattr(TestAdminOpenStore, "created", None)
        if not p0:
            pytest.skip("create failed")
        r = requests.post(f"{API}/admin/stores", json=payload(admin_email=p0["admin_email"].upper()), headers=tok["admin"])
        assert r.status_code == 400
        assert "Email admin toko sudah terdaftar" in r.json()["detail"]

    def test_existing_user_email_400(self, tok):
        r = requests.post(f"{API}/admin/stores", json=payload(admin_email="demo@pgs.id"), headers=tok["admin"])
        assert r.status_code == 400

    def test_existing_store_name_400(self, tok):
        r = requests.post(f"{API}/admin/stores", json=payload(name="Mitra PGS Jombang"), headers=tok["admin"])
        assert r.status_code == 400


class TestRemovedEndpoints:
    def test_get_admin_stores_removed(self, tok):
        r = requests.get(f"{API}/admin/stores", headers=tok["admin"])
        assert r.status_code in (404, 405)

    def test_put_admin_store_status_removed(self, tok):
        r = requests.put(f"{API}/admin/stores/pgs-jombang/status", json={"status": "suspended"}, headers=tok["admin"])
        assert r.status_code in (404, 405)
        # ensure jombang still active
        assert requests.get(f"{API}/stores/pgs-jombang").status_code == 200


class TestBranchAdminRegression:
    def test_jombang_me_store(self, tok):
        r = requests.get(f"{API}/me/store", headers=tok["jombang"])
        assert r.status_code == 200 and r.json()["store_id"] == "pgs-jombang" and r.json()["status"] == "active"

    def test_jember_me_store(self, tok):
        r = requests.get(f"{API}/me/store", headers=tok["jember"])
        assert r.status_code == 200 and r.json()["store_id"] == "pgs-jember"

    def test_buyer_me_store_null(self, tok):
        r = requests.get(f"{API}/me/store", headers=tok["demo"])
        assert r.status_code == 200 and r.json() is None
