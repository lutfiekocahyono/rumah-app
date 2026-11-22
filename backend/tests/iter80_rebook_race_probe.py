# Probe (iter80): concurrent POST /api/orders/{id}/shipment/book on a paid, not-yet-booked Biteship order -> must book once only.
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv
from pymongo import MongoClient

sys.path.insert(0, os.path.dirname(__file__))
from test_iter80_biteship import API, MDB, new_user, rates, checkout, credit, login, CREATED_USERS  # noqa: E402

h, uid, aid = new_user()
credit(uid, 5_000_000)
gj = next(o for o in rates(h, aid) if o["code"] == "bs:gojek:instant")
oid = checkout(h, aid, "bs:gojek:instant", gj["cost"]).json()["order_id"]
time.sleep(3)
MDB.orders.update_one({"order_id": oid}, {"$set": {"status": "paid"}, "$unset": {"biteship": "", "biteship_lock": "", "tracking_number": ""}})
adm = login("admin@pgs.id", "Admin1234!")
with ThreadPoolExecutor(10) as ex:
    res = list(ex.map(lambda _: requests.post(f"{API}/orders/{oid}/shipment/book", headers=adm), range(10)))
codes = [r.status_code for r in res]
ids = {r.json().get("tracking_id") for r in res if r.status_code == 200 and r.json()}
o = MDB.orders.find_one({"order_id": oid})
booked_notes = sum(1 for s in o["status_history"] if "dipesan otomatis" in (s.get("note") or ""))
print("status codes:", codes)
print("distinct bookings returned:", len(ids), ids)
print("'dipesan otomatis' history entries:", booked_notes, "(1 = first auto-booking before reset)")
# cleanup
for i in o["items"]:
    MDB.products.update_one({"product_id": i["product_id"], "stock": {"$lt": 9999}}, {"$inc": {"stock": i["quantity"]}})
MDB.orders.delete_one({"order_id": oid})
for c in ("addresses", "wallets", "wallet_tx", "notifications", "activity_logs", "activity"):
    MDB[c].delete_many({"user_id": uid})
MDB.carts.delete_many({"owner": f"user:{uid}"})
MDB.users.delete_one({"user_id": uid, "email": {"$regex": "^test_bs_"}})
print("cleaned")
