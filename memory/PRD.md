# HARDIK MEDITECH OPS CONTROL — PRD

## Original Problem Statement
Internal ERP/Ops platform for HARDIK MEDITECH — 12 roles, 18 modules, owner dashboard, AI weekly report, file uploads, activity logs. Deep navy + light grey design.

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
- Backend: FastAPI + Motor(Mongo) + APScheduler + JWT + Emergent Object Storage + emergentintegrations(Claude Sonnet 4.6) + SendGrid + Meta Graph API
- Frontend: React 19 + react-router 7 + axios + Recharts + shadcn/UI + Manrope/DM Sans + PWA
- Generic CRUD `/api/modules/{module_key}/records` drives all 18 modules; schema in `modules_schema.py`
- Async AI: `POST /api/ai/report/generate` → job_id → poll status
- Nightly cron: WhatsApp + email digest with owner + dept heads + responsible persons

## What's been implemented

### v1 (2026-06-29) — MVP
- JWT auth (httpOnly + Bearer), 12 roles, RBAC
- All 18 modules with CRUD, search, filter, history, CSV export
- Staff Directory, File uploads → Object Storage
- Owner Dashboard: 8 KPIs, alerts, cert-expiry buckets, expense trend, pipeline pie, tasks-by-person, dept load
- AI Weekly Report (Claude Sonnet 4.6) sections 1–9
- Activity Log, Demo seed

### v2 (2026-07-04) — 4 pending features
- Async AI Report job (kills Cloudflare 60s timeout)
- Bulk CSV Import per module with template
- Nightly WhatsApp + Email Digest (APScheduler @ 08:00 IST)
- Mobile-first PWA + Field Expense Capture (camera)

### v3 (2026-07-15) — Recommendations.pdf (9 module updates)
- Monthly Expenses: +10 categories +Approved By
- Certificates: restructured certificate-wise (17 types)
- Production: +Approval Date, Against Order No., Dept/Party
- Samples: +Against Tender No.
- PO Master: +Agreement & PS within 21d, PBG Expiry, PBG Pickup Reminder
- Supply Sheet: +Receipt Copy, Ack from Dept, Payment Status
- Tenders Published: +Item Name, Qty/RC, Amendment
- Tender Bidding: +Short Documents, Any Shortfall, Shortfall Reply
- Tender Quoted Prices: +HSN Code, Price from OEM, GST Rate
- PBG data flows through Dashboard widget + alerts + digest

### v4 (2026-07-27) — Autonomous continuation
- ✅ **PBG Recovery Ledger** (`/pbg-ledger`) — sortable ledger of all POs by PBG expiry, with Frozen Capital estimate (10% of contract value), time-bucket badges, search, filter, CSV export. Available to all roles.
- ✅ **Owner Approval Queue widget** on dashboard — pending records across expenses, engineer_expense, samples, R&D, procurement_quotations. Inline approve/reject with optional note. Sets `approved_by` for financial modules. Admin-only decisions.

## Testing
- Iteration 1–4: all 100% pass

## Backlog (P1)
- Provide SendGrid + Meta WhatsApp credentials + approved template `hm_daily_digest` for live alerts
- Deploy to production

## Backlog (P2)
- Replace native date inputs with shadcn Calendar picker
- Fix Recharts width(-1)/height(-1) initial-mount warnings
- Split `server.py` (~1180 lines) into routers/*
- Compound unique index on certificates (name, number) to prevent CSV import duplicates
- MongoDB indexes on `data.pbg_expiry_date`, `data.expiry_date`, `data.closing_date`
- Explicit PBG amount field on POs (currently estimated at 10%)
- Approval workflow email/WhatsApp notify on approve/reject

## Next tasks
1. Live-wire notifications (needs user credentials)
2. Deploy via Emergent one-click
3. Polish: shadcn Calendar + refine PBG amount field
