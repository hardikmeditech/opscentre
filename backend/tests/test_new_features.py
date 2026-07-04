"""HARDIK MEDITECH OPS CONTROL — Tests for new features (iteration 2).

Coverage:
- Notifications: status, test, trigger-digest, log (email/whatsapp providers un-configured -> no-op)
- CSV import + template (expenses, purchase_orders)
- AI async job: /api/ai/report/generate + /api/ai/report/status/{job_id}
- RBAC on new admin-only endpoints
- PWA manifest & service-worker delivery
"""
import io
import os
import time
import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api"
LOCAL_API = "http://localhost:8001/api"  # for calls that exceed CF edge budget

ADMIN = ("admin@hardikmeditech.com", "Admin@123")
SALES = ("sales@hardikmeditech.com", "Test@123")


def _login(email, password, base=API):
    r = requests.post(f"{base}/auth/login", json={"email": email, "password": password}, timeout=30)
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


def h(t):
    return {"Authorization": f"Bearer {t}"}


# ==================== NOTIFICATIONS ====================
class TestNotifications:
    def test_status_admin(self, admin_token):
        r = requests.get(f"{API}/notifications/status", headers=h(admin_token), timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "email" in d and "whatsapp" in d
        # env vars are empty -> not configured
        assert d["email"]["configured"] is False
        assert d["whatsapp"]["configured"] is False
        # scheduler populated
        assert d.get("next_digest_run"), "next_digest_run should be an ISO timestamp"

    def test_status_non_admin_forbidden(self, sales_token):
        r = requests.get(f"{API}/notifications/status", headers=h(sales_token), timeout=15)
        assert r.status_code == 403

    def test_test_email_not_configured(self, admin_token):
        r = requests.post(
            f"{API}/notifications/test",
            headers=h(admin_token),
            json={"channel": "email", "to": "x@example.com", "message": "hi"},
            timeout=15,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["ok"] is False
        assert d["provider"] == "sendgrid"
        assert d["info"] == "not_configured"

    def test_test_whatsapp_not_configured(self, admin_token):
        r = requests.post(
            f"{API}/notifications/test",
            headers=h(admin_token),
            json={"channel": "whatsapp", "to": "+911111111111", "message": "hi"},
            timeout=15,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["ok"] is False
        assert d["provider"] == "whatsapp"
        assert d["info"] == "not_configured"

    def test_test_bad_channel_400(self, admin_token):
        r = requests.post(
            f"{API}/notifications/test",
            headers=h(admin_token),
            json={"channel": "sms", "to": "x", "message": "hi"},
            timeout=15,
        )
        assert r.status_code == 400

    def test_test_missing_fields_400(self, admin_token):
        r = requests.post(f"{API}/notifications/test", headers=h(admin_token), json={}, timeout=15)
        assert r.status_code == 400

    def test_trigger_digest_admin(self, admin_token):
        r = requests.post(f"{API}/notifications/trigger-digest", headers=h(admin_token), timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert d.get("ok") is True
        assert "Digest" in d.get("info", "")
        # Wait for the background task (short — no external HTTP calls since disabled)
        time.sleep(3)
        r2 = requests.get(f"{API}/notifications/log", headers=h(admin_token), timeout=15)
        assert r2.status_code == 200
        log = r2.json()["log"]
        assert isinstance(log, list) and len(log) >= 1
        entry = log[0]
        assert entry["total_alerts"] > 0, f"expected demo seed alerts > 0, got {entry}"
        # Recipients: admin user should be listed
        emails = entry.get("recipients", {}).get("emails", [])
        assert ADMIN[0].lower() in [e.lower() for e in emails]
        # Since providers disabled, individual email results have ok=False & info=not_configured
        for res in entry.get("email_results", []):
            assert res.get("ok") is False
            assert res.get("info") == "not_configured"

    def test_trigger_digest_non_admin(self, sales_token):
        r = requests.post(f"{API}/notifications/trigger-digest", headers=h(sales_token), timeout=15)
        assert r.status_code == 403


# ==================== CSV TEMPLATE + IMPORT ====================
class TestCsvTemplate:
    def test_template_purchase_orders(self, admin_token):
        r = requests.get(f"{API}/modules/purchase_orders/template", headers=h(admin_token), timeout=15)
        assert r.status_code == 200
        assert "text/csv" in r.headers.get("content-type", "")
        text = r.text
        # first line is header labels; second is hint row
        lines = text.strip().splitlines()
        assert len(lines) >= 2
        header = lines[0]
        assert "PO Number" in header
        assert "PO Date" in header
        assert "Department" in header

    def test_template_expenses_headers(self, admin_token):
        r = requests.get(f"{API}/modules/expenses/template", headers=h(admin_token), timeout=15)
        assert r.status_code == 200
        assert "text/csv" in r.headers.get("content-type", "")
        header = r.text.strip().splitlines()[0]
        # expenses module fields  (labels)
        for lbl in ("Month", "Category", "Amount"):
            assert lbl in header, f"missing '{lbl}' in template header: {header}"


class TestCsvImport:
    def test_import_expenses_valid(self, admin_token):
        # Use field keys directly (parse_csv_upload accepts labels OR keys)
        csv_body = (
            "month,category,amount,status,remarks\n"
            "2026-07,Salary,100000,Pending,TEST_row_salary\n"
            "2026-07,Rent,50000,Pending,TEST_row_rent\n"
        )
        files = {"file": ("expenses.csv", io.BytesIO(csv_body.encode()), "text/csv")}
        r = requests.post(
            f"{API}/modules/expenses/import",
            headers=h(admin_token),
            files=files,
            timeout=30,
        )
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["inserted"] == 2, d
        assert d["skipped"] <= 1
        assert d["errors"] == [] or isinstance(d["errors"], list)
        # verify persistence via GET
        r2 = requests.get(f"{API}/modules/expenses/records?q=TEST_row_salary", headers=h(admin_token), timeout=15)
        assert r2.status_code == 200
        items = r2.json()["items"]
        assert any(i["data"].get("remarks") == "TEST_row_salary" for i in items)
        # created_by set
        rec = next(i for i in items if i["data"].get("remarks") == "TEST_row_salary")
        assert rec.get("created_by") == ADMIN[0]
        # NOTE: `imported_via_csv` flag is persisted in Mongo but not exposed by list_records
        # cleanup
        for i in items:
            requests.delete(f"{API}/modules/expenses/records/{i['id']}", headers=h(admin_token), timeout=10)
        # cleanup rent row
        r3 = requests.get(f"{API}/modules/expenses/records?q=TEST_row_rent", headers=h(admin_token))
        for i in r3.json().get("items", []):
            requests.delete(f"{API}/modules/expenses/records/{i['id']}", headers=h(admin_token), timeout=10)

    def test_import_expenses_missing_required(self, admin_token):
        # 'category' is required in expenses schema
        csv_body = (
            "month,category,amount,status,remarks\n"
            "2026-08,Salary,100000,Pending,TEST_valid_row\n"
            "2026-08,,50000,Pending,TEST_bad_row\n"
        )
        files = {"file": ("expenses_bad.csv", io.BytesIO(csv_body.encode()), "text/csv")}
        r = requests.post(
            f"{API}/modules/expenses/import",
            headers=h(admin_token),
            files=files,
            timeout=30,
        )
        assert r.status_code == 200, r.text
        d = r.json()
        # valid row should still be inserted
        assert d["inserted"] == 1, d
        assert len(d["errors"]) >= 1
        # cleanup
        r2 = requests.get(f"{API}/modules/expenses/records?q=TEST_valid_row", headers=h(admin_token))
        for i in r2.json().get("items", []):
            requests.delete(f"{API}/modules/expenses/records/{i['id']}", headers=h(admin_token), timeout=10)


# ==================== AI ASYNC JOB ====================
class TestAIAsyncJob:
    def test_non_admin_blocked(self, sales_token):
        r = requests.post(f"{API}/ai/report/generate", headers=h(sales_token), timeout=15)
        assert r.status_code == 403

    def test_generate_and_poll(self, admin_token):
        # Kick off via public API (fast — background task)
        r = requests.post(f"{API}/ai/report/generate", headers=h(admin_token), timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "job_id" in d and d.get("status") == "queued"
        job_id = d["job_id"]

        # Poll status every 3s up to 3 min
        deadline = time.time() + 180
        last = None
        while time.time() < deadline:
            time.sleep(3)
            rs = requests.get(f"{API}/ai/report/status/{job_id}", headers=h(admin_token), timeout=20)
            if rs.status_code != 200:
                continue
            last = rs.json()
            if last.get("status") in ("done", "failed"):
                break
        assert last is not None
        assert last.get("status") == "done", f"final status: {last}"
        assert "result" in last and last["result"]
        md = last["result"].get("report_markdown", "")
        assert "## 1. Critical Alerts" in md, "missing '## 1. Critical Alerts' section"

        # Verify a new entry appears in list
        r2 = requests.get(f"{API}/ai/reports", headers=h(admin_token), timeout=20)
        assert r2.status_code == 200
        reports = r2.json()["reports"]
        assert len(reports) >= 1

    def test_status_unknown_job_404(self, admin_token):
        r = requests.get(f"{API}/ai/report/status/does-not-exist", headers=h(admin_token), timeout=15)
        assert r.status_code == 404


# ==================== PWA ====================
class TestPWA:
    def test_manifest(self):
        r = requests.get(f"{BASE_URL}/manifest.json", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["name"] == "HARDIK MEDITECH OPS CONTROL"
        assert d["display"] == "standalone"
        assert d["theme_color"] == "#0f172a"

    def test_service_worker(self):
        r = requests.get(f"{BASE_URL}/service-worker.js", timeout=15)
        assert r.status_code == 200
        # Content-type is JS-ish
        ct = r.headers.get("content-type", "")
        assert "javascript" in ct or "text" in ct, ct
        assert "serviceWorker" in r.text or "self.addEventListener" in r.text

    def test_index_meta_and_manifest_link(self):
        r = requests.get(f"{BASE_URL}/", timeout=15)
        assert r.status_code == 200
        body = r.text
        assert "apple-mobile-web-app-capable" in body
        assert "manifest.json" in body
