# Phone number + WhatsApp OTP login (Fonnte TEST MODE -> dev_code in response)
import os
import random
import pytest
import requests

BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL", os.environ.get("EXPO_BACKEND_URL", "")).rstrip("/")
API = f"{BASE_URL}/api/auth/phone-login"
CREATED = []  # user_ids created, printed for cleanup


def rnd_local():
    return "0813" + "".join(random.choice("0123456789") for _ in range(8))


def req(phone):
    return requests.post(f"{API}/request", json={"phone": phone}, timeout=20)


def verify(phone, code):
    return requests.post(f"{API}/verify", json={"phone": phone, "code": code}, timeout=20)


@pytest.fixture(scope="module")
def new_account():
    local = rnd_local()
    r = req(local)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["phone"] == "62" + local[1:]
    assert len(d["dev_code"]) == 6
    v = verify(local, d["dev_code"])
    assert v.status_code == 200, v.text
    vd = v.json()
    assert vd["needs_name"] is True and vd["signup_ticket"]
    c = requests.post(f"{API}/complete", json={"signup_ticket": vd["signup_ticket"], "name": "TEST_HP User"}, timeout=20)
    assert c.status_code == 200, c.text
    cd = c.json()
    CREATED.append(cd["user"]["user_id"])
    print("CREATED_USER", cd["user"]["user_id"])
    return {"local": local, "ticket": vd["signup_ticket"], "auth": cd}


# --- request endpoint
class TestRequest:
    def test_invalid_phone_400(self):
        for p in ["12345678", "abcdefghij", "0000000"]:
            r = req(p)
            assert r.status_code in (400, 422), (p, r.status_code, r.text)

    def test_rate_limit_429(self):
        local = rnd_local()
        codes = [req(local).status_code for _ in range(6)]
        assert codes[:5] == [200] * 5, codes
        assert codes[5] == 429, codes


# --- verify endpoint
class TestVerify:
    def test_wrong_code_then_correct(self):
        local = rnd_local()
        code = req(local).json()["dev_code"]
        wrong = "000000" if code != "000000" else "111111"
        w = verify(local, wrong)
        assert w.status_code == 400
        ok = verify(local, code)
        assert ok.status_code == 200 and ok.json()["needs_name"] is True

    def test_code_single_use(self):
        local = rnd_local()
        code = req(local).json()["dev_code"]
        assert verify(local, code).status_code == 200
        assert verify(local, code).status_code == 400

    def test_existing_number_direct_login(self):
        code = req("081299990001").json()["dev_code"]
        v = verify("081299990001", code)
        assert v.status_code == 200, v.text
        d = v.json()
        assert d["needs_name"] is False and d["token"]
        assert d["user"]["phone"] == "6281299990001"
        me = requests.get(f"{BASE_URL}/api/auth/me", headers={"Authorization": f"Bearer {d['token']}"}, timeout=20)
        assert me.status_code == 200 and me.json()["user_id"] == d["user"]["user_id"]


# --- complete endpoint + normalization
class TestComplete:
    def test_new_user_fields(self, new_account):
        u = new_account["auth"]["user"]
        assert u["name"] == "TEST_HP User"
        assert u["has_email"] is False
        assert u["phone_verified"] is True
        assert u["phone"] == "62" + new_account["local"][1:]

    def test_login_response_has_password_false(self, new_account):
        # phone-only users have no password; login response should say so (like /auth/me)
        assert new_account["auth"]["user"]["has_password"] is False

    def test_me_with_token(self, new_account):
        tok = new_account["auth"]["token"]
        me = requests.get(f"{BASE_URL}/api/auth/me", headers={"Authorization": f"Bearer {tok}"}, timeout=20)
        assert me.status_code == 200
        d = me.json()
        assert d["user_id"] == new_account["auth"]["user"]["user_id"]
        assert d["has_email"] is False and d["has_password"] is False

    def test_ticket_reuse_400(self, new_account):
        r = requests.post(f"{API}/complete", json={"signup_ticket": new_account["ticket"], "name": "X"}, timeout=20)
        assert r.status_code == 400

    def test_invalid_ticket_400(self):
        r = requests.post(f"{API}/complete", json={"signup_ticket": "x" * 40, "name": "X"}, timeout=20)
        assert r.status_code == 400

    def test_whitespace_name(self):
        local = rnd_local()
        code = req(local).json()["dev_code"]
        t = verify(local, code).json()["signup_ticket"]
        r = requests.post(f"{API}/complete", json={"signup_ticket": t, "name": "   "}, timeout=20)
        if r.status_code == 200:
            CREATED.append(r.json()["user"]["user_id"])
            print("CREATED_USER", r.json()["user"]["user_id"])
        assert r.status_code in (400, 422), f"blank name accepted: {r.text}"

    @pytest.mark.parametrize("fmt", ["short", "intl"])
    def test_formats_same_account(self, new_account, fmt):
        local = new_account["local"]
        p = local[1:] if fmt == "short" else f"+62 {local[1:4]}-{local[4:8]}-{local[8:]}"
        code = req(p).json()["dev_code"]
        v = verify(p, code)
        assert v.status_code == 200, v.text
        d = v.json()
        assert d["needs_name"] is False
        assert d["user"]["user_id"] == new_account["auth"]["user"]["user_id"]


# --- regression
def test_email_login_admin():
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": "admin@pgs.id", "password": "Admin1234!"}, timeout=20)
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
