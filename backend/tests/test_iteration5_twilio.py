"""Iteration 5 tests: Twilio integration + admin migration + urgent alerts."""
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    # fallback for backend test env (should not happen in prod)
    with open("/app/frontend/.env") as f:
        for line in f:
            if line.startswith("REACT_APP_BACKEND_URL="):
                BASE_URL = line.split("=", 1)[1].strip().rstrip("/")

ADMIN = {"email": "hardik.makker@gmail.com", "password": "Admin@123"}
SALES = {"email": "sales@hardikmeditech.com", "password": "Test@123"}
LEGACY_ADMIN = {"email": "admin@hardikmeditech.com", "password": "Admin@123"}


@pytest.fixture(scope="module")
def admin_session():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json=ADMIN, timeout=30)
    assert r.status_code == 200, f"admin login failed: {r.status_code} {r.text}"
    return s


@pytest.fixture(scope="module")
def sales_session():
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json=SALES, timeout=30)
    assert r.status_code == 200
    return s


# ============ Admin migration ============
class TestAdminMigration:
    def test_new_admin_login_and_me(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/auth/me", timeout=15)
        assert r.status_code == 200
        u = r.json()["user"]
        assert u["email"] == "hardik.makker@gmail.com"
        assert u["role"] == "admin"
        assert u["name"] == "Hardik Makker"

    def test_legacy_admin_rejected(self):
        r = requests.post(f"{BASE_URL}/api/auth/login", json=LEGACY_ADMIN, timeout=15)
        assert r.status_code == 401, f"Legacy admin should not log in, got {r.status_code}"


# ============ Notifications status ============
class TestNotifStatus:
    def test_status_shape(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/notifications/status", timeout=15)
        assert r.status_code == 200
        data = r.json()
        for k in ("email", "sms", "whatsapp", "next_digest_run", "next_urgent_scan"):
            assert k in data, f"missing key: {k}"
        assert data["email"]["provider"] == "SendGrid"
        assert data["sms"]["provider"] == "Twilio"
        assert data["whatsapp"]["provider"] == "Twilio"
        assert data["email"]["configured"] is False
        assert data["sms"]["configured"] is False
        assert data["whatsapp"]["configured"] is False
        assert "content_sid" in data["whatsapp"]
        # No Meta leftover
        assert "phone_number_id" not in data.get("whatsapp", {})

    def test_non_admin_forbidden(self, sales_session):
        r = sales_session.get(f"{BASE_URL}/api/notifications/status", timeout=15)
        assert r.status_code == 403


# ============ Notif test endpoint ============
class TestNotifTest:
    def test_sms_not_configured(self, admin_session):
        r = admin_session.post(f"{BASE_URL}/api/notifications/test",
                               json={"channel": "sms", "to": "+919999999999", "message": "Test"},
                               timeout=15)
        assert r.status_code == 200
        j = r.json()
        assert j["ok"] is False
        assert j["provider"] == "twilio-sms"
        assert j["info"] == "not_configured"

    def test_whatsapp_not_configured(self, admin_session):
        r = admin_session.post(f"{BASE_URL}/api/notifications/test",
                               json={"channel": "whatsapp", "to": "+919999999999", "message": "Test"},
                               timeout=15)
        assert r.status_code == 200
        j = r.json()
        assert j["ok"] is False
        assert j["provider"] == "twilio-whatsapp"
        assert j["info"] == "not_configured"

    def test_bad_channel_400(self, admin_session):
        r = admin_session.post(f"{BASE_URL}/api/notifications/test",
                               json={"channel": "foo", "to": "+919999999999"},
                               timeout=15)
        assert r.status_code == 400

    def test_missing_to_400(self, admin_session):
        r = admin_session.post(f"{BASE_URL}/api/notifications/test",
                               json={"channel": "sms"}, timeout=15)
        assert r.status_code == 400

    def test_non_admin_forbidden(self, sales_session):
        r = sales_session.post(f"{BASE_URL}/api/notifications/test",
                               json={"channel": "sms", "to": "+911", "message": "x"},
                               timeout=15)
        assert r.status_code == 403


# ============ Urgent scan ============
class TestUrgentScan:
    def test_trigger_urgent_scan(self, admin_session):
        r = admin_session.post(f"{BASE_URL}/api/notifications/trigger-urgent-scan", timeout=15)
        assert r.status_code == 200
        j = r.json()
        assert j["ok"] is True
        assert "queued" in j["info"].lower()

    def test_urgent_log_populated(self, admin_session):
        # allow background task
        time.sleep(4)
        r = admin_session.get(f"{BASE_URL}/api/notifications/urgent-log?limit=20", timeout=15)
        assert r.status_code == 200
        log = r.json().get("log", [])
        # Should have at least cert_expired + po_delayed_7d for seeded data
        types = {e.get("type") for e in log}
        assert "cert_expired" in types, f"expected cert_expired in {types}"
        # po_delayed_7d requires po_date >7 days old — seeded PO has today's date, so may be absent.
        # Just ensure log has entries
        assert len(log) >= 1

    def test_urgent_scan_dedup(self, admin_session):
        r1 = admin_session.get(f"{BASE_URL}/api/notifications/urgent-log?limit=50", timeout=15)
        count_before = len(r1.json().get("log", []))
        # Trigger again
        admin_session.post(f"{BASE_URL}/api/notifications/trigger-urgent-scan", timeout=15)
        time.sleep(4)
        r2 = admin_session.get(f"{BASE_URL}/api/notifications/urgent-log?limit=50", timeout=15)
        count_after = len(r2.json().get("log", []))
        assert count_after == count_before, f"dedup failed: {count_before} -> {count_after}"

    def test_non_admin_forbidden_trigger(self, sales_session):
        r = sales_session.post(f"{BASE_URL}/api/notifications/trigger-urgent-scan", timeout=15)
        assert r.status_code == 403

    def test_non_admin_forbidden_log(self, sales_session):
        r = sales_session.get(f"{BASE_URL}/api/notifications/urgent-log", timeout=15)
        assert r.status_code == 403


# ============ Digest still works ============
class TestDigestTrigger:
    def test_trigger_digest(self, admin_session):
        r = admin_session.post(f"{BASE_URL}/api/notifications/trigger-digest", timeout=15)
        assert r.status_code == 200
        assert r.json()["ok"] is True


# ============ Regression: iter 1-4 endpoints ============
class TestRegression:
    def test_meta_modules(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/meta/modules", timeout=15)
        assert r.status_code == 200
        assert len(r.json()["modules"]) > 5

    def test_dashboard_kpis_has_pbg(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/dashboard/kpis", timeout=20)
        assert r.status_code == 200
        d = r.json()
        assert "pbg" in d
        assert set(["expired", "in_30d", "in_60d"]).issubset(d["pbg"].keys())

    def test_dashboard_alerts(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/dashboard/alerts", timeout=20)
        assert r.status_code == 200
        alerts = r.json()["alerts"]
        types = {a["type"] for a in alerts}
        # Seed data has expired cert and delayed PO
        assert "certificate" in types
        assert "po_delayed" in types

    def test_pbg_ledger(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/dashboard/pbg-ledger", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert "rows" in d and "buckets" in d

    def test_approval_queue(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/dashboard/approval-queue", timeout=15)
        assert r.status_code == 200
        assert "groups" in r.json()

    def test_module_crud(self, admin_session):
        # Create test task
        payload = {"data": {"task_id": "TEST_ITER5_T", "task_title": "TEST_iter5",
                            "assigned_to": "x", "assigned_by": "y", "department": "Sales",
                            "priority": "Low", "status": "Not Started"}}
        r = admin_session.post(f"{BASE_URL}/api/modules/tasks/records", json=payload, timeout=15)
        assert r.status_code == 200
        rid = r.json()["id"]
        # Delete
        rd = admin_session.delete(f"{BASE_URL}/api/modules/tasks/records/{rid}", timeout=15)
        assert rd.status_code == 200

    def test_csv_template(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/modules/tasks/template", timeout=15)
        assert r.status_code == 200
        assert "task_title" in r.text or "Task Title" in r.text

    def test_ai_report_async(self, admin_session):
        r = admin_session.post(f"{BASE_URL}/api/ai/report/generate", timeout=15)
        assert r.status_code == 200
        job_id = r.json()["job_id"]
        # Status endpoint
        r2 = admin_session.get(f"{BASE_URL}/api/ai/report/status/{job_id}", timeout=15)
        assert r2.status_code == 200
        assert r2.json().get("status") in ("queued", "running", "done", "failed", "success")

    def test_ai_reports_list(self, admin_session):
        r = admin_session.get(f"{BASE_URL}/api/ai/reports", timeout=15)
        assert r.status_code == 200
        assert "reports" in r.json()
