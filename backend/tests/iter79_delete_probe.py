# Iter79 probe: what happens to a buyer cart / price_history when a newly opened branch is deleted
import os
import uuid
import requests
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
API = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/") + "/api"
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
A = {"Authorization": "Bearer " + requests.post(f"{API}/auth/login", json={"email": "admin@pgs.id", "password": "Admin1234!"}).json()["token"]}
s = uuid.uuid4().hex[:5]
name = f"TEST Probe Cabang {s}"
r = requests.post(f"{API}/admin/stores", json={"name": name, "city": f"Probe {s}", "admin_name": "TEST Adm", "admin_email": f"test_p79_{s}@example.com",
                                             "admin_password": "TestPass123", "branch": True}, headers=A).json()
print(r); sid = r["store_id"]
print("created", sid)
p = requests.post(f"{API}/admin/branch-copy/preview", json={"rules": [{"store_id": sid, "price_add": 5000}]}, headers=A).json()
print("apply", requests.post(f"{API}/admin/branch-copy/{p['preview_id']}/apply", json={"confirm_down": True}, headers=A).status_code)
g = f"TEST_guest_{s}"
c = requests.post(f"{API}/cart/items", json={"product_id": "pgs-51964", "quantity": 1}, headers={"X-Store-Id": sid, "X-Guest-Id": g}).json()
print("cart before", [(i["product_id"], i.get("store_id"), i.get("price"), i.get("store_name")) for i in c["items"]])
d = requests.delete(f"{API}/admin/stores/{sid}", params={"confirm": name}, headers=A)
print("delete", d.status_code, d.json())
c = requests.get(f"{API}/cart", headers={"X-Store-Id": sid, "X-Guest-Id": g})
print("cart after", c.status_code, [(i["product_id"], i.get("store_id"), i.get("price"), i.get("store_name"), i.get("stock")) for i in c.json().get("items", [])])
c2 = requests.get(f"{API}/cart", headers={"X-Guest-Id": g})
print("cart after (no hdr)", [(i["product_id"], i.get("store_id"), i.get("price"), i.get("store_name")) for i in c2.json().get("items", [])])
print("leftover store_stock", DB.store_stock.count_documents({"store_id": sid}), "price_history", DB.price_history.count_documents({"store_id": sid}),
      "branch_copy docs", DB.branch_copy.count_documents({"rules.store_id": sid}))
pr = requests.get(f"{API}/products/pgs-51964", headers={"X-Store-Id": sid})
print("detail w/ deleted branch hdr", pr.status_code, pr.json().get("price"))
# cleanup our own data
DB.carts.delete_many({"owner": {"$regex": g}})
DB.price_history.delete_many({"store_id": sid})
DB.branch_copy.delete_many({"rules.store_id": sid})
DB.activity_logs.delete_many({"detail": {"$regex": name}})
print("cleaned")
