# HARDIK MEDITECH OPS CONTROL — PRD

## Original Problem Statement
Internal ERP/Ops platform for HARDIK MEDITECH — 12 roles, 18 modules, owner dashboard, AI weekly report, file uploads, activity logs. Deep navy + light grey design.

## User Choices
- Auth: JWT (custom email/password)
- AI LLM: Claude Sonnet 4.6 via Emergent Universal Key
- Files: Emergent Object Storage
- Email: SendGrid (env-gated)
- **SMS + WhatsApp: Twilio** (replaced Meta WhatsApp Cloud API in iteration 5)
- Alert recipients: Owner + Dept Head + record's responsible_person
- Digest: nightly @ 08:00 IST · Urgent scan: every 30 min
- Admin email: `hardik.makker@gmail.com`

## Architecture
- Backend: FastAPI + Motor(Mongo) + APScheduler + JWT + Emergent Object Storage + emergentintegrations(Claude Sonnet 4.6) + SendGrid + Twilio (SMS + WhatsApp)
- Frontend: React 19 + react-router 7 + axios + Recharts + shadcn/UI + Manrope/DM Sans + PWA
- Generic CRUD `/api/modules/{module_key}/records` drives all 18 modules
- Async AI: `POST /api/ai/report/generate` → job_id → poll status
- 2 scheduler jobs: `daily-digest` (cron) + `urgent-scan` (interval, dedup via db.urgent_alerts_sent)

## What's been implemented

### v1 (2026-06-29) — MVP
JWT auth, 12 roles, 18 modules with CRUD, dashboard KPIs, AI Weekly Report, activity log, file uploads.

### v2 (2026-07-04)
Async AI job, Bulk CSV Import, Nightly digest scheduler, Mobile-first PWA + Field Expense capture.

### v3 (2026-07-15) — Recommendations.pdf
9 module schema updates (expenses categories +Approved By, certificates certificate-wise, production/samples/PO/supply/tenders new fields). PBG flow through dashboard + alerts + digest.

### v4 (2026-07-27) — Autonomous
PBG Recovery Ledger at `/pbg-ledger`, Owner Approval Queue widget on dashboard.

### v5 (2026-07-31) — Twilio Integration
- ✅ **Replaced Meta WhatsApp with Twilio** (SMS + WhatsApp via unified Twilio Messages API)
- ✅ **Twilio SMS** channel added (send_sms in notifications.py)
- ✅ **Twilio WhatsApp** for both free-form text (24h window) and template messages (content_sid)
- ✅ **Real-time urgent-alerts scanner** — new APScheduler IntervalTrigger every 30 min, dispatches SMS+WhatsApp for: newly expired certs, tenders closing in 24h, POs delayed >7 days, expired PBGs. Dedup via `db.urgent_alerts_sent` (unique index on `key`).
- ✅ Notification Center UI updated — 3 provider cards, "Run Urgent Scan Now" button, SMS in test-channel dropdown, dual next-run display (digest + urgent scan)
- ✅ Admin email migrated: `admin@hardikmeditech.com` → `hardik.makker@gmail.com` (on first startup after change, legacy admin record is renamed automatically)

### v6 (2026-08-17) — Site Access Gate + Code Quality
- ✅ **Site-wide HTTP Basic Auth gate** (`/app/backend/site_gate.py`) — browser-native password popup shown BEFORE login page loads
- ✅ FastAPI `SiteGateMiddleware` blocks every `/api/*` request until valid signed cookie or Basic Auth credentials pass
- ✅ Endpoints: `GET /api/gate/status`, `GET /api/gate/enter?next=`, `POST /api/gate/logout`
- ✅ HMAC-SHA256 signed cookie `hm_site_gate` (7-day lifetime, HttpOnly, Secure, SameSite=lax)
- ✅ Frontend `<SiteGate>` root component redirects unauth'd visitors to `/api/gate/enter` for the native popup
- ✅ Env vars: `SITE_ACCESS_USER` / `SITE_ACCESS_PASSWORD` (auto-disabled if password blank)
- ✅ **Code Quality pass 1**: fixed `dept` shadowing in `dashboard_kpis()`; replaced array-index React keys in DashboardPage alerts + Pie Cell, FileUploader, CsvImportButton with stable IDs; annotated intentional mount-only useEffect/useCallback hooks (SiteGate, DashboardPage, ModulePage, AppLayout×2, auth.jsx) with explanatory comments
- ✅ **Code Quality pass 2**: new `/app/frontend/src/lib/logger.js` with `devWarn`/`devError` helpers; replaced all 5 runtime `console.*` calls (api.js, auth.jsx×2, SiteGate.jsx, AIReportPage.jsx) with the guarded helpers so production builds emit zero diagnostic output. False-positives verified & noted: AIReportPage XSS already sanitized via DOMPurify; `urgent_alerts.py:15` uses `is not None` which is the correct Python idiom; hook-deps eslint rule already enabled as `warn` in craco.config.js with zero warnings currently.

## Testing
Iteration 1–5: all 100% pass. v6 gate verified via curl matrix (401 without creds, 302+Set-Cookie with creds, cookie survives subsequent /api/* calls, status endpoint reflects state).

## Environment Variables (add to `/app/backend/.env` when credentials ready)
```
SENDGRID_API_KEY=""
SENDGRID_SENDER=""
TWILIO_ACCOUNT_SID=""
TWILIO_AUTH_TOKEN=""
TWILIO_SMS_FROM="+1XXXXXXXXXX"                # Twilio SMS number
TWILIO_WHATSAPP_FROM="whatsapp:+14155238886"  # Twilio Sandbox or approved WA number
TWILIO_WHATSAPP_CONTENT_SID=""                # Optional: HXxxx template SID for outside-24h
SITE_ACCESS_USER="hardik"                     # v6 site gate — leave PASSWORD blank to disable gate
SITE_ACCESS_PASSWORD="Hardik@Meditech2026"
```

## Backlog (P1)
- Paste Twilio credentials → verify SMS + WhatsApp delivery via test-send
- Register a Twilio Content template (for messages outside 24h WhatsApp window)
- Deploy to production via Emergent

## Backlog (P2)
- Replace native date inputs with shadcn Calendar
- Split `server.py` (~1250 lines) into `routers/*`
- MongoDB partial indexes on `data.pbg_expiry_date`, `data.expiry_date`, `data.closing_date`
- Custom TTL on `urgent_alerts_sent` (e.g. 30 days) to allow re-notify on truly stale items
- Owner approval queue: WhatsApp notify on approve/reject
