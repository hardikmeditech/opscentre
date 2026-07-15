# HARDIK MEDITECH OPS CONTROL — PRD

## Original Problem Statement
Internal ERP/Ops platform for HARDIK MEDITECH — 12 roles, 18 modules, owner dashboard, AI weekly report, file uploads, activity logs. Deep navy blue + light grey/white design.

## User Choices
- Auth: JWT (custom email/password)
- AI LLM: Claude Sonnet 4.6 via Emergent Universal Key
- Files: Emergent Object Storage
- Email: SendGrid (env-gated, disabled until keys provided)
- WhatsApp: Meta WhatsApp Cloud API (env-gated, disabled until keys provided)
- Alert recipients: Owner + Dept Head + record's responsible_person
- Cron: nightly digest at 08:00 IST
- Colors: Deep Navy `#0F172A` + Light Grey/White `#F8FAFC`

## Architecture
- **Backend**: FastAPI + Motor(Mongo) + APScheduler + JWT + Emergent Object Storage + emergentintegrations(Claude Sonnet 4.6) + SendGrid + Meta Graph API (WhatsApp)
- **Frontend**: React 19 + react-router 7 + axios + Recharts + shadcn/UI + Manrope/DM Sans + PWA
- Generic CRUD `/api/modules/{module_key}/records` drives all 18 modules; schema in `modules_schema.py`
- Async AI job pattern: `POST /api/ai/report/generate` → job_id → poll `GET /api/ai/report/status/{job_id}`
- Nightly cron dispatches digest via WhatsApp + email

## What's been implemented

### v1 (2026-06-29) — MVP
- ✅ JWT auth (httpOnly + Bearer), 12 roles, RBAC
- ✅ All 18 modules with CRUD, search, filter, history, CSV export
- ✅ Staff Directory, File uploads → Object Storage
- ✅ Owner Dashboard: 8 KPIs, alerts, cert expiry buckets, expense trend, pipeline pie, tasks-by-person, dept load
- ✅ AI Weekly Report (Claude Sonnet 4.6) sections 1–9
- ✅ Activity Log, Demo seed

### v2 (2026-07-04) — 4 pending features
- ✅ Async AI Report job (kills Cloudflare 60s timeout)
- ✅ Bulk CSV Import per module with template
- ✅ Nightly WhatsApp + Email Digest (APScheduler @ 08:00 IST)
- ✅ Mobile-first PWA + Field Expense Capture (camera)

### v3 (2026-07-15) — Recommendations.pdf applied (9 module updates)
- ✅ **Monthly Expenses** — added 10 categories (GST, TDS, Telephone, Factory Tea, Water, Factory Rent, Security Charges, Transportation, Stationery, Maintenance) + `Approved By` field
- ✅ **Certificates** — restructured **certificate-wise** (was item-wise). 17 certificate types dropdown (ISO 9001, ISO 13485, CE, IEC 60601-1, IEC 60601-2, CDSCO, BIS, DGQA, FDA, TUV, NABL, MDR EU 2017/745, GMP, WHO-GMP, RoHS, REACH, Other). Fields: certificate_name, certificate_number, applies_to_products, issue_date, expiry_date, issuing_authority, renewal_reminder, status.
- ✅ **Production Sheet** — added Production Approval Date, Against Order No., Department/Party Name
- ✅ **Samples Received** — added Against Tender No.
- ✅ **Purchase Order Master** — added Agreement & Performance Security within 21 days, Agreement & PS Ack (file), PBG Expiry Date, PBG Pickup Reminder
- ✅ **Supply Sheet** — added Supply Receipt/Ack Copy (file), Supply Receipt Ack from Dept (file), Payment Status
- ✅ **New Tenders Published** — added Item Name, Qty/RC, Amendment
- ✅ **Tender Bidding Progress** — added Short Documents, Any Shortfall, Shortfall Reply Status
- ✅ **Tender Quoted Prices** — added HSN Code, Price Received from OEM, GST Rate; renamed basic_price → "Basic Quoted Price"
- ✅ **PBG expiry** now flows through: Dashboard KPI widget (Certificates & PBG), critical alerts feed, nightly digest (HTML + WhatsApp)

## Testing
- Iteration 1: 100% (core MVP)
- Iteration 2: 100% (4 new features + regression)
- Iteration 3: 100% (9 schema updates + full regression)

## Backlog (P1)
- Provide **SendGrid + Meta WhatsApp credentials** to activate live sending
- Approve WhatsApp template `hm_daily_digest` for outbound alerts outside 24h window
- Owner approval queue widget on dashboard (expenses/samples/engineer expense)

## Backlog (P2)
- Replace native date inputs with shadcn Calendar in module drawers
- Fix Recharts width(-1)/height(-1) initial-mount warnings (explicit min-height wrappers)
- Split `server.py` (~1050 lines) into routers/*
- Compound unique index on certificates (certificate_name, certificate_number) to prevent CSV import duplicates
- List title format `certificate_name — certificate_number` for cert cards
- MongoDB indexes on `data.pbg_expiry_date`, `data.expiry_date`, `data.closing_date`
- Schema-version marker to auto-refresh demo seed on module schema changes

## Next tasks list
1. Get SendGrid + Meta WhatsApp credentials + template approval → paste into `.env` → verify with test send
2. Deploy to production via Emergent one-click (10-15 min)
3. Optional polish: shadcn Calendar date picker + approval queue widget
