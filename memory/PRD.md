# HARDIK MEDITECH OPS CONTROL — PRD

## Original Problem Statement
Build a complete internal ERP/Operations Management Platform for HARDIK MEDITECH. Platform Name: HARDIK MEDITECH OPS CONTROL. A secure web-based platform where owner/management can see complete day-to-day working across purchase orders, supply, production, stock, tenders, procurement, expenses, sales, R&D, certificates, samples, engineers and staff task tracking. 12 user roles, 18 modules, owner dashboard with KPIs/alerts/charts, AI weekly review.

## User Choices (from kickoff)
- Auth: JWT (custom email/password)
- AI LLM: Claude Sonnet 4.6 via Emergent Universal Key
- Files: Emergent Object Storage
- Color: Deep Navy (#0F172A) + Light Grey/White (#F8FAFC)
- Logo: HM mark in deep blue & grey, tagline "Healthcare | Education | Defence"

## User Personas
- Owner / Admin — full access, dashboards, approvals, AI reports
- Department Head — broad access (currently equal to admin)
- Dispatch / Production / Procurement / Tender / Sales / Accounts / R&D / Store / Engineer / Staff — module-scoped

## Architecture
- Backend: FastAPI + Motor (MongoDB) + JWT (httpOnly cookies + Bearer fallback) + Emergent Object Storage + emergentintegrations (Claude Sonnet 4.6)
- Frontend: React 19 + react-router 7 + axios + Recharts + shadcn/UI + Manrope/DM Sans
- Generic CRUD pattern: `/api/modules/{module_key}/records` drives all 18 modules via `modules_schema.py`
- Activity log table tracks every create/update/delete
- Files stored in Emergent Object Storage; metadata in `db.files`

## What's been implemented (2026-06-29)
- ✅ JWT auth with httpOnly cookies + Bearer token + refresh endpoint
- ✅ Admin & 3 test users auto-seeded
- ✅ Staff CRUD (12 roles, dept, designation, active flag, password rotation)
- ✅ All 18 module schemas (PO Master, Supply Sheet, Tasks, Dispatch, Production, Expenses, Samples, Material Received, R&D, Sales, Products, Procurement Quotations, Tenders Published, Tender Bidding, Tender Quoted Prices, Certificates, Engineer Expense, Sales Conversion)
- ✅ Generic CRUD with search, status filter, history, CSV export
- ✅ Role-based access (sidebar filtered, server enforces)
- ✅ File uploads (multipart) → Emergent Object Storage; preview/download endpoint with cookie or `?auth=` token
- ✅ Owner Dashboard: 8 KPIs, alerts (cert expiry/delayed POs/tender closing), certificate expiry buckets (30/60/90), expense trend line chart, pipeline pie, tasks-by-person bar, dept-wise bar
- ✅ AI Weekly Report — Claude Sonnet 4.6 — sections 1–9 (Critical Alerts → Recommended Actions)
- ✅ Activity Log page (admin)
- ✅ Demo seed data so first load is meaningful
- ✅ Responsive (mobile-friendly with sidebar drawer)
- ✅ data-testid coverage for testing

## Backlog (P1)
- AI report: convert to background job + polling status so Cloudflare's ~60s edge timeout doesn't 502 on first generation. Optionally stream tokens via SSE.
- Per-module Pydantic validation (currently only schema metadata used in UI; backend accepts any shape)
- MongoDB text indexes for big modules to push search server-side
- Bell dropdown showing the alerts list (currently scrolls dashboard)
- Owner approval queue for expenses, engineer-expense, samples
- WhatsApp / email notifications on assigned tasks
- Dropdown master-data admin (categories, status options editable by admin)
- Mobile-first PWA shell for field engineers (expense capture with camera)

## Backlog (P2)
- Two-factor auth for admin
- Department-Head fine-grained scoping (currently has admin-level access)
- Per-record share/comments
- Dashboard widgets per role (each role gets a tailored landing)
- Bulk CSV import for each module

## Next tasks list
1. Background-job pattern for /api/ai/weekly-report (resolves Cloudflare 502 on first generate)
2. Bulk import (CSV) per module for migrations from spreadsheets
3. Mobile-first expense capture for field engineers
4. WhatsApp/Email notifications on critical alerts
