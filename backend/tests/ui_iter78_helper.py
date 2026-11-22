# Helper for iter78 UI: `create` = TEST store via POST /api/admin/stores; `clean` removes it (by id) + its admin user/logs; always restores pgs-jombang active.
import json
import os
import sys
import uuid
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
API = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/") + "/api"
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
STATE = "/tmp/ui_iter78.json"
cmd = sys.argv[1]
if cmd == "create":
    t = requests.post(f"{API}/auth/login", json={"email": "admin@pgs.id", "password": "Admin1234!"}).json()["token"]
    s = uuid.uuid4().hex[:5]
    p = {"name": f"TEST UI Hapus {s}", "city": "Mojokerto", "admin_name": "TEST Admin", "admin_email": f"test_ui78_{s}@example.com",
         "admin_password": "TestPass123"}
    r = requests.post(f"{API}/admin/stores", json=p, headers={"Authorization": f"Bearer {t}"})
    st = r.json()
    uid = DB.stores.find_one({"store_id": st["store_id"]})["owner_id"]
    json.dump({"sid": st["store_id"], "name": p["name"], "uid": uid}, open(STATE, "w"))
    print(json.dumps({"sid": st["store_id"], "name": p["name"], "uid": uid}))
elif cmd == "clean":
    s = json.load(open(STATE))
    DB.stores.delete_one({"store_id": s["sid"]})
    DB.users.delete_one({"user_id": s["uid"], "role": "store_admin"})
    DB.activity_logs.delete_many({"detail": {"$regex": f"toko '{s['name']}'"}})
    DB.stores.update_one({"store_id": "pgs-jombang"}, {"$set": {"status": "active"}})
    print("cleaned", s, "jombang:", DB.stores.find_one({"store_id": "pgs-jombang"})["status"])
