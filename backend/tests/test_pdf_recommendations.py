"""Iteration 3 — Tests for the 9 module schema changes from Recommendations.pdf.

Coverage:
- /api/meta/modules — validates new fields on each of 9 modules
- Certificates module: certificate-wise fields, 17 options, template & import
- Purchase Orders: new PBG fields (agreement_ps_within_21d, agreement_ps_ack, pbg_expiry_date, pbg_pickup_reminder)
- Supply Sheet: new fields (supply_receipt_copy, supply_receipt_ack_from_dept, payment_status)
- Production: new fields (production_approval_date, against_order_no, department_party)
- Samples: against_tender_no
- Expenses: expanded categories + approved_by
- Tenders published: item_name, qty_rc, amendment, closing_date label update
- Tender bidding: short_documents, any_shortfall, shortfall_reply_status
- Tender quoted prices: hsn_code, oem_price, gst_rate, basic_price label
- Dashboard KPIs: pbg key
- Dashboard alerts: pbg alerts from seeded PO/2026/002
- CRUD: create cert & PO with new fields, verify persistence
- Notifications digest: pbg_expiring section counts
- AI async job still works
"""
import os
import io
import time
import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE_URL}/api"
ADMIN = ("admin@hardikmeditech.com", "Admin@123")


def h(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(scope="session")
def admin_token():
    r = requests.post(f"{API}/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def modules_meta(admin_token):
    r = requests.get(f"{API}/meta/modules", headers=h(admin_token), timeout=15)
    assert r.status_code == 200, r.text
    data = r.json()
    return {m["key"]: m for m in data["modules"]}


def _field_map(mod):
    return {f["key"]: f for f in mod["fields"]}


# ==================== SCHEMA VALIDATION ====================
class TestCertificatesSchema:
    def test_certificate_wise_fields_present(self, modules_meta):
        assert "certificates" in modules_meta
        fm = _field_map(modules_meta["certificates"])
        # Required new/updated fields
        for key in [
            "certificate_name", "certificate_number", "applies_to_products",
            "issue_date", "expiry_date", "issuing_authority", "renewal_reminder",
            "status", "remarks", "attachments"
        ]:
            assert key in fm, f"certificate field missing: {key}"

    def test_certificate_no_legacy_fields(self, modules_meta):
        fm = _field_map(modules_meta["certificates"])
        # Legacy fields removed
        for key in ["product_name", "model_no", "required_certs", "available_certs"]:
            assert key not in fm, f"legacy field '{key}' still present in certificates schema"

    def test_certificate_name_select_options(self, modules_meta):
        fm = _field_map(modules_meta["certificates"])
        cn = fm["certificate_name"]
        assert cn["type"] == "select"
        expected = ["ISO 9001", "ISO 13485", "CE", "IEC 60601-1", "IEC 60601-2",
                    "CDSCO", "BIS", "DGQA", "FDA", "TUV", "NABL", "MDR EU 2017/745",
                    "GMP", "WHO-GMP", "RoHS", "REACH", "Other"]
        assert cn.get("options") == expected, f"got: {cn.get('options')}"
        assert len(cn["options"]) == 17


class TestPurchaseOrdersSchema:
    def test_new_pbg_fields(self, modules_meta):
        fm = _field_map(modules_meta["purchase_orders"])
        for key in ["agreement_ps_within_21d", "agreement_ps_ack", "pbg_expiry_date", "pbg_pickup_reminder"]:
            assert key in fm, f"PO field missing: {key}"
        # agreement select options
        aps = fm["agreement_ps_within_21d"]
        assert aps["type"] == "select"
        assert set(aps["options"]) == {"Yes", "No", "Pending", "Not Applicable"}
        assert fm["agreement_ps_ack"]["type"] == "attachments"
        assert fm["pbg_expiry_date"]["type"] == "date"
        assert fm["pbg_pickup_reminder"]["type"] == "date"


class TestSupplySheetSchema:
    def test_new_supply_fields(self, modules_meta):
        fm = _field_map(modules_meta["supply_sheet"])
        assert "supply_receipt_copy" in fm and fm["supply_receipt_copy"]["type"] == "attachments"
        assert "supply_receipt_ack_from_dept" in fm and fm["supply_receipt_ack_from_dept"]["type"] == "attachments"
        assert "payment_status" in fm and fm["payment_status"]["type"] == "status"
        assert set(fm["payment_status"]["options"]) == {"Pending", "Partial", "Paid"}


class TestProductionSchema:
    def test_new_production_fields(self, modules_meta):
        fm = _field_map(modules_meta["production"])
        assert fm["production_approval_date"]["type"] == "date"
        assert fm["against_order_no"]["type"] == "text"
        assert fm["department_party"]["type"] == "text"


class TestSamplesSchema:
    def test_new_samples_field(self, modules_meta):
        fm = _field_map(modules_meta["samples"])
        assert "against_tender_no" in fm and fm["against_tender_no"]["type"] == "text"


class TestExpensesSchema:
    def test_expanded_categories_and_approved_by(self, modules_meta):
        fm = _field_map(modules_meta["expenses"])
        opts = set(fm["category"]["options"])
        for req in ["GST", "TDS", "Telephone Expense", "Factory Tea Expense",
                    "Water Expense", "Factory Rent", "Security Charges",
                    "Transportation Charges", "Stationery", "Maintenance"]:
            assert req in opts, f"missing expense category: {req}"
        assert "approved_by" in fm and fm["approved_by"]["type"] == "text"


class TestTendersPublishedSchema:
    def test_new_tender_fields(self, modules_meta):
        fm = _field_map(modules_meta["tenders_published"])
        assert fm["item_name"]["type"] == "text"
        assert fm["qty_rc"]["type"] == "text"
        assert fm["amendment"]["type"] == "textarea"
        # closing_date label updated
        assert fm["closing_date"]["label"] == "Due Date / Closing Date"


class TestTenderBiddingSchema:
    def test_new_bidding_fields(self, modules_meta):
        fm = _field_map(modules_meta["tender_bidding"])
        assert fm["short_documents"]["type"] == "textarea"
        ash = fm["any_shortfall"]
        assert ash["type"] == "select"
        assert set(ash["options"]) == {"Yes", "No"}
        assert fm["shortfall_reply_status"]["type"] == "status"


class TestTenderQuotedPricesSchema:
    def test_new_quoted_price_fields(self, modules_meta):
        fm = _field_map(modules_meta["tender_quoted_prices"])
        assert fm["hsn_code"]["type"] == "text"
        assert fm["oem_price"]["type"] == "currency"
        assert fm["oem_price"]["label"] == "Price Received from OEM"
        assert fm["gst_rate"]["type"] == "text"
        assert "%" in fm["gst_rate"]["label"]
        assert fm["basic_price"]["label"] == "Basic Quoted Price"


# ==================== KPIs & ALERTS ====================
class TestDashboardKPIs:
    def test_pbg_key_present(self, admin_token):
        r = requests.get(f"{API}/dashboard/kpis", headers=h(admin_token), timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "pbg" in d
        assert set(d["pbg"].keys()) >= {"expired", "in_30d", "in_60d"}
        # certificates block still there
        assert "certificates" in d
        assert set(d["certificates"].keys()) >= {"expired", "in_30d", "in_60d", "in_90d"}

    def test_pbg_bucket_counts_from_seed(self, admin_token):
        # Seed has PO/2026/002 with pbg_expiry ~18d and PO/2026/001 with ~180d
        r = requests.get(f"{API}/dashboard/kpis", headers=h(admin_token), timeout=30)
        d = r.json()
        # in_30d must be >=1 (from PO/2026/002)
        assert d["pbg"]["in_30d"] >= 1


class TestDashboardAlerts:
    def test_pbg_alert_present(self, admin_token):
        r = requests.get(f"{API}/dashboard/alerts", headers=h(admin_token), timeout=30)
        assert r.status_code == 200, r.text
        alerts = r.json()["alerts"]
        pbg_alerts = [a for a in alerts if a.get("type") == "pbg"]
        assert len(pbg_alerts) >= 1, f"expected >=1 pbg alert, got: {alerts}"
        # Check title format
        a = pbg_alerts[0]
        assert "PBG" in a["title"]
        assert a["severity"] in ("warning", "danger")
        assert a["module"] == "purchase_orders"


# ==================== CRUD with new fields ====================
class TestCertificateCRUD:
    def test_create_certificate_and_persist(self, admin_token):
        payload = {
            "data": {
                "certificate_name": "ISO 9001",
                "certificate_number": "TEST_X-001",
                "expiry_date": "2027-01-01",
                "issuing_authority": "BSI",
                "status": "Active",
            }
        }
        r = requests.post(f"{API}/modules/certificates/records", headers=h(admin_token), json=payload, timeout=15)
        assert r.status_code == 200, r.text
        rec_id = r.json()["id"]

        # verify via GET list
        r2 = requests.get(f"{API}/modules/certificates/records?q=TEST_X-001", headers=h(admin_token), timeout=15)
        assert r2.status_code == 200
        items = r2.json()["items"]
        found = [i for i in items if i["id"] == rec_id]
        assert found, "created cert not returned in list"
        assert found[0]["data"]["certificate_name"] == "ISO 9001"
        assert found[0]["data"]["certificate_number"] == "TEST_X-001"
        # cleanup
        requests.delete(f"{API}/modules/certificates/records/{rec_id}", headers=h(admin_token), timeout=15)


class TestPurchaseOrderCRUD:
    def test_create_po_with_pbg_fields(self, admin_token):
        payload = {
            "data": {
                "po_number": "TEST_PO/2026/999",
                "po_date": "2026-01-01",
                "buyer_name": "TEST Buyer",
                "product_name": "TEST Product",
                "agreement_ps_within_21d": "Yes",
                "pbg_expiry_date": "2027-06-01",
                "pbg_pickup_reminder": "2027-05-01",
                "status": "New",
            }
        }
        r = requests.post(f"{API}/modules/purchase_orders/records", headers=h(admin_token), json=payload, timeout=15)
        assert r.status_code == 200, r.text
        rec_id = r.json()["id"]

        r2 = requests.get(f"{API}/modules/purchase_orders/records?q=TEST_PO/2026/999", headers=h(admin_token), timeout=15)
        items = r2.json()["items"]
        found = [i for i in items if i["id"] == rec_id]
        assert found
        d = found[0]["data"]
        assert d["agreement_ps_within_21d"] == "Yes"
        assert d["pbg_expiry_date"] == "2027-06-01"
        assert d["pbg_pickup_reminder"] == "2027-05-01"
        requests.delete(f"{API}/modules/purchase_orders/records/{rec_id}", headers=h(admin_token), timeout=15)


# ==================== CSV Template + Import for certificates ====================
class TestCertificatesCsvTemplate:
    def test_template_has_new_headers(self, admin_token):
        r = requests.get(f"{API}/modules/certificates/template", headers=h(admin_token), timeout=15)
        assert r.status_code == 200
        header = r.text.strip().splitlines()[0]
        for lbl in ["Certificate Name", "Certificate Number", "Issue Date",
                    "Expiry Date", "Issuing Authority", "Renewal Reminder"]:
            assert lbl in header, f"missing header '{lbl}' — actual: {header}"

    def test_import_certificates(self, admin_token):
        csv_body = (
            "Certificate Name,Certificate Number,Expiry Date\n"
            "CE,TEST_CE-999,2027-12-31\n"
            "BIS,TEST_BIS-777,2026-12-31\n"
        )
        files = {"file": ("certs.csv", io.BytesIO(csv_body.encode()), "text/csv")}
        r = requests.post(f"{API}/modules/certificates/import",
                          headers=h(admin_token), files=files, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["inserted"] == 2, d

        # verify persistence
        r2 = requests.get(f"{API}/modules/certificates/records?q=TEST_CE-999", headers=h(admin_token), timeout=15)
        items = r2.json()["items"]
        assert any(i["data"].get("certificate_number") == "TEST_CE-999" for i in items)

        # cleanup
        for prefix in ("TEST_CE-999", "TEST_BIS-777"):
            r3 = requests.get(f"{API}/modules/certificates/records?q={prefix}", headers=h(admin_token))
            for i in r3.json().get("items", []):
                requests.delete(f"{API}/modules/certificates/records/{i['id']}",
                                headers=h(admin_token), timeout=10)


# ==================== Notifications digest with PBG ====================
class TestDigestPBG:
    def test_trigger_digest_includes_pbg(self, admin_token):
        r = requests.post(f"{API}/notifications/trigger-digest", headers=h(admin_token), timeout=30)
        assert r.status_code == 200
        assert r.json().get("ok") is True
        # wait for background task
        time.sleep(4)
        r2 = requests.get(f"{API}/notifications/log?limit=5", headers=h(admin_token), timeout=15)
        assert r2.status_code == 200
        log = r2.json()["log"]
        assert isinstance(log, list) and len(log) >= 1
        entry = log[0]
        assert "alerts" in entry
        # pbg_expiring section must exist (list, possibly non-empty since seed has PO/2026/002)
        assert "pbg_expiring" in entry["alerts"], f"pbg_expiring missing in log entry: {list(entry['alerts'].keys())}"
        assert len(entry["alerts"]["pbg_expiring"]) >= 1


# ==================== AI async report still works ====================
class TestAIReportStillWorks:
    def test_generate_and_poll_report(self, admin_token):
        r = requests.post(f"{API}/ai/report/generate", headers=h(admin_token), timeout=30)
        assert r.status_code == 200, r.text
        job_id = r.json()["job_id"]

        # Poll for up to 3 minutes
        deadline = time.time() + 180
        last = None
        while time.time() < deadline:
            time.sleep(4)
            rs = requests.get(f"{API}/ai/report/status/{job_id}", headers=h(admin_token), timeout=20)
            if rs.status_code != 200:
                continue
            last = rs.json()
            if last.get("status") in ("done", "failed"):
                break
        assert last is not None
        assert last.get("status") == "done", f"final status: {last}"
        md = last["result"].get("report_markdown", "")
        # spot-check a few section headings
        assert "## 1. Critical Alerts" in md
        # sections 1-9 should be present
        for n in range(1, 10):
            assert f"## {n}." in md, f"missing section {n} in report markdown"
