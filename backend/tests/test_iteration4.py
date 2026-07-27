"""Iteration 4 tests: PBG ledger, approval queue, decision endpoint."""
import os
import time
import requests
import pytest

def _read_frontend_env():
    try:
        with open("/app/frontend/.env") as f:
            for line in f:
                if line.startswith("REACT_APP_BACKEND_URL="):
                    return line.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass
    return None
BASE = (os.environ.get("REACT_APP_BACKEND_URL") or _read_frontend_env()).rstrip("/")
API = f"{BASE}/api"

ADMIN = {"email": "admin@hardikmeditech.com", "password": "Admin@123"}
SALES = {"email": "sales@hardikmeditech.com", "password": "Test@123"}


def _login(cred):
    r = requests.post(f"{API}/auth/login", json=cred, timeout=20)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def admin_token():
    return _login(ADMIN)


@pytest.fixture(scope="module")
def sales_token():
    # try login; if user doesn't exist, create via admin
    try:
        return _login(SALES)
    except AssertionError:
        adm = _login(ADMIN)
        h = {"Authorization": f"Bearer {adm}"}
        requests.post(f"{API}/users", headers=h, json={
            "name": "Sales User", "email": SALES["email"], "password": SALES["password"], "role": "sales"
        }, timeout=20)
        return _login(SALES)


def H(t):
    return {"Authorization": f"Bearer {t}"}


# ---- PBG LEDGER ----
class TestPbgLedger:
    def test_shape_and_seed(self, admin_token):
        r = requests.get(f"{API}/dashboard/pbg-ledger", headers=H(admin_token), timeout=20)
        assert r.status_code == 200, r.text
        j = r.json()
        for k in ("rows", "count", "total_contract_value", "total_estimated_frozen_capital", "buckets"):
            assert k in j
        for bk in ("expired", "30d", "60d", "90d", "later"):
            assert bk in j["buckets"]
        assert j["count"] == len(j["rows"])
        # each row keys
        if j["rows"]:
            row = j["rows"][0]
            for k in ("id", "po_number", "buyer_name", "department", "product_name",
                      "contract_value", "estimated_frozen_capital", "pbg_expiry_date",
                      "pbg_pickup_reminder", "days_to_expiry", "bucket", "status",
                      "responsible_person", "agreement_ps_within_21d"):
                assert k in row, f"missing {k}"
            # frozen ~ 10% of cv
            assert row["estimated_frozen_capital"] == round(row["contract_value"] * 0.10)
        # sorted asc by days_to_expiry
        dl = [r_["days_to_expiry"] for r_ in j["rows"] if r_["days_to_expiry"] is not None]
        assert dl == sorted(dl)
        # seed check
        po_map = {r_["po_number"]: r_ for r_ in j["rows"]}
        assert "PO/2026/002" in po_map
        assert "PO/2026/001" in po_map
        assert po_map["PO/2026/002"]["bucket"] == "30d"
        assert po_map["PO/2026/001"]["bucket"] == "later"

    def test_auth_required(self):
        r = requests.get(f"{API}/dashboard/pbg-ledger", timeout=20)
        assert r.status_code in (401, 403)


# ---- APPROVAL QUEUE ----
class TestApprovalQueue:
    def test_shape(self, admin_token):
        r = requests.get(f"{API}/dashboard/approval-queue", headers=H(admin_token), timeout=20)
        assert r.status_code == 200, r.text
        j = r.json()
        assert "groups" in j and "total_pending" in j and "total_amount_pending" in j
        keys = [g["module_key"] for g in j["groups"]]
        for k in ("expenses", "engineer_expense", "samples", "rnd", "procurement_quotations"):
            assert k in keys
        exp_group = next(g for g in j["groups"] if g["module_key"] == "expenses")
        assert exp_group["count"] >= 1
        # find seeded electricity
        titles = [it["title"] for it in exp_group["items"]]
        assert any("Electricity" in t for t in titles), titles
        # item shape
        item = exp_group["items"][0]
        for k in ("id", "title", "subtitle", "amount", "created_at", "created_by_name", "data"):
            assert k in item


# ---- DECISION ENDPOINT ----
class TestDecision:
    def _make_expense(self, admin_token, amount=1234):
        payload = {"data": {
            "month": "2026-01", "category": "TEST_Misc", "vendor_person": "TEST_Vendor",
            "amount": amount, "paid_by": "Cash", "status": "Pending"
        }}
        r = requests.post(f"{API}/modules/expenses/records", headers=H(admin_token), json=payload, timeout=20)
        assert r.status_code in (200, 201), r.text
        return r.json()["id"] if "id" in r.json() else r.json().get("_id") or r.json().get("record", {}).get("id")

    def test_approve_expense_sets_fields(self, admin_token):
        rid = self._make_expense(admin_token)
        assert rid
        r = requests.post(f"{API}/modules/expenses/records/{rid}/decision",
                          headers=H(admin_token), json={"decision": "Approved", "note": "test"}, timeout=20)
        assert r.status_code == 200, r.text
        # verify persistence via list (no GET by id endpoint)
        g = requests.get(f"{API}/modules/expenses/records", headers=H(admin_token), timeout=20)
        assert g.status_code == 200
        recs = g.json().get("records") or g.json().get("items") or g.json()
        rec = next((x for x in recs if str(x.get("id") or x.get("_id")) == str(rid)), None)
        assert rec is not None
        data = rec.get("data", {})
        assert data["status"] == "Approved"
        assert data.get("approved_by")
        assert "test" in (data.get("remarks") or "")

    def test_reject_sample(self, admin_token):
        payload = {"data": {"sample_name": "TEST_Sample", "supplier_name": "TEST_Sup",
                             "date_received": "2026-01-15", "status": "Pending"}}
        r = requests.post(f"{API}/modules/samples/records", headers=H(admin_token), json=payload, timeout=20)
        assert r.status_code in (200, 201), r.text
        rid = r.json().get("id") or r.json().get("_id")
        r2 = requests.post(f"{API}/modules/samples/records/{rid}/decision",
                           headers=H(admin_token), json={"decision": "Rejected"}, timeout=20)
        assert r2.status_code == 200, r2.text

    def test_invalid_decision(self, admin_token):
        rid = self._make_expense(admin_token)
        r = requests.post(f"{API}/modules/expenses/records/{rid}/decision",
                          headers=H(admin_token), json={"decision": "Maybe"}, timeout=20)
        assert r.status_code == 400

    def test_invalid_module(self, admin_token):
        r = requests.post(f"{API}/modules/tasks/records/000000000000000000000000/decision",
                          headers=H(admin_token), json={"decision": "Approved"}, timeout=20)
        assert r.status_code == 400

    def test_non_admin_forbidden(self, admin_token, sales_token):
        rid = self._make_expense(admin_token)
        r = requests.post(f"{API}/modules/expenses/records/{rid}/decision",
                          headers=H(sales_token), json={"decision": "Approved"}, timeout=20)
        assert r.status_code == 403


# ---- REGRESSION ----
class TestRegression:
    def test_login_admin(self):
        _login(ADMIN)

    def test_kpis(self, admin_token):
        r = requests.get(f"{API}/dashboard/kpis", headers=H(admin_token), timeout=20)
        assert r.status_code == 200

    def test_alerts(self, admin_token):
        r = requests.get(f"{API}/dashboard/alerts", headers=H(admin_token), timeout=20)
        assert r.status_code == 200

    def test_notifications_digest(self, admin_token):
        r = requests.post(f"{API}/notifications/trigger-digest", headers=H(admin_token), timeout=30)
        assert r.status_code == 200

    def test_csv_template(self, admin_token):
        r = requests.get(f"{API}/modules/expenses/template", headers=H(admin_token), timeout=20)
        assert r.status_code == 200

    def test_ai_report(self, admin_token):
        r = requests.post(f"{API}/ai/report/generate", headers=H(admin_token), json={}, timeout=30)
        assert r.status_code in (200, 202), r.text
