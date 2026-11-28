# Helper for iter82 UI: `create` = TEMPORARY pgs-jombang Accurate settings doc pointing to the mock host (127.0.0.1:9911); `clean` removes only that doc.
import os
import sys

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/backend/.env")
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
F = Fernet(os.environ["KEY_ENCRYPTION_SECRET"].encode())
Q = {"key": "accurate", "store_id": "pgs-jombang"}

if sys.argv[1] == "create":
    assert DB.settings.find_one(Q) is None, "pgs-jombang already has a real Accurate doc - do not overwrite"
    DB.settings.insert_one({**Q, "api_token": F.encrypt(b"TEST_jbg_token_0001").decode(), "signature_secret": F.encrypt(b"TEST_jbg_secret_0002").decode(),
                            "token_hint": "••••0001", "secret_hint": "••••0002", "host": "http://127.0.0.1:9911", "last_test_ok": True,
                            "last_test_message": "Terhubung ke TEST MOCK", "database_name": "TEST MOCK", "warehouse": "GUDANG JOMBANG", "customer_no": "C-JBG"})
    print("created")
else:
    d = DB.settings.find_one(Q, {"token_hint": 1})
    if d and d.get("token_hint") == "••••0001":
        DB.settings.delete_one(Q)
    DB.accurate_sync.delete_many({"store_id": "pgs-jombang", "status": "preview", "options.store_id": "pgs-jombang", "by": sys.argv[2] if len(sys.argv) > 2 else "__none__"})
    print("cleaned")
