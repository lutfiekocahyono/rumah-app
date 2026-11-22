# Iteration 81: cancelling a Biteship order (seller / admin) also cancels the courier booking; simulation stops.
import sys
from datetime import datetime, timedelta, timezone

import pytest
import requests

sys.path.insert(0, "/app/backend/tests")
from test_iter80_biteship import API, MDB, PRODUCT, new_user, rates, checkout, credit, login, CREATED_USERS  # noqa: E402

ORDERS = []


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for oid in ORDERS:
        o = MDB.orders.find_one({"order_id": oid})
        if o:
            if not o.get("restocked"):  # cancelled orders were already restocked by the app
                for i in o["items"]:
                    MDB.products.update_one({"product_id": i["product_id"], "stock": {"$lt": 9999}}, {"$inc": {"stock": i["quantity"]}})
            MDB.orders.delete_one({"order_id": oid})
    for uid in CREATED_USERS:
        MDB.users.delete_one({"user_id": uid, "email": {"$regex": "^test_bs_"}})
        MDB.addresses.delete_many({"user_id": uid})
        for c in ("wallets", "wallet_tx", "notifications", "activity_logs", "activity"):
            MDB[c].delete_many({"user_id": uid})
        MDB.carts.delete_many({"owner": f"user:{uid}"})


def paid_order(code="bs:jne:reg"):
    h, uid, aid = new_user()
    credit(uid, 5_000_000)
    opt = next(o for o in rates(h, aid) if o["code"] == code)
    r = checkout(h, aid, code, opt["cost"])
    assert r.status_code == 200, r.text
    oid = r.json()["order_id"]
    ORDERS.append(oid)
    return h, oid


def backdate(oid, mins):
    MDB.orders.update_one({"order_id": oid}, {"$set": {"biteship.booked_at": datetime.now(timezone.utc) - timedelta(minutes=mins)}})


@pytest.fixture(scope="module")
def admin():
    return login("admin@pgs.id", "Admin1234!")


@pytest.fixture(scope="module")
def seller():
    return login("sidoarjo@pgs.id", "Sidoarjo123!")


class TestCancelShipment:
    def test_seller_cancel_cancels_booking(self, seller):
        h, oid = paid_order()
        sh = requests.get(f"{API}/orders/{oid}/shipment", headers=h).json()
        assert sh["order_id"] == f"test-{oid}" and sh["status"] == "confirmed"
        r = requests.put(f"{API}/seller/orders/{oid}/status", headers=seller, json={"status": "cancelled"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "cancelled"
        sh = requests.get(f"{API}/orders/{oid}/shipment", headers=h).json()
        assert sh["status"] == "cancelled" and sh["history"][-1]["status"] == "cancelled", sh
        assert sh["status_label"] == "Pengiriman dibatalkan"
        backdate(oid, 25)
        sh = requests.get(f"{API}/orders/{oid}/shipment", headers=h).json()
        assert sh["status"] == "cancelled", sh
        o = requests.get(f"{API}/orders/{oid}", headers=h).json()
        assert o["status"] == "cancelled", o["status"]
        assert MDB.orders.find_one({"order_id": oid})["restocked"] is True

    def test_admin_cancel_cancels_booking_once(self, admin):
        h, oid = paid_order("bs:gojek:instant")
        r = requests.put(f"{API}/admin/orders/{oid}/status", headers=admin, json={"status": "cancelled"})
        assert r.status_code == 200, r.text
        sh = requests.get(f"{API}/orders/{oid}/shipment", headers=admin).json()
        assert sh["status"] == "cancelled" and sh["history"][-1]["status"] == "cancelled"
        backdate(oid, 25)
        r2 = requests.put(f"{API}/admin/orders/{oid}/status", headers=admin, json={"status": "cancelled"})  # repeat
        assert r2.status_code == 200
        sh = requests.get(f"{API}/orders/{oid}/shipment", headers=h).json()
        assert sh["status"] == "cancelled"
        assert sum(x["status"] == "cancelled" for x in sh["history"]) == 1, sh["history"]
        assert requests.get(f"{API}/orders/{oid}", headers=h).json()["status"] == "cancelled"

    def test_rebook_cancelled_rejected(self, admin):
        _, oid = paid_order()
        requests.put(f"{API}/admin/orders/{oid}/status", headers=admin, json={"status": "cancelled"})
        r = requests.post(f"{API}/orders/{oid}/shipment/book", headers=admin)
        assert r.status_code == 400

    def test_cancel_not_booked_order(self, seller):
        h, oid = paid_order()
        MDB.orders.update_one({"order_id": oid}, {"$set": {"status": "paid"}, "$unset": {"biteship": "", "biteship_lock": ""}})
        r = requests.put(f"{API}/seller/orders/{oid}/status", headers=seller, json={"status": "cancelled"})
        assert r.status_code == 200, r.text
        sh = requests.get(f"{API}/orders/{oid}/shipment", headers=h)
        assert sh.status_code == 200
        assert not (sh.json() or {}).get("order_id")

    def test_cancel_after_picked_seller_blocked(self, seller):
        h, oid = paid_order()
        backdate(oid, 7)
        assert requests.get(f"{API}/orders/{oid}/shipment", headers=h).json()["status"] == "picked"
        assert requests.get(f"{API}/orders/{oid}", headers=h).json()["status"] == "shipped"
        r = requests.put(f"{API}/seller/orders/{oid}/status", headers=seller, json={"status": "cancelled"})
        assert r.status_code == 400
