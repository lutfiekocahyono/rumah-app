# Helper for iter81 UI: `create` = TEST buyers A (pinned address + saldo, empty cart) and B (2 manufactured orders: paid-not-booked, cancelled-not-booked); `clean` removes only them.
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
STATE = "/tmp/ui_iter81.json"
ADDR = {"label": "Rumah", "recipient": "TEST UI81", "phone": "081234567890", "address": "Jl. Uji Coba No 1 Sidoarjo",
        "city": "Sidoarjo", "postal_code": "61211", "lat": -7.4478, "lng": 112.7183, "is_default": True}


def user(saldo: int) -> dict:
    email = f"test_ui81_{uuid.uuid4().hex[:6]}@example.com"
    d = requests.post(f"{API}/auth/register", json={"email": email, "password": "Test1234!", "name": "TEST UI81"}).json()
    h = {"Authorization": f"Bearer {d['token']}"}
    requests.post(f"{API}/me/addresses", headers=h, json=ADDR).raise_for_status()

    async def go():
        from motor.motor_asyncio import AsyncIOMotorClient
        import support
        await support.credit(AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]], d["user"]["user_id"], saldo, "topup", "test", "uji")
    asyncio.run(go())
    return {"email": email, "token": d["token"], "uid": d["user"]["user_id"], "h": h}


def order(u: dict) -> str:
    h = u["h"]
    requests.post(f"{API}/cart/items", headers={**h, "X-Store-Id": "pgs-official"}, json={"product_id": "pgs-9955", "quantity": 1}).raise_for_status()
    aid = requests.get(f"{API}/me/addresses", headers=h).json()[0]["address_id"]
    opt = next(o for o in requests.post(f"{API}/shipping/rates", headers=h, json={"store_id": "pgs-official", "address_id": aid}).json() if o["code"] == "bs:jne:reg")
    r = requests.post(f"{API}/checkout", headers=h, json={"full_name": "TEST UI81", "phone": "081234567890", "address": ADDR["address"], "city": "Sidoarjo",
                      "payment_method": "saldo", "store_id": "pgs-official", "courier": "bs:jne:reg", "address_id": aid, "expected_shipping_cost": opt["cost"]})
    r.raise_for_status()
    oid = r.json()["order_id"]
    DB.orders.update_one({"order_id": oid}, {"$set": {"status": "paid"}, "$unset": {"biteship": "", "biteship_lock": "", "tracking_number": ""}})
    return oid


if sys.argv[1] == "create":
    a, b = user(5_000_000), user(5_000_000)
    paid, canc = order(b), order(b)
    adm = requests.post(f"{API}/auth/login", json={"email": "admin@pgs.id", "password": "Admin1234!"}).json()["token"]
    requests.put(f"{API}/admin/orders/{canc}/status", headers={"Authorization": f"Bearer {adm}"}, json={"status": "cancelled"}).raise_for_status()
    s = {"a": a, "b": b, "paid": paid, "canc": canc}
    json.dump(s, open(STATE, "w"))
    print(json.dumps(s))
elif sys.argv[1] == "clean":
    s = json.load(open(STATE))
    for u in (s["a"], s["b"]):
        uid = u["uid"]
        for o in DB.orders.find({"user_id": uid}):
            if not o.get("restocked"):
                for i in o["items"]:
                    DB.products.update_one({"product_id": i["product_id"], "stock": {"$lt": 9999}}, {"$inc": {"stock": i["quantity"]}})
            DB.orders.delete_one({"_id": o["_id"]})
        for c in ("addresses", "wallets", "wallet_tx", "notifications", "activity_logs", "activity"):
            DB[c].delete_many({"user_id": uid})
        DB.carts.delete_many({"owner": f"user:{uid}"})
        DB.users.delete_one({"user_id": uid, "email": {"$regex": "^test_ui81_"}})
    print("cleaned", DB.products.find_one({"product_id": "pgs-9955"}, {"stock": 1, "_id": 0}))
