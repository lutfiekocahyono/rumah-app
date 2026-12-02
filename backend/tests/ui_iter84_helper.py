# Helper for iter84 UI: `create` = TEMPORARY Toko Satu (st_c789b1a7c3) Accurate settings -> mock host 9912 + TEST product + TEST order with failed SO.
# `clean` removes only those docs (by exact ids). Never touches pgs-official.
import os
import sys
from datetime import datetime, timezone

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/backend/.env")
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
F = Fernet(os.environ["KEY_ENCRYPTION_SECRET"].encode())
S1 = "st_c789b1a7c3"
Q = {"key": "accurate", "store_id": S1}
PID, OID = "TEST-p84-ui0001", "TEST-SO84-UI0001"
now = datetime.now(timezone.utc)

if sys.argv[1] == "create":
    assert DB.settings.find_one(Q) is None, "Toko Satu already has Accurate settings - refusing"
    DB.settings.insert_one({**Q, "api_token": F.encrypt(b"TEST_ts_token_8401").decode(), "signature_secret": F.encrypt(b"TEST_ts_secret_8402").decode(),
                            "token_hint": "••••8401", "secret_hint": "••••8402", "host": "http://127.0.0.1:9912", "last_test_ok": True, "last_test_at": now,
                            "last_test_message": "Terhubung ke TEST MOCK", "database_name": "TEST MOCK", "warehouse": "GUDANG SIDOARJO", "customer_no": "C-TEST84",
                            "app_name": "TEST App Toko Satu"})
    DB.products.insert_one({"product_id": PID, "name": "TEST_Produk84 UI", "sku": "SGCTK7CKGD", "price": 10000, "stock": 0, "status": "inactive",
                            "store_id": S1, "store_name": "Toko Satu", "category": "TEST", "image": "", "created_at": now})
    DB.orders.insert_one({"order_id": OID, "user_id": "TEST_u84", "owner": "user:TEST_u84", "email": "test84@example.com",
                          "items": [{"product_id": PID, "name": "TEST_Produk84 UI", "price": 10000, "quantity": 2, "image": ""}],
                          "subtotal": 20000, "shipping_cost": 0, "discount": 0, "voucher_code": None, "total": 20000,
                          "shipping": {"full_name": "TEST_Buyer84 UI", "phone": "081200000084"}, "store_id": S1, "store_name": "Toko Satu",
                          "courier": {"code": "pickup", "name": "Ambil di toko", "cost": 0}, "tracking_number": "", "status_history": [],
                          "payment_method": "cod", "customer_type": "langsung", "status": "cod", "created_at": now,
                          "accurate_sales_order": {"status": "failed", "error": "Isi Kode Pelanggan Accurate di pengaturan faktur toko ini", "at": now, "by": "auto-accurate"}})
    print("created")
else:
    d = DB.settings.find_one(Q, {"host": 1})
    if d and d.get("host") in ("http://127.0.0.1:9912", ""):
        DB.settings.delete_one(Q)
    DB.products.delete_one({"product_id": PID})
    DB.orders.delete_one({"order_id": OID})
    print("cleaned")
