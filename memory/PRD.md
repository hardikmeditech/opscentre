# HARDIK MEDITECH OPS CONTROL — PRD

## Original Problem Statement
Internal ERP/Ops Management Platform. 12 roles, 18 modules, owner dashboard, AI weekly report, file uploads, activity logs. Deep navy blue + light grey/white design with HM branding (Healthcare | Education | Defence).

## User Choices (recorded on kickoff)
- Auth: JWT custom email/password
- AI LLM: Claude Sonnet 4.6 via Emergent Universal Key
- Files: Emergent Object Storage
- Email provider: SendGrid (env-gated; disabled until keys provided)
- WhatsApp provider: Meta WhatsApp Cloud API (env-gated; disabled until keys provided)
- Alert recipients: Owner + Dept Head + record's responsible_person
- Cron: nightly digest at 08:00 IST
- Colors: Deep Navy `#0F172A` + Light Grey/White `#F8FAFC`

## Architecture
- **Backend**: FastAPI + Motor(Mongo) + APScheduler + JWT + Emergent Object Storage + emergentintegrations(Claude Sonnet 4.6) + SendGrid SDK + Meta Graph API (WhatsApp)
- **Frontend**: React 19 + react-router 7 + axios + Recharts + shadcn/UI + Manrope/DM Sans + PWA (manifest + service worker)
- Generic CRUD `/api/modules/{module_key}/records` drives all 18 modules
- Async AI job pattern: `POST /api/ai/report/generate` → job_id → `GET /api/ai/report/status/{job_id}`
- Nightly cron dispatches alerts via WhatsApp + email to Owner/Dept-heads/responsible persons

## What's been implemented

### 2026-06-29 — MVP (v1)
- ✅ JWT auth (httpOnly cookies + Bearer), 12 roles, RBAC
- ✅ All 18 modules with schema, CRUD, search, filters, history, CSV export
- ✅ Staff Directory + Admin management
- ✅ File uploads → Emergent Object Storage
- ✅ Owner Dashboard: 8 KPIs, critical alerts, cert-expiry buckets, expense trend, pipeline pie, tasks-by-person, dept load
- ✅ AI Weekly Report (Claude Sonnet 4.6) sections 1–9
- ✅ Activity Log
- ✅ Demo seed data

### 2026-07-04 — v2 (4 pending features shipped)
- ✅ **Async AI Report background job** — `POST /api/ai/report/generate` → job_id + `GET /api/ai/report/status/{job_id}` polling. Frontend polls every 3s. Eliminates Cloudflare 60s edge timeout.
- ✅ **Bulk CSV Import per module** — downloadable template with hint row, upload dialog, validation errors surfaced. `GET /api/modules/{key}/template` + `POST /api/modules/{key}/import`.
- ✅ **Nightly WhatsApp + Email digest** — APScheduler cron (08:00 IST). Meta WhatsApp Cloud API + SendGrid. Providers env-gated; UI shows connection status; manual "Run Digest Now" button. Recipients = owner + dept_head + responsible_person names resolved against users.
- ✅ **Mobile-first PWA + Field Expense Capture** — manifest.json + service-worker.js (network-first for /api, cache-first for shell). Full-screen mobile route `/field/expense` with camera capture (`capture="environment"`), photo bill upload, sticky bottom submit, INR total.
- ✅ Legacy `/api/ai/weekly-report` deprecated (delegates to async job) — no more 502s.

## Testing
- Iteration 1 (2026-06-29): 100% on core flows.
- Iteration 2 (2026-07-04): 18/18 new-feature backend tests PASS, all 4 frontend flows verified end-to-end.

## Backlog (P1) — not yet built
- Provide **actual SendGrid + WhatsApp Meta credentials** to enable live sending (integration is ready)
- Approve **WhatsApp templates** in Meta Business Manager for outbound alerts outside 24h window
- Per-record share/comments on modules
- Owner approval queue widget (expenses + engineer-expense + samples)

## Backlog (P2)
- Split `server.py` (990 lines) into `routers/*` for maintainability
- Per-module Pydantic validation of `data` payloads
- Cleanup TTL on `ai_jobs` collection
- Recharts min-height fix for initial mount warning
- MongoDB text indexes on large module collections

## Next tasks list (for follow-up)
1. Ask user for SendGrid + Meta WhatsApp credentials → wire in `.env` → live testing
2. Add owner approval queue on dashboard
3. Split server.py into modular routers
4. Bulk-edit / bulk-delete UI in module tables
