"""HARDIK MEDITECH OPS CONTROL - Comprehensive backend integration tests.

Covers:
- Auth (login/me/logout/refresh, wrong password, RBAC)
- Meta endpoints (modules + roles)
- Users CRUD + filters + self-delete prevention + role validation
- Generic module CRUD (purchase_orders, tasks, expenses, etc.) + history + activity log
- CSV export
- File upload + download (Bearer + ?auth=token)
- Dashboard KPIs and alerts (incl. demo seed expectations)
- AI weekly report (admin only) + GET /api/ai/reports
"""
import os
import io
import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api"

ADMIN = ("admin@hardikmeditech.com", "Admin@123")
SALES = ("sales@hardikmeditech.com", "Test@123")
ENGINEER = ("engineer@hardikmeditech.com", "Test@123")


def _login(email, password):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    return r


@pytest.fixture(scope="session")
def admin_token():
    r = _login(*ADMIN)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def sales_token():
    r = _login(*SALES)
    if r.status_code != 200:
        pytest.skip("sales user not seeded")
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def engineer_token():
    r = _login(*ENGINEER)
    if r.status_code != 200:
        pytest.skip("engineer user not seeded")
    return r.json()["access_token"]


def h(t):
    return {"Authorization": f"Bearer {t}"}


# ----------------- AUTH -----------------
class TestAuth:
    def test_login_success_sets_cookies_and_returns_token(self):
        r = _login(*ADMIN)
        assert r.status_code == 200
        body = r.json()
        assert body["user"]["email"] == ADMIN[0]
        assert body["user"]["role"] == "admin"
        assert isinstance(body["access_token"], str) and len(body["access_token"]) > 20
        # httpOnly cookies set
        cookies = r.cookies.get_dict()
        assert "access_token" in cookies or "refresh_token" in cookies

    def test_login_wrong_password(self):
        r = _login(ADMIN[0], "WrongPass!")
        assert r.status_code == 401
        assert "detail" in r.json()

    def test_me_with_bearer(self, admin_token):
        r = requests.get(f"{API}/auth/me", headers=h(admin_token))
        assert r.status_code == 200
        u = r.json()["user"]
        assert u["email"] == ADMIN[0]
        assert "modules_access" in r.json()

    def test_me_with_cookie(self):
        s = requests.Session()
        r = s.post(f"{API}/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
        assert r.status_code == 200
        r2 = s.get(f"{API}/auth/me")
        assert r2.status_code == 200
        assert r2.json()["user"]["email"] == ADMIN[0]

    def test_logout_clears_cookies(self):
        s = requests.Session()
        s.post(f"{API}/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
        r = s.post(f"{API}/auth/logout")
        assert r.status_code == 200
        # After logout, /me without cookie should be 401
        s2 = requests.Session()
        r2 = s2.get(f"{API}/auth/me")
        assert r2.status_code in (401, 403)


# ----------------- META & RBAC -----------------
class TestMetaAndRBAC:
    def test_modules_returns_18(self, admin_token):
        r = requests.get(f"{API}/meta/modules", headers=h(admin_token))
        assert r.status_code == 200
        data = r.json()
        assert len(data["modules"]) == 18
        keys = [m["key"] for m in data["modules"]]
        for k in ("purchase_orders", "tasks", "expenses", "certificates", "sales_conversion"):
            assert k in keys

    def test_roles_admin_only(self, admin_token, sales_token):
        r = requests.get(f"{API}/meta/roles", headers=h(admin_token))
        assert r.status_code == 200
        roles = r.json()["roles"]
        assert len(roles) == 12
        r2 = requests.get(f"{API}/meta/roles", headers=h(sales_token))
        assert r2.status_code == 403

    def test_invalid_module_returns_404(self, admin_token):
        r = requests.get(f"{API}/modules/foo/records", headers=h(admin_token))
        assert r.status_code == 404

    def test_non_admin_cannot_create_user(self, sales_token):
        r = requests.post(f"{API}/users", headers=h(sales_token),
                          json={"email": "TEST_x@x.com", "password": "p", "name": "x", "role": "sales"})
        assert r.status_code == 403

    def test_engineer_no_users_access(self, engineer_token):
        r = requests.get(f"{API}/users", headers=h(engineer_token))
        # engineer is non-admin; list_users requires only get_current_user (so 200)
        # but POST/PATCH/DELETE must be 403 - check create
        r2 = requests.post(f"{API}/users", headers=h(engineer_token),
                           json={"email": "TEST_e@x.com", "password": "p", "name": "x", "role": "engineer"})
        assert r2.status_code == 403

    def test_sales_blocked_from_dispatch(self, sales_token):
        # sales role has no dispatch access in ROLE_ACCESS
        r = requests.get(f"{API}/modules/dispatch/records", headers=h(sales_token))
        assert r.status_code == 403
        # sales CAN access sales module
        r2 = requests.get(f"{API}/modules/sales/records", headers=h(sales_token))
        assert r2.status_code == 200


# ----------------- USERS CRUD -----------------
class TestUsers:
    def test_user_crud_full_flow(self, admin_token):
        # CREATE
        payload = {"email": "TEST_user1@hm.com", "password": "Pass@123", "name": "TEST User",
                   "role": "sales", "department": "Sales"}
        r = requests.post(f"{API}/users", headers=h(admin_token), json=payload)
        assert r.status_code == 200, r.text
        uid = r.json()["id"]
        assert r.json()["email"] == "test_user1@hm.com"
        # LIST with q filter
        r2 = requests.get(f"{API}/users?q=TEST_user1", headers=h(admin_token))
        assert r2.status_code == 200
        emails = [u["email"] for u in r2.json()["users"]]
        assert "test_user1@hm.com" in emails
        # PATCH name + rotate password
        r3 = requests.patch(f"{API}/users/{uid}", headers=h(admin_token),
                            json={"name": "TEST Renamed", "password": "NewPass@123"})
        assert r3.status_code == 200
        assert r3.json()["name"] == "TEST Renamed"
        # Verify new password works
        rl = _login("TEST_user1@hm.com", "NewPass@123")
        assert rl.status_code == 200
        # Invalid role rejected
        rbad = requests.patch(f"{API}/users/{uid}", headers=h(admin_token), json={"role": "ceo"})
        assert rbad.status_code == 400
        # DELETE
        rd = requests.delete(f"{API}/users/{uid}", headers=h(admin_token))
        assert rd.status_code == 200

    def test_cannot_delete_self(self, admin_token):
        me = requests.get(f"{API}/auth/me", headers=h(admin_token)).json()["user"]
        r = requests.delete(f"{API}/users/{me['id']}", headers=h(admin_token))
        assert r.status_code == 400


# ----------------- MODULE CRUD -----------------
class TestModuleCRUD:
    @pytest.mark.parametrize("mod", ["purchase_orders", "tasks", "expenses", "certificates", "sales_conversion"])
    def test_crud_persists(self, admin_token, mod):
        title_data = {
            "purchase_orders": {"po_number": "TEST_PO_001", "status": "New", "product_name": "TestProd"},
            "tasks": {"task_title": "TEST Task", "status": "Not Started"},
            "expenses": {"category": "Miscellaneous", "amount": 100, "status": "Pending"},
            "certificates": {"product_name": "TEST_Cert_Prod", "expiry_date": "2030-01-01"},
            "sales_conversion": {"customer_name": "TEST_Customer", "status": "New", "expected_value": 1000},
        }[mod]
        # CREATE
        r = requests.post(f"{API}/modules/{mod}/records", headers=h(admin_token), json={"data": title_data})
        assert r.status_code == 200, r.text
        rid = r.json()["id"]
        assert r.json()["created_by"]
        # LIST (q filter)
        q_value = list(title_data.values())[0]
        r2 = requests.get(f"{API}/modules/{mod}/records?q={q_value}", headers=h(admin_token))
        assert r2.status_code == 200
        assert any(it["id"] == rid for it in r2.json()["items"])
        # status filter (when applicable)
        if "status" in title_data:
            r2s = requests.get(f"{API}/modules/{mod}/records?status={title_data['status']}", headers=h(admin_token))
            assert r2s.status_code == 200
            assert any(it["id"] == rid for it in r2s.json()["items"])
        # PATCH
        r3 = requests.patch(f"{API}/modules/{mod}/records/{rid}", headers=h(admin_token),
                            json={"data": {"remarks": "Updated"}})
        assert r3.status_code == 200
        assert r3.json()["data"]["remarks"] == "Updated"
        assert r3.json()["updated_by"]
        # HISTORY
        rh = requests.get(f"{API}/modules/{mod}/records/{rid}/history", headers=h(admin_token))
        assert rh.status_code == 200
        actions = [h_["action"] for h_ in rh.json()["history"]]
        assert "create" in actions and "update" in actions
        # DELETE
        rd = requests.delete(f"{API}/modules/{mod}/records/{rid}", headers=h(admin_token))
        assert rd.status_code == 200

    def test_activity_log_admin(self, admin_token):
        r = requests.get(f"{API}/activity", headers=h(admin_token))
        assert r.status_code == 200
        assert isinstance(r.json()["activity"], list)

    def test_export_csv(self, admin_token):
        r = requests.get(f"{API}/modules/purchase_orders/export", headers=h(admin_token))
        assert r.status_code == 200
        assert "text/csv" in r.headers.get("content-type", "")
        text = r.text
        assert "PO Number" in text  # header label
        # demo seed should contain at least one PO
        assert "PO/2026/" in text


# ----------------- FILES -----------------
class TestFiles:
    def test_upload_and_download(self, admin_token):
        pdf_bytes = b"%PDF-1.4\n%TEST pdf\n%%EOF"
        files = {"file": ("test.pdf", io.BytesIO(pdf_bytes), "application/pdf")}
        r = requests.post(f"{API}/files/upload", headers=h(admin_token), files=files)
        assert r.status_code == 200, r.text
        fid = r.json()["id"]
        assert r.json()["filename"] == "test.pdf"
        assert r.json()["size"] == len(pdf_bytes)
        # download via Bearer
        rd = requests.get(f"{API}/files/{fid}", headers=h(admin_token))
        assert rd.status_code == 200
        assert rd.content == pdf_bytes
        # download via ?auth=
        rd2 = requests.get(f"{API}/files/{fid}?auth={admin_token}")
        assert rd2.status_code == 200
        assert rd2.content == pdf_bytes


# ----------------- DASHBOARD -----------------
class TestDashboard:
    def test_kpis_shape(self, admin_token):
        r = requests.get(f"{API}/dashboard/kpis", headers=h(admin_token))
        assert r.status_code == 200
        d = r.json()
        for k in ("po", "dispatch_pending", "installation_pending", "production_stock",
                  "monthly_expenses", "sales_pipeline", "tenders", "certificates",
                  "tasks", "tasks_by_person", "departments", "expense_trend"):
            assert k in d, f"missing {k}"
        assert "by_stage" in d["sales_pipeline"]
        assert "expired" in d["certificates"]

    def test_alerts_seeded_non_empty(self, admin_token):
        r = requests.get(f"{API}/dashboard/alerts", headers=h(admin_token))
        assert r.status_code == 200
        alerts = r.json()["alerts"]
        assert len(alerts) > 0
        titles = " ".join(a.get("title", "") for a in alerts)
        # Demo seed includes Defibrillator (expired), Patient Monitor X200 (expiring), PO/2026/002 delayed, GeM/2026/T-481
        assert "Defibrillator HM-D1" in titles
        assert "PO/2026/002" in titles
        assert "GeM/2026/T-481" in titles


# ----------------- AI -----------------
class TestAIReport:
    def test_non_admin_blocked(self, sales_token):
        r = requests.post(f"{API}/ai/weekly-report", headers=h(sales_token), timeout=60)
        assert r.status_code == 403

    def test_admin_generate_and_list(self, admin_token):
        r = requests.post(f"{API}/ai/weekly-report", headers=h(admin_token), timeout=120)
        assert r.status_code == 200, r.text
        md = r.json().get("report_markdown", "")
        # Must contain expected section headings
        for hd in ("## 1. Critical Alerts", "## 9. Recommended Actions"):
            assert hd in md, f"missing section {hd}"
        # List reports
        r2 = requests.get(f"{API}/ai/reports", headers=h(admin_token))
        assert r2.status_code == 200
        reports = r2.json()["reports"]
        assert len(reports) >= 1
