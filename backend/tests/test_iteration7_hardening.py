"""Iteration 7 regression tests: variable-rename & DOMPurify hardening pass.

Backend must remain byte-compatible after cosmetic renames.
"""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN_EMAIL = "hardik.makker@gmail.com"
ADMIN_PASS = "Admin@123"


@pytest.fixture(scope="module")
def admin_client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASS})
    assert r.status_code == 200, f"admin login failed: {r.status_code} {r.text}"
    tok = r.json().get("access_token") or r.json().get("token")
    if tok:
        s.headers.update({"Authorization": f"Bearer {tok}"})
    return s


# ---- Auth / regression ----
class TestAuth:
    def test_login_and_me(self, admin_client):
        me = admin_client.get(f"{BASE_URL}/api/auth/me")
        assert me.status_code == 200
        data = me.json()
        # /api/auth/me returns { user: {...}, modules_access: [...] }
        u = data.get("user") or data
        assert u.get("email") == ADMIN_EMAIL
        assert u.get("name") == "Hardik Makker"


# ---- meta_modules rename regression ----
class TestMetaModules:
    def test_modules_and_groups(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/meta/modules")
        assert r.status_code == 200
        d = r.json()
        assert "modules" in d and "groups" in d
        assert isinstance(d["modules"], list)
        assert len(d["modules"]) == 18, f"expected 18 modules got {len(d['modules'])}"
        groups = d["groups"]
        assert isinstance(groups, list)
        assert all(isinstance(g, str) for g in groups), "groups must be list[str]"
        assert len(groups) >= 1
        # Modules should each carry group value from groups list
        module_groups = {m["group"] for m in d["modules"]}
        assert module_groups.issubset(set(groups))


# ---- dashboard KPIs rename regression ----
class TestDashboardKPIs:
    def test_departments_shape(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/dashboard/kpis")
        assert r.status_code == 200
        d = r.json()
        assert "departments" in d
        assert isinstance(d["departments"], list)
        for item in d["departments"]:
            assert set(item.keys()) >= {"department", "count"}, f"unexpected keys: {item.keys()}"
            assert isinstance(item["department"], str)
            assert isinstance(item["count"], int)
        # tasks_by_person unchanged
        assert "tasks_by_person" in d and isinstance(d["tasks_by_person"], list)


# ---- notifications/test defensive r init ----
class TestNotificationsTest:
    def test_sms_not_configured(self, admin_client):
        r = admin_client.post(f"{BASE_URL}/api/notifications/test",
                              json={"channel": "sms", "to": "+919999999999", "message": "x"})
        assert r.status_code == 200
        d = r.json()
        assert d.get("ok") is False
        assert d.get("provider") == "twilio-sms"
        assert d.get("info") == "not_configured"

    def test_email_not_configured(self, admin_client):
        r = admin_client.post(f"{BASE_URL}/api/notifications/test",
                              json={"channel": "email", "to": "t@t.com", "message": "x"})
        assert r.status_code == 200
        d = r.json()
        assert d.get("ok") is False
        assert d.get("info") == "not_configured"

    def test_whatsapp_not_configured(self, admin_client):
        r = admin_client.post(f"{BASE_URL}/api/notifications/test",
                              json={"channel": "whatsapp", "to": "+919999999999", "message": "x"})
        assert r.status_code == 200
        d = r.json()
        assert d.get("ok") is False
        assert d.get("info") == "not_configured"

    def test_bad_channel_400(self, admin_client):
        r = admin_client.post(f"{BASE_URL}/api/notifications/test",
                              json={"channel": "foo", "to": "x", "message": "x"})
        assert r.status_code == 400

    def test_missing_fields_400(self, admin_client):
        r = admin_client.post(f"{BASE_URL}/api/notifications/test", json={"channel": "sms"})
        assert r.status_code == 400


# ---- AI Report smoke (poll) ----
class TestAIReport:
    def test_generate_and_poll(self, admin_client):
        import time
        r = admin_client.post(f"{BASE_URL}/api/ai/report/generate")
        assert r.status_code == 200, r.text
        job_id = r.json().get("job_id")
        assert job_id
        # poll up to 3 minutes
        deadline = time.time() + 180
        result = None
        while time.time() < deadline:
            time.sleep(4)
            s = admin_client.get(f"{BASE_URL}/api/ai/report/status/{job_id}")
            assert s.status_code == 200
            sd = s.json()
            if sd.get("status") == "done":
                result = sd.get("result")
                break
            if sd.get("status") == "failed":
                pytest.fail(f"AI report failed: {sd.get('error')}")
        assert result is not None, "AI report timed out"
        assert "report_markdown" in result
        md = result["report_markdown"]
        # Verify expected headings from playbook
        for hdr in ["## 1.", "## 9."]:
            assert hdr in md, f"missing heading marker {hdr}"

    def test_list_reports(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/ai/reports")
        assert r.status_code == 200
        d = r.json()
        assert "reports" in d
        assert isinstance(d["reports"], list)


# ---- Smoke over other critical endpoints ----
class TestSmoke:
    @pytest.mark.parametrize("path", [
        "/api/dashboard/alerts",
        "/api/notifications/status",
        "/api/users",
        "/api/meta/roles",
    ])
    def test_get_ok(self, admin_client, path):
        r = admin_client.get(f"{BASE_URL}{path}")
        assert r.status_code == 200, f"{path} -> {r.status_code} {r.text[:200]}"
