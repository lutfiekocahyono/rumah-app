# Hermes Agent API (iter83): admin key mgmt, auth/store binding, MCP JSON-RPC, REST tools, write actions, Accurate via MOCK, audit
# Requires: `python tests/accurate_mock.py 9911 &` (mock Accurate host). NEVER touches real Accurate / pgs-official settings.
import os
import uuid
from datetime import datetime, timezone

import pytest
import requests
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
STORE, PID = "pgs-jember", "pgs-9957"  # SKU SGCTK7CKGD (in mock), plain product with branch row in Jember
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
T0 = datetime.now(timezone.utc)
KEYS: list = []
ORDERS: list = []


def admin_h():
    r = requests.post(f"{API}/auth/login", json={"email": "admin@pgs.id", "password": "Admin1234!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def ah():
    return admin_h()


def mk_key(ah, mode, store=STORE):
    r = requests.post(f"{API}/admin/agent-keys", headers=ah, json={"store_id": store, "name": f"TEST_{mode}_{uuid.uuid4().hex[:4]}", "mode": mode})
    assert r.status_code == 200, r.text
    KEYS.append(r.json()["key_id"])
    return r.json()


def mk_order(status="paid"):
    oid = f"TEST-AGT-{uuid.uuid4().hex[:8].upper()}"
    now = datetime.now(timezone.utc)
    db.orders.insert_one({"order_id": oid, "user_id": "TEST_agent_user", "owner": "user:TEST_agent_user", "email": "test_agent@example.com",
                          "items": [{"product_id": PID, "name": "TEST Cetakan", "price": 916000, "quantity": 1, "image": ""}],
                          "subtotal": 916000, "shipping_cost": 0, "discount": 0, "voucher_code": None, "total": 916000,
                          "shipping": {"full_name": "TEST_Buyer Agent", "phone": "081200000083", "address": "Jl. Test 83", "city": "Jember"},
                          "store_id": STORE, "store_name": "Mitra PGS Jember", "restocked": True, "sold_counted": True,
                          "courier": {"code": "pickup", "name": "Ambil di toko", "cost": 0, "eta": "Hari ini"}, "tracking_number": "",
                          "status_history": [{"status": status, "at": now, "note": "TEST"}], "payment_method": "transfer",
                          "customer_type": "langsung", "status": status, "created_at": now, "updated_at": now})
    ORDERS.append(oid)
    return oid


@pytest.fixture(scope="module", autouse=True)
def snapshot_and_cleanup():
    row = db.store_stock.find_one({"store_id": STORE, "product_id": PID})
    prod = db.products.find_one({"product_id": PID}, {"price": 1, "original_price": 1, "restocked_at": 1, "tier_prices": 1, "stock": 1})
    assert not db.settings.find_one({"key": "accurate", "store_id": STORE}), "pgs-jember already has Accurate settings; refusing to overwrite"
    yield {"row": row, "prod": prod}
    # restore exactly
    if row:
        db.store_stock.replace_one({"_id": row["_id"]}, row)
    else:
        db.store_stock.delete_one({"store_id": STORE, "product_id": PID})
    upd = {k: prod[k] for k in ("price", "original_price", "tier_prices", "stock") if k in prod}
    unset = {} if "restocked_at" in prod else {"restocked_at": ""}
    if "restocked_at" in prod:
        upd["restocked_at"] = prod["restocked_at"]
    db.products.update_one({"_id": prod["_id"]}, {"$set": upd, **({"$unset": unset} if unset else {})})
    for oid in ORDERS:
        db.orders.delete_one({"order_id": oid})
    db.settings.delete_one({"key": "accurate", "store_id": STORE, "host": "http://127.0.0.1:9911"})
    agent_users = [f"agent:{k}" for k in KEYS]
    db.price_history.delete_many({"user_id": {"$in": agent_users}, "at": {"$gte": T0}})
    db.product_events.delete_many({"product_id": PID, "store_id": STORE, **({"at": {"$gte": T0}} if db.product_events.find_one({"at": {"$exists": True}}) else {})})
    db.accurate_sync.delete_many({"by": {"$in": agent_users}})
    db.notifications.delete_many({"user_id": "TEST_agent_user"})
    h = admin_h()
    for k in KEYS:
        requests.delete(f"{API}/admin/agent-keys/{k}", headers=h)


def mcp(key, body):
    return requests.post(f"{API}/agent/mcp", headers={"Authorization": f"Bearer {key}"}, json=body)


def call(key, name, args=None, i=1):
    r = mcp(key, {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})
    assert r.status_code == 200, r.text
    return r.json()["result"]


# ---------- key management ----------
def test_key_create_list_revoke(ah):
    k = mk_key(ah, "read")
    assert k["api_key"].startswith("pgsa_") and k["mode"] == "read" and k["store_id"] == STORE
    lst = requests.get(f"{API}/admin/agent-keys", headers=ah).json()
    me = [x for x in lst if x["key_id"] == k["key_id"]]
    assert me and "api_key" not in me[0] and "hash" not in me[0] and me[0]["hint"].endswith(k["api_key"][-4:])
    assert requests.get(f"{API}/agent/v1/tools", headers={"Authorization": f"Bearer {k['api_key']}"}).status_code == 200
    assert requests.delete(f"{API}/admin/agent-keys/{k['key_id']}", headers=ah).status_code == 200
    assert requests.get(f"{API}/agent/v1/tools", headers={"Authorization": f"Bearer {k['api_key']}"}).status_code == 401
    assert requests.delete(f"{API}/admin/agent-keys/{k['key_id']}", headers=ah).status_code == 404


def test_key_non_admin_403_and_validation(ah):
    r = requests.post(f"{API}/auth/login", json={"email": "jember@pgs.id", "password": "Jember123!"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert requests.get(f"{API}/admin/agent-keys", headers=h).status_code == 403
    assert requests.post(f"{API}/admin/agent-keys", headers=h, json={"store_id": STORE, "name": "x", "mode": "read"}).status_code == 403
    assert requests.post(f"{API}/admin/agent-keys", headers=ah, json={"store_id": STORE, "name": "x", "mode": "admin"}).status_code == 422
    assert requests.post(f"{API}/admin/agent-keys", headers=ah, json={"store_id": "nope-xyz", "name": "x", "mode": "read"}).status_code == 404


def test_auth_missing_wrong_key():
    assert requests.get(f"{API}/agent/v1/tools").status_code == 401
    assert requests.get(f"{API}/agent/v1/tools", headers={"Authorization": "Bearer pgsa_wrong"}).status_code == 401
    assert mcp("nope", {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401


# ---------- MCP ----------
@pytest.fixture(scope="module")
def rk(ah):
    return mk_key(ah, "read")["api_key"]


@pytest.fixture(scope="module")
def wk(ah):
    return mk_key(ah, "write")["api_key"]


def test_mcp_protocol(rk, wk):
    r = mcp(rk, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}})
    assert r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "pgs-marketplace" and "tools" in r.json()["result"]["capabilities"]
    assert mcp(rk, {"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    assert mcp(rk, {"jsonrpc": "2.0", "id": 2, "method": "ping"}).json()["result"] == {}
    assert len(mcp(rk, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}).json()["result"]["tools"]) == 7
    assert len(mcp(wk, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}).json()["result"]["tools"]) == 14
    e = mcp(rk, {"jsonrpc": "2.0", "id": 4, "method": "foo/bar"}).json()
    assert e["error"]["code"] == -32601
    b = mcp(rk, [{"jsonrpc": "2.0", "id": 5, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 6, "method": "tools/list"}])
    assert b.status_code == 200 and [x["id"] for x in b.json()] == [5, 6]
    assert requests.post(f"{API}/agent/mcp", headers={"Authorization": f"Bearer {rk}", "Content-Type": "application/json"}, data="{bad").status_code == 400


def test_mcp_read_tools(rk):
    import json
    s = json.loads(call(rk, "get_store")["content"][0]["text"])
    assert s["store_id"] == STORE and s["official_branch"] is True and s["key_mode"] == "read"
    lp = call(rk, "list_products", {"q": "SGCTK7CKGD"})
    d = json.loads(lp["content"][0]["text"])
    assert lp["isError"] is False and d["total"] >= 1 and d["items"][0]["sku"] == "SGCTK7CKGD"
    row = db.store_stock.find_one({"store_id": STORE, "product_id": PID})
    assert d["items"][0]["price"] == row["price"] and d["items"][0]["stock"] == row.get("stock", 0)
    sd = json.loads(call(rk, "sales_daily", {"days": 7})["content"][0]["text"])
    assert "days" in sd and "total_revenue" in sd
    err = call(rk, "get_order", {"order_id": "NOPE-1"})
    assert err["isError"] is True
    err2 = call(rk, "get_order", {})  # missing arg
    assert err2["isError"] is True and "Argumen" in err2["content"][0]["text"]
    unk = call(rk, "no_such_tool")
    assert unk["isError"] is True


def test_get_order_buyer(rk):
    import json
    oid = mk_order("paid")
    o = json.loads(call(rk, "get_order", {"order_id": oid})["content"][0]["text"])
    assert o["buyer"] == {"name": "TEST_Buyer Agent", "phone": "081200000083"} and o["items"][0]["product_id"] == PID
    lo = json.loads(call(rk, "list_orders", {"status": "paid"})["content"][0]["text"])
    assert any(x["order_id"] == oid for x in lo["items"])


def test_store_binding(rk):
    other = db.orders.find_one({"store_id": {"$in": ["pgs-official", "pgs-jombang"]}}, {"order_id": 1})
    if other:
        r = requests.post(f"{API}/agent/v1/tools/get_order", headers={"Authorization": f"Bearer {rk}"}, json={"order_id": other["order_id"]})
        assert r.status_code == 404
    seller_prod = db.products.find_one({"store_id": {"$nin": ["pgs-official", "pgs-jember", "pgs-jombang"]}}, {"product_id": 1})
    if seller_prod:
        r = requests.post(f"{API}/agent/v1/tools/get_product", headers={"Authorization": f"Bearer {rk}"}, json={"product_id": seller_prod["product_id"]})
        assert r.status_code == 404


# ---------- REST ----------
def test_rest_tools(rk):
    h = {"Authorization": f"Bearer {rk}"}
    r = requests.get(f"{API}/agent/v1/tools", headers=h).json()
    assert r["mode"] == "read" and len(r["tools"]) == 7
    p = requests.post(f"{API}/agent/v1/tools/get_product", headers=h, json={"product_id": PID})
    assert p.status_code == 200 and p.json()["result"]["sku"] == "SGCTK7CKGD"
    assert requests.post(f"{API}/agent/v1/tools/nope", headers=h, json={}).status_code == 404


def test_read_key_actions_403(rk):
    h = {"Authorization": f"Bearer {rk}"}
    r = requests.post(f"{API}/agent/v1/tools/set_stock", headers=h, json={"product_id": PID, "stock": 3})
    assert r.status_code == 403 and "hanya untuk membaca" in r.json()["detail"]
    m = call(rk, "set_price", {"product_id": PID, "price": 1})
    assert m["isError"] is True and "hanya untuk membaca" in m["content"][0]["text"]


# ---------- write actions ----------
def test_set_stock_and_price(wk, snapshot_and_cleanup):
    h = {"Authorization": f"Bearer {wk}"}
    base = snapshot_and_cleanup["prod"]
    old = snapshot_and_cleanup["row"]
    r = requests.post(f"{API}/agent/v1/tools/set_stock", headers=h, json={"product_id": PID, "stock": 7})
    assert r.status_code == 200, r.text
    assert db.store_stock.find_one({"store_id": STORE, "product_id": PID})["stock"] == 7
    assert db.price_history.find_one({"product_id": PID, "store_id": STORE, "source": "stock", "at": {"$gte": T0}, "user_id": {"$regex": "^agent:"}})
    newp = (old.get("price") or base["price"]) + 1000  # price UP: no price-drop notification for buyers
    r = requests.post(f"{API}/agent/v1/tools/set_price", headers=h, json={"product_id": PID, "price": newp})
    assert r.status_code == 200 and r.json()["result"]["price"] == newp, r.text
    row = db.store_stock.find_one({"store_id": STORE, "product_id": PID})
    assert row["price"] == newp and row.get("tier_prices") == old.get("tier_prices")
    assert db.products.find_one({"product_id": PID})["price"] == base["price"]  # Sidoarjo unchanged
    assert requests.post(f"{API}/agent/v1/tools/set_price", headers=h, json={"product_id": PID, "price": 0}).status_code == 400
    assert requests.post(f"{API}/agent/v1/tools/set_stock", headers=h, json={"product_id": PID, "stock": -1}).status_code == 400


def test_update_order_status(wk):
    import json
    oid = mk_order("paid")
    bad = call(wk, "update_order_status", {"order_id": oid, "status": "completed"})
    assert bad["isError"] is True
    inv = call(wk, "update_order_status", {"order_id": oid, "status": "bogus"})
    assert inv["isError"] is True
    ok = call(wk, "update_order_status", {"order_id": oid, "status": "processing"})
    assert ok["isError"] is False and json.loads(ok["content"][0]["text"])["status"] == "processing"
    ok2 = call(wk, "update_order_status", {"order_id": oid, "status": "shipped", "tracking_number": "test83"})
    assert json.loads(ok2["content"][0]["text"])["tracking_number"] == "TEST83"
    assert db.orders.find_one({"order_id": oid})["status"] == "shipped"


# ---------- Accurate via MOCK ----------
@pytest.fixture(scope="module")
def mock_settings():
    assert requests.get("http://127.0.0.1:9911/_invoices", timeout=3).status_code == 200, "start tests/accurate_mock.py 9911"
    f = Fernet(os.environ["KEY_ENCRYPTION_SECRET"].encode())
    db.settings.insert_one({"key": "accurate", "store_id": STORE, "api_token": f.encrypt(b"dummy-token").decode(),
                            "signature_secret": f.encrypt(b"dummy-secret").decode(), "host": "http://127.0.0.1:9911", "session": "",
                            "last_test_ok": True, "warehouse": "GUDANG JEMBER", "customer_no": "C-JBR", "database_name": "TEST MOCK"})
    yield
    db.settings.delete_one({"key": "accurate", "store_id": STORE, "host": "http://127.0.0.1:9911"})


def test_accurate_preview_apply(wk, mock_settings):
    import json
    nb = call(wk, "accurate_sync_preview", {"new_products": True})
    assert nb["isError"] is True and "Cabang resmi" in nb["content"][0]["text"]
    pv = call(wk, "accurate_sync_preview", {"prices": True, "stocks": True})
    assert pv["isError"] is False, pv
    d = json.loads(pv["content"][0]["text"])
    assert d["preview_id"].startswith("acs_") and d["matched"] >= 1
    fields = {c["field"]: c for c in d["changes"] if c["product_id"] == PID}
    assert fields["stock"]["after"] == 4 and fields["price"]["after"] == 920000
    ap = call(wk, "accurate_sync_apply", {"preview_id": d["preview_id"]})
    assert ap["isError"] is False, ap
    row = db.store_stock.find_one({"store_id": STORE, "product_id": PID})
    assert row["stock"] == 4 and row["price"] == 920000
    assert call(wk, "accurate_sync_apply", {"preview_id": d["preview_id"]})["isError"] is True  # used


def test_accurate_send_sales_order(wk, mock_settings):
    import json
    oid = mk_order("paid")
    r = call(wk, "accurate_send_sales_order", {"order_id": oid})
    assert r["isError"] is False, f"sales order send failed: {r['content'][0]['text']} | order field={db.orders.find_one({'order_id': oid}).get('accurate_sales_order')}"
    assert json.loads(r["content"][0]["text"])["result"]["status"] == "sent"
    assert db.orders.find_one({"order_id": oid})["accurate_sales_order"]["status"] == "sent"
    assert any(s["number"] for s in requests.get("http://127.0.0.1:9911/_sales_orders").json())
    h = {"Authorization": f"Bearer {wk}"}
    again = requests.post(f"{API}/agent/v1/tools/accurate_send_sales_order", headers=h, json={"order_id": oid})
    assert again.status_code == 409


def test_accurate_send_invoice(wk, mock_settings):
    oid = mk_order("paid")
    r = call(wk, "accurate_send_invoice", {"order_id": oid})
    assert r["isError"] is False, r["content"][0]["text"]
    assert db.orders.find_one({"order_id": oid})["accurate_invoice"]["status"] == "sent"
    again = requests.post(f"{API}/agent/v1/tools/accurate_send_invoice", headers={"Authorization": f"Bearer {wk}"}, json={"order_id": oid})
    assert again.status_code == 409


def test_hermes_poll_check_send(rk, wk, mock_settings):
    """Hermes flow: find orders not yet in Accurate -> check -> send -> no longer listed as 'none'."""
    import json
    oid = mk_order("pending")
    ids = lambda f: [o["order_id"] for o in json.loads(call(rk, "list_orders", {"accurate_sales_order": f})["content"][0]["text"])["items"]]
    assert oid in ids("none")
    chk = json.loads(call(rk, "accurate_check_order", {"order_id": oid})["content"][0]["text"])
    assert chk["can_send_sales_order"] is True and chk["can_send_invoice"] is False and chk["number"]
    assert db.orders.find_one({"order_id": oid}).get("accurate_sales_order") is None  # check sends nothing
    assert call(wk, "accurate_send_sales_order", {"order_id": oid})["isError"] is False
    assert oid not in ids("none") and oid in ids("sent")



# ---------- audit ----------
def test_audit(ah):
    a = requests.get(f"{API}/admin/agent-audit", headers=ah, params={"store_id": STORE}).json()
    tools = {x["tool"] for x in a}
    assert {"set_stock", "set_price", "update_order_status"} <= tools
    assert any(not x["ok"] for x in a)
