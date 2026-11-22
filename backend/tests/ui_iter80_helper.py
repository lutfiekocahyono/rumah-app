# Helper for iter80 UI (Biteship): `create` = TEST buyers (A: pinned address + cart + saldo, B: no address + cart); `clean` removes them, their orders (stock given back), wallets, logs.
import asyncio
import json
import os
import sys
import uuid

import requests
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
sys.path.insert(0, "/app/backend")
API = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/") + "/api"
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
STATE = "/tmp/ui_iter80.json"


def user(pin: bool, saldo: int = 0) -> dict:
    email = f"test_ui80_{uuid.uuid4().hex[:6]}@example.com"
    d = requests.post(f"{API}/auth/register", json={"email": email, "password": "Test1234!", "name": "TEST UI80"}).json()
    h = {"Authorization": f"Bearer {d['token']}"}
    if pin:
        r = requests.post(f"{API}/me/addresses", headers=h, json={"label": "Rumah", "recipient": "TEST UI80", "phone": "081234567890",
                          "address": "Jl. Uji Coba No 1 Sidoarjo", "city": "Sidoarjo", "postal_code": "61211", "lat": -7.4478, "lng": 112.7183, "is_default": True})
        assert r.status_code in (200, 201), r.text
    requests.post(f"{API}/cart/items", headers={**h, "X-Store-Id": "pgs-official"}, json={"product_id": "pgs-9955", "quantity": 1}).raise_for_status()
    if saldo:
        async def go():
            from motor.motor_asyncio import AsyncIOMotorClient
            import support
            await support.credit(AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]], d["user"]["user_id"], saldo, "topup", "test", "uji")
        asyncio.run(go())
    return {"email": email, "token": d["token"], "uid": d["user"]["user_id"]}


if sys.argv[1] == "create":
    s = {"a": user(True, 5_000_000), "b": user(False)}
    json.dump(s, open(STATE, "w"))
    print(json.dumps(s))
elif sys.argv[1] == "clean":
    s = json.load(open(STATE))
    for u in s.values():
        uid = u["uid"]
        for o in DB.orders.find({"user_id": uid}):
            for i in o["items"]:
                DB.products.update_one({"product_id": i["product_id"], "stock": {"$lt": 9999}}, {"$inc": {"stock": i["quantity"]}})
            DB.orders.delete_one({"_id": o["_id"]})
        for c in ("addresses", "wallets", "wallet_tx", "notifications", "activity_logs", "activity"):
            DB[c].delete_many({"user_id": uid})
        DB.carts.delete_many({"owner": f"user:{uid}"})
        DB.users.delete_one({"user_id": uid, "email": {"$regex": "^test_ui80_"}})
    print("cleaned", DB.products.find_one({"product_id": "pgs-9955"}, {"stock": 1, "_id": 0}))
