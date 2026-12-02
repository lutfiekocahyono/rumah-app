# Probe: Hermes agent key rate limit 120/min (expect 429 after 120 requests). Creates + revokes one TEST_ key.
import os
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
API = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/") + "/api"
tok = requests.post(f"{API}/auth/login", json={"email": "admin@pgs.id", "password": "Admin1234!"}).json()["token"]
ah = {"Authorization": f"Bearer {tok}"}
k = requests.post(f"{API}/admin/agent-keys", headers=ah, json={"store_id": "pgs-jember", "name": "TEST_ratelimit", "mode": "read"}).json()
h = {"Authorization": f"Bearer {k['api_key']}"}
try:
    with ThreadPoolExecutor(10) as ex:
        codes = list(ex.map(lambda _: requests.get(f"{API}/agent/v1/tools", headers=h).status_code, range(130)))
    print("200:", codes.count(200), "429:", codes.count(429), "other:", [c for c in codes if c not in (200, 429)])
finally:
    print("revoke", requests.delete(f"{API}/admin/agent-keys/{k['key_id']}", headers=ah).status_code)
