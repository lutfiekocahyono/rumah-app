# Probe: phone-only user changes number; does phone login with OLD number log into that account?
import os, random, requests
B = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/") + "/api"
rnd = lambda: "0813" + "".join(random.choice("0123456789") for _ in range(8))
P = f"{B}/auth/phone-login"


def login_new(num, name):
    c = requests.post(f"{P}/request", json={"phone": num}).json()["dev_code"]
    v = requests.post(f"{P}/verify", json={"phone": num, "code": c}).json()
    if not v.get("needs_name"):
        return v
    return requests.post(f"{P}/complete", json={"signup_ticket": v["signup_ticket"], "name": name}).json()


old, new = rnd(), rnd()
a = login_new(old, "TEST_Probe A")
uid = a["user"]["user_id"]; print("CREATED_USER", uid)
h = {"Authorization": f"Bearer {a['token']}"}
r = requests.post(f"{B}/auth/phone/request", json={"phone": new}, headers=h); print("change req", r.status_code)
r = requests.post(f"{B}/auth/phone/confirm", json={"code": r.json()["dev_code"]}, headers=h); print("change confirm", r.status_code, r.json().get("phone"))
c = requests.post(f"{P}/request", json={"phone": old}).json()["dev_code"]
v = requests.post(f"{P}/verify", json={"phone": old, "code": c})
print("old number verify", v.status_code, {k: v.json().get(k) for k in ("needs_name",)})
if v.json().get("needs_name"):
    comp = requests.post(f"{P}/complete", json={"signup_ticket": v.json()["signup_ticket"], "name": "TEST_Probe B"})
    print("complete", comp.status_code, comp.text[:300])
    if comp.status_code == 200:
        u2 = comp.json()["user"]["user_id"]; print("CREATED_USER", u2, "SAME_AS_A:", u2 == uid)
