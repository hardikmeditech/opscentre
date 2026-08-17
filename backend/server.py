"""HARDIK MEDITECH OPS CONTROL — FastAPI backend."""
from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

import os
import io
import csv
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Any, Dict

from fastapi import FastAPI, APIRouter, HTTPException, Request, Response, Depends, UploadFile, File, Query, BackgroundTasks
from fastapi.responses import StreamingResponse
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, EmailStr, Field
from bson import ObjectId

from auth_utils import (
    hash_password, verify_password,
    create_access_token, create_refresh_token,
    set_auth_cookies, clear_auth_cookies,
    get_current_user, require_admin,
    get_jwt_secret,
)
import jwt as pyjwt
from modules_schema import MODULES, ROLES, ROLE_LABELS, ROLE_ACCESS, has_module_access, get_modules_for_role
from storage_utils import init_storage, put_object, get_object
from ai_brain import generate_weekly_report
from ai_jobs import create_job as ai_create_job, run_job as ai_run_job, get_job as ai_get_job
from notifications import provider_status, send_email_sendgrid, send_whatsapp_text, send_sms
from alerts_dispatch import dispatch_daily_digest, collect_alerts
from scheduler import start_scheduler, stop_scheduler, next_run, next_urgent_run
from csv_utils import build_template_csv, parse_csv_upload
from urgent_alerts import scan_and_dispatch as urgent_scan_and_dispatch
from site_gate import SiteGateMiddleware, router as site_gate_router, gate_enabled

# -- Logging
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("hm-ops")

# -- DB
mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

APP_NAME = os.environ.get("APP_NAME", "hardik-meditech-ops")

# -- App
app = FastAPI(title="HARDIK MEDITECH OPS CONTROL")
app.state.db = db

api = APIRouter(prefix="/api")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def serialize_user(u: dict) -> dict:
    return {
        "id": str(u["_id"]) if "_id" in u else u.get("id"),
        "email": u.get("email"),
        "name": u.get("name"),
        "role": u.get("role"),
        "designation": u.get("designation"),
        "department": u.get("department"),
        "phone": u.get("phone"),
        "joining_date": u.get("joining_date"),
        "reporting_manager": u.get("reporting_manager"),
        "active": u.get("active", True),
        "created_at": u.get("created_at"),
    }


# =============== Health =================
@api.get("/")
async def root():
    return {"app": "HARDIK MEDITECH OPS CONTROL", "ok": True}


# =============== AUTH =================
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


@api.post("/auth/login")
async def login(payload: LoginRequest, response: Response):
    email = payload.email.lower().strip()
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.get("active", True):
        raise HTTPException(status_code=403, detail="Account is inactive")
    uid = str(user["_id"])
    access = create_access_token(uid, user["email"], user["role"])
    refresh = create_refresh_token(uid)
    set_auth_cookies(response, access, refresh)
    return {"user": serialize_user(user), "access_token": access}


@api.post("/auth/logout")
async def logout(response: Response, user=Depends(get_current_user)):
    clear_auth_cookies(response)
    return {"ok": True}


@api.get("/auth/me")
async def me(user=Depends(get_current_user)):
    return {"user": user, "modules_access": get_modules_for_role(user["role"])}


@api.post("/auth/refresh")
async def refresh_token(request: Request, response: Response):
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(status_code=401, detail="No refresh token")
    try:
        payload = pyjwt.decode(token, get_jwt_secret(), algorithms=["HS256"])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token")
        user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        access = create_access_token(str(user["_id"]), user["email"], user["role"])
        new_refresh = create_refresh_token(str(user["_id"]))
        set_auth_cookies(response, access, new_refresh)
        return {"ok": True}
    except pyjwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")


# =============== META: modules & roles =================
@api.get("/meta/modules")
async def meta_modules(user=Depends(get_current_user)):
    allowed = get_modules_for_role(user["role"])
    out = []
    for k in MODULES:
        m = MODULES[k]
        out.append({
            "key": k,
            "label": m["label"],
            "icon": m["icon"],
            "group": m["group"],
            "title_field": m["title_field"],
            "fields": m["fields"],
            "has_access": k in allowed,
        })
    return {"modules": out, "groups": sorted({mod["group"] for mod in MODULES.values()})}


@api.get("/meta/roles")
async def meta_roles(user=Depends(require_admin)):
    return {"roles": [{"key": r, "label": ROLE_LABELS[r]} for r in ROLES]}


# =============== USERS (Staff Database) =================
class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str
    role: str
    designation: Optional[str] = None
    department: Optional[str] = None
    phone: Optional[str] = None
    joining_date: Optional[str] = None
    reporting_manager: Optional[str] = None
    active: bool = True


class UserUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    designation: Optional[str] = None
    department: Optional[str] = None
    phone: Optional[str] = None
    joining_date: Optional[str] = None
    reporting_manager: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = None


@api.get("/users")
async def list_users(user=Depends(get_current_user), q: Optional[str] = None, role: Optional[str] = None):
    flt: Dict[str, Any] = {}
    if q:
        flt["$or"] = [
            {"name": {"$regex": q, "$options": "i"}},
            {"email": {"$regex": q, "$options": "i"}},
            {"department": {"$regex": q, "$options": "i"}},
            {"designation": {"$regex": q, "$options": "i"}},
        ]
    if role:
        flt["role"] = role
    cur = db.users.find(flt).sort("created_at", -1).limit(500)
    items = [serialize_user(u) async for u in cur]
    return {"users": items}


@api.post("/users")
async def create_user(payload: UserCreate, user=Depends(require_admin)):
    if payload.role not in ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    email = payload.email.lower().strip()
    if await db.users.find_one({"email": email}):
        raise HTTPException(status_code=400, detail="Email already exists")
    doc = {
        "email": email,
        "password_hash": hash_password(payload.password),
        "name": payload.name,
        "role": payload.role,
        "designation": payload.designation,
        "department": payload.department,
        "phone": payload.phone,
        "joining_date": payload.joining_date,
        "reporting_manager": payload.reporting_manager,
        "active": payload.active,
        "created_at": now_iso(),
        "created_by": user["email"],
    }
    res = await db.users.insert_one(doc)
    doc["_id"] = res.inserted_id
    return serialize_user(doc)


@api.patch("/users/{user_id}")
async def update_user(user_id: str, payload: UserUpdate, user=Depends(require_admin)):
    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user id")
    update: Dict[str, Any] = {}
    for k, v in payload.model_dump(exclude_none=True).items():
        if k == "password":
            update["password_hash"] = hash_password(v)
        elif k == "role" and v not in ROLES:
            raise HTTPException(status_code=400, detail="Invalid role")
        else:
            update[k] = v
    update["updated_at"] = now_iso()
    update["updated_by"] = user["email"]
    res = await db.users.update_one({"_id": oid}, {"$set": update})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="User not found")
    u = await db.users.find_one({"_id": oid})
    return serialize_user(u)


@api.delete("/users/{user_id}")
async def delete_user(user_id: str, user=Depends(require_admin)):
    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user id")
    if str(oid) == user["id"]:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    await db.users.delete_one({"_id": oid})
    return {"ok": True}


# =============== GENERIC MODULE CRUD =================
def _coll(module_key: str):
    return db[f"mod_{module_key}"]


def _log_coll():
    return db["activity_log"]


async def _log(action: str, module_key: str, record_id: str, user: dict, before=None, after=None):
    await _log_coll().insert_one({
        "module_key": module_key,
        "record_id": record_id,
        "action": action,
        "by_email": user["email"],
        "by_name": user.get("name"),
        "at": now_iso(),
        "before": before,
        "after": after,
    })


def _check_module_access(module_key: str, user: dict):
    if module_key not in MODULES:
        raise HTTPException(status_code=404, detail="Unknown module")
    if not has_module_access(user["role"], module_key):
        raise HTTPException(status_code=403, detail="No access to this module")


class RecordCreate(BaseModel):
    data: Dict[str, Any]


class RecordUpdate(BaseModel):
    data: Dict[str, Any]


@api.get("/modules/{module_key}/records")
async def list_records(
    module_key: str,
    q: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 500,
    user=Depends(get_current_user),
):
    _check_module_access(module_key, user)
    flt: Dict[str, Any] = {}
    if status:
        flt["data.status"] = status
    cur = _coll(module_key).find(flt).sort("created_at", -1).limit(min(limit, 2000))
    items = []
    async for doc in cur:
        items.append({
            "id": str(doc["_id"]),
            "data": doc.get("data", {}),
            "created_at": doc.get("created_at"),
            "created_by": doc.get("created_by"),
            "updated_at": doc.get("updated_at"),
            "updated_by": doc.get("updated_by"),
        })
    if q:
        ql = q.lower()
        items = [it for it in items if ql in str(it.get("data", {})).lower()]
    return {"items": items, "count": len(items)}


@api.post("/modules/{module_key}/records")
async def create_record(module_key: str, payload: RecordCreate, user=Depends(get_current_user)):
    _check_module_access(module_key, user)
    doc = {
        "data": payload.data or {},
        "created_at": now_iso(),
        "created_by": user["email"],
        "created_by_name": user.get("name"),
        "updated_at": now_iso(),
        "updated_by": user["email"],
    }
    res = await _coll(module_key).insert_one(doc)
    await _log("create", module_key, str(res.inserted_id), user, after=payload.data)
    return {"id": str(res.inserted_id), **{k: v for k, v in doc.items() if k != "_id"}}


@api.patch("/modules/{module_key}/records/{record_id}")
async def update_record(module_key: str, record_id: str, payload: RecordUpdate, user=Depends(get_current_user)):
    _check_module_access(module_key, user)
    try:
        oid = ObjectId(record_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid record id")
    existing = await _coll(module_key).find_one({"_id": oid})
    if not existing:
        raise HTTPException(status_code=404, detail="Not found")
    new_data = {**existing.get("data", {}), **(payload.data or {})}
    await _coll(module_key).update_one(
        {"_id": oid},
        {"$set": {"data": new_data, "updated_at": now_iso(), "updated_by": user["email"]}},
    )
    await _log("update", module_key, record_id, user, before=existing.get("data"), after=new_data)
    doc = await _coll(module_key).find_one({"_id": oid})
    return {"id": record_id, "data": doc.get("data", {}), "updated_at": doc.get("updated_at"), "updated_by": doc.get("updated_by")}


@api.delete("/modules/{module_key}/records/{record_id}")
async def delete_record(module_key: str, record_id: str, user=Depends(get_current_user)):
    _check_module_access(module_key, user)
    try:
        oid = ObjectId(record_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid record id")
    existing = await _coll(module_key).find_one({"_id": oid})
    if not existing:
        raise HTTPException(status_code=404, detail="Not found")
    await _coll(module_key).delete_one({"_id": oid})
    await _log("delete", module_key, record_id, user, before=existing.get("data"))
    return {"ok": True}


@api.get("/modules/{module_key}/records/{record_id}/history")
async def record_history(module_key: str, record_id: str, user=Depends(get_current_user)):
    _check_module_access(module_key, user)
    cur = _log_coll().find({"module_key": module_key, "record_id": record_id}).sort("at", -1).limit(200)
    history = []
    async for h in cur:
        h["_id"] = str(h["_id"])
        history.append(h)
    return {"history": history}


@api.get("/modules/{module_key}/export")
async def export_csv(module_key: str, user=Depends(get_current_user)):
    _check_module_access(module_key, user)
    schema = MODULES[module_key]
    fields = [f["key"] for f in schema["fields"] if f["type"] != "attachments"]
    headers = [f["label"] for f in schema["fields"] if f["type"] != "attachments"]

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["created_at", "created_by"] + headers)

    cur = _coll(module_key).find({}).sort("created_at", -1).limit(5000)
    async for doc in cur:
        d = doc.get("data", {})
        row = [doc.get("created_at", ""), doc.get("created_by", "")]
        for k in fields:
            row.append(str(d.get(k, "")))
        writer.writerow(row)

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{module_key}.csv"'},
    )


# =============== FILES =================
@api.post("/files/upload")
async def upload_file(file: UploadFile = File(...), user=Depends(get_current_user)):
    ext = (file.filename.split(".")[-1] if file.filename and "." in file.filename else "bin").lower()
    file_uuid = str(uuid.uuid4())
    path = f"{APP_NAME}/uploads/{user['id']}/{file_uuid}.{ext}"
    data = await file.read()
    content_type = file.content_type or "application/octet-stream"
    try:
        result = put_object(path, data, content_type)
    except Exception as e:
        logger.exception("File upload failed")
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")

    file_record = {
        "id": file_uuid,
        "storage_path": result["path"],
        "original_filename": file.filename,
        "content_type": content_type,
        "size": result.get("size", len(data)),
        "is_deleted": False,
        "created_at": now_iso(),
        "uploaded_by": user["email"],
    }
    await db.files.insert_one(file_record)
    return {
        "id": file_uuid,
        "filename": file.filename,
        "size": file_record["size"],
        "content_type": content_type,
    }


@api.get("/files/{file_id}")
async def download_file(file_id: str, request: Request, auth: Optional[str] = Query(None)):
    # Support query param auth for <img src> tags
    if auth:
        try:
            payload = pyjwt.decode(auth, get_jwt_secret(), algorithms=["HS256"])
            if payload.get("type") != "access":
                raise HTTPException(status_code=401, detail="Invalid token")
            user_id = payload["sub"]
            user = await db.users.find_one({"_id": ObjectId(user_id)})
            if not user:
                raise HTTPException(status_code=401, detail="User not found")
        except pyjwt.PyJWTError:
            raise HTTPException(status_code=401, detail="Invalid token")
    else:
        user = await get_current_user(request)

    record = await db.files.find_one({"id": file_id, "is_deleted": False})
    if not record:
        raise HTTPException(status_code=404, detail="File not found")
    data, content_type = get_object(record["storage_path"])
    return Response(
        content=data,
        media_type=record.get("content_type") or content_type,
        headers={
            "Content-Disposition": f'inline; filename="{record.get("original_filename", file_id)}"',
        },
    )


# =============== DASHBOARD =================
@api.get("/dashboard/kpis")
async def dashboard_kpis(user=Depends(get_current_user)):
    today_iso = datetime.now(timezone.utc).date().isoformat()
    in_30 = (datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat()
    in_60 = (datetime.now(timezone.utc) + timedelta(days=60)).date().isoformat()
    in_90 = (datetime.now(timezone.utc) + timedelta(days=90)).date().isoformat()
    month_start = datetime.now(timezone.utc).replace(day=1).date().isoformat()

    # POs
    po_total = await _coll("purchase_orders").count_documents({})
    po_active = await _coll("purchase_orders").count_documents({"data.status": {"$in": ["New", "In Progress", "Dispatched"]}})
    po_delayed = await _coll("purchase_orders").count_documents({"data.status": "Delayed"})
    po_closed = await _coll("purchase_orders").count_documents({"data.status": "Closed"})

    # Dispatch pending
    dispatch_pending = await _coll("dispatch").count_documents({"data.delivery_status": "Pending"})
    install_pending = await _coll("supply_sheet").count_documents({"data.installation_status": {"$in": ["Pending", "Scheduled", "In Progress"]}})

    # Production
    prod_docs = await _coll("production").find({}, {"_id": 0, "data": 1}).to_list(500)
    total_stock = sum([int(p.get("data", {}).get("balance_stock") or 0) for p in prod_docs])

    # Monthly expenses
    exp_docs = await _coll("expenses").find({}, {"_id": 0, "data": 1, "created_at": 1}).to_list(2000)
    monthly_exp = 0.0
    for e in exp_docs:
        ca = e.get("created_at", "")
        if ca >= month_start:
            try:
                monthly_exp += float(e.get("data", {}).get("amount") or 0)
            except Exception:
                pass

    # Sales pipeline value
    sales_docs = await _coll("sales_conversion").find({}, {"_id": 0, "data": 1}).to_list(1000)
    pipeline_value = 0.0
    by_stage: Dict[str, int] = {}
    for s in sales_docs:
        d = s.get("data", {})
        try:
            pipeline_value += float(d.get("expected_value") or 0)
        except Exception:
            pass
        stg = d.get("status") or "Unknown"
        by_stage[stg] = by_stage.get(stg, 0) + 1

    # Tenders
    tender_open = await _coll("tenders_published").count_documents({"data.status": {"$in": ["Reviewing", "Will Bid"]}})
    tender_bid = await _coll("tender_bidding").count_documents({"data.status": "Awaiting"})

    # cert expiry
    cert_docs = await _coll("certificates").find({}, {"_id": 0, "data": 1}).to_list(500)
    cert_expired = sum(1 for c in cert_docs if (c.get("data", {}).get("expiry_date") or "") and c["data"]["expiry_date"] < today_iso)
    cert_30 = sum(1 for c in cert_docs if today_iso <= (c.get("data", {}).get("expiry_date") or "z") <= in_30)
    cert_60 = sum(1 for c in cert_docs if in_30 < (c.get("data", {}).get("expiry_date") or "z") <= in_60)
    cert_90 = sum(1 for c in cert_docs if in_60 < (c.get("data", {}).get("expiry_date") or "z") <= in_90)

    # PBG expiry buckets (from POs)
    po_docs_all = await _coll("purchase_orders").find({}, {"_id": 0, "data": 1}).to_list(500)
    pbg_expired = sum(1 for p in po_docs_all if (p.get("data", {}).get("pbg_expiry_date") or "") and p["data"]["pbg_expiry_date"] < today_iso)
    pbg_30 = sum(1 for p in po_docs_all if today_iso <= (p.get("data", {}).get("pbg_expiry_date") or "z") <= in_30)
    pbg_60 = sum(1 for p in po_docs_all if in_30 < (p.get("data", {}).get("pbg_expiry_date") or "z") <= in_60)

    # Tasks
    task_total = await _coll("tasks").count_documents({})
    task_pending = await _coll("tasks").count_documents({"data.status": {"$in": ["Not Started", "In Progress", "On Hold"]}})
    task_delayed = await _coll("tasks").count_documents({"data.status": "Delayed"})

    # Tasks by person (top 8)
    task_docs = await _coll("tasks").find({}, {"_id": 0, "data": 1}).to_list(1000)
    by_person: Dict[str, int] = {}
    for t in task_docs:
        d = t.get("data", {})
        if d.get("status") in ("Not Started", "In Progress", "On Hold", "Delayed"):
            person = d.get("assigned_to") or "Unassigned"
            by_person[person] = by_person.get(person, 0) + 1
    top_pending = sorted(by_person.items(), key=lambda x: -x[1])[:8]

    # Department-wise tasks (top 8) — use a distinct loop var so the outer scope
    # never binds `dept`; the list-comprehension below owns that name safely.
    by_dept: Dict[str, int] = {}
    for t in task_docs:
        d = t.get("data", {})
        dept_name = d.get("department") or "Unassigned"
        by_dept[dept_name] = by_dept.get(dept_name, 0) + 1
    dept_stats = sorted(by_dept.items(), key=lambda x: -x[1])[:8]

    # Last 6 months expense trend
    exp_trend: Dict[str, float] = {}
    for e in exp_docs:
        ca = e.get("created_at", "")[:7]
        try:
            amt = float(e.get("data", {}).get("amount") or 0)
        except Exception:
            amt = 0
        exp_trend[ca] = exp_trend.get(ca, 0) + amt
    months_sorted = sorted(exp_trend.keys())[-6:]
    exp_trend_arr = [{"month": m, "amount": exp_trend[m]} for m in months_sorted]

    return {
        "po": {"total": po_total, "active": po_active, "delayed": po_delayed, "closed": po_closed},
        "dispatch_pending": dispatch_pending,
        "installation_pending": install_pending,
        "production_stock": total_stock,
        "monthly_expenses": monthly_exp,
        "sales_pipeline": {"value": pipeline_value, "by_stage": by_stage},
        "tenders": {"open": tender_open, "bidding": tender_bid},
        "certificates": {"expired": cert_expired, "in_30d": cert_30, "in_60d": cert_60, "in_90d": cert_90},
        "pbg": {"expired": pbg_expired, "in_30d": pbg_30, "in_60d": pbg_60},
        "tasks": {"total": task_total, "pending": task_pending, "delayed": task_delayed},
        "tasks_by_person": [{"person": p, "count": c} for p, c in top_pending],
        "departments": [{"department": dept, "count": cnt} for dept, cnt in dept_stats],
        "expense_trend": exp_trend_arr,
    }


@api.get("/dashboard/alerts")
async def dashboard_alerts(user=Depends(get_current_user)):
    today_iso = datetime.now(timezone.utc).date().isoformat()
    in_30 = (datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat()
    alerts = []

    # Cert expiring within 30 days
    async for c in _coll("certificates").find({}):
        d = c.get("data", {})
        exp = d.get("expiry_date")
        if exp and exp <= in_30:
            severity = "danger" if exp < today_iso else "warning"
            label = "Expired" if exp < today_iso else "Expiring Soon"
            name = d.get("certificate_name") or d.get("product_name") or "N/A"
            applies = d.get("applies_to_products") or ""
            alerts.append({
                "type": "certificate",
                "severity": severity,
                "title": f"Certificate {label}: {name}",
                "subtitle": f"Expiry: {exp}" + (f" · {applies[:60]}" if applies else ""),
                "module": "certificates",
                "record_id": str(c["_id"]),
            })

    # PBG expiring within 30 days (on purchase orders)
    async for c in _coll("purchase_orders").find({}):
        d = c.get("data", {})
        pbg = d.get("pbg_expiry_date")
        if pbg and pbg <= in_30:
            severity = "danger" if pbg < today_iso else "warning"
            label = "Expired" if pbg < today_iso else "Expiring Soon"
            alerts.append({
                "type": "pbg",
                "severity": severity,
                "title": f"PBG {label}: {d.get('po_number', 'N/A')}",
                "subtitle": f"Expiry: {pbg} · {d.get('buyer_name', '')}",
                "module": "purchase_orders",
                "record_id": str(c["_id"]),
            })

    # Delayed POs
    async for c in _coll("purchase_orders").find({"data.status": "Delayed"}).limit(20):
        d = c.get("data", {})
        alerts.append({
            "type": "po_delayed",
            "severity": "danger",
            "title": f"PO Delayed: {d.get('po_number', 'N/A')}",
            "subtitle": f"{d.get('product_name', '')} • {d.get('buyer_name', '')}",
            "module": "purchase_orders",
            "record_id": str(c["_id"]),
        })

    # Tenders closing in 7 days
    in_7 = (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()
    async for c in _coll("tenders_published").find({}).limit(50):
        d = c.get("data", {})
        cd = d.get("closing_date")
        if cd and today_iso <= cd <= in_7 and d.get("status") in ("Reviewing", "Will Bid"):
            alerts.append({
                "type": "tender_closing",
                "severity": "warning",
                "title": f"Tender Closing Soon: {d.get('tender_title', 'N/A')}",
                "subtitle": f"Closes: {cd} • EMD: {d.get('emd', '')}",
                "module": "tenders_published",
                "record_id": str(c["_id"]),
            })

    return {"alerts": alerts[:50]}


# =============== AI BRAIN (legacy synchronous — deprecated, kept for backward compat) =================
@api.post("/ai/weekly-report", deprecated=True)
async def ai_weekly_report_sync(background: BackgroundTasks, user=Depends(require_admin)):
    """DEPRECATED: use POST /api/ai/report/generate + GET /api/ai/report/status/{job_id} instead.

    This endpoint returns a job_id immediately so callers don't hit the Cloudflare
    60-second edge timeout on the actual LLM call.
    """
    job_id = await ai_create_job(db, user)
    background.add_task(ai_run_job, db, job_id, user["email"])
    return {"job_id": job_id, "status": "queued", "deprecated": True,
            "hint": "Use /api/ai/report/generate + /api/ai/report/status/{job_id}"}


@api.get("/ai/reports")
async def list_ai_reports(user=Depends(require_admin)):
    cur = db.ai_reports.find({}).sort("generated_at", -1).limit(20)
    out = []
    async for r in cur:
        r["_id"] = str(r["_id"])
        out.append(r)
    return {"reports": out}


# =============== ACTIVITY LOG (admin) =================
@api.get("/activity")
async def activity_log(user=Depends(require_admin), limit: int = 100):
    cur = _log_coll().find({}).sort("at", -1).limit(min(limit, 500))
    out = []
    async for h in cur:
        h["_id"] = str(h["_id"])
        out.append(h)
    return {"activity": out}


# =============== AI BRAIN (async background job) =================
@api.post("/ai/report/generate")
async def ai_report_generate_async(background: BackgroundTasks, user=Depends(require_admin)):
    job_id = await ai_create_job(db, user)
    background.add_task(ai_run_job, db, job_id, user["email"])
    return {"job_id": job_id, "status": "queued"}


@api.get("/ai/report/status/{job_id}")
async def ai_report_status(job_id: str, user=Depends(require_admin)):
    job = await ai_get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


# =============== CSV IMPORT / TEMPLATE =================
@api.get("/modules/{module_key}/template")
async def csv_template(module_key: str, user=Depends(get_current_user)):
    _check_module_access(module_key, user)
    csv_text = build_template_csv(module_key)
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{module_key}-template.csv"'},
    )


@api.post("/modules/{module_key}/import")
async def csv_import(module_key: str, file: UploadFile = File(...), user=Depends(get_current_user)):
    _check_module_access(module_key, user)
    data = await file.read()
    parsed = parse_csv_upload(module_key, data)
    if not parsed["records"]:
        return {
            "inserted": 0,
            "skipped": parsed["skipped"],
            "errors": parsed["errors"],
        }
    now = now_iso()
    docs = [
        {
            "data": r,
            "created_at": now,
            "created_by": user["email"],
            "created_by_name": user.get("name"),
            "updated_at": now,
            "updated_by": user["email"],
            "imported_via_csv": True,
        }
        for r in parsed["records"]
    ]
    res = await _coll(module_key).insert_many(docs)
    for oid in res.inserted_ids:
        await _log("create", module_key, str(oid), user)
    return {
        "inserted": len(res.inserted_ids),
        "skipped": parsed["skipped"],
        "errors": parsed["errors"],
    }


# =============== NOTIFICATIONS (WhatsApp / Email) =================
@api.get("/notifications/status")
async def notif_status(user=Depends(require_admin)):
    st = provider_status()
    st["next_digest_run"] = next_run()
    st["next_urgent_scan"] = next_urgent_run()
    return st


@api.post("/notifications/test")
async def notif_test(payload: dict, user=Depends(require_admin)):
    """Body: {channel: 'email'|'sms'|'whatsapp', to: '...', message?: '...'}"""
    channel = payload.get("channel")
    to = payload.get("to")
    msg = payload.get("message") or "Test message from HARDIK MEDITECH OPS CONTROL."
    if not channel or not to:
        raise HTTPException(status_code=400, detail="channel and to are required")
    r: dict = {"ok": False, "provider": "unknown", "info": "no_action"}
    if channel == "email":
        r = send_email_sendgrid(to, "Test alert from HARDIK MEDITECH", f"<p>{msg}</p>", msg)
    elif channel == "sms":
        r = send_sms(to, msg)
    elif channel == "whatsapp":
        r = send_whatsapp_text(to, msg)
    else:
        raise HTTPException(status_code=400, detail="channel must be 'email', 'sms', or 'whatsapp'")
    return r


@api.post("/notifications/trigger-digest")
async def notif_trigger_digest(background: BackgroundTasks, user=Depends(require_admin)):
    background.add_task(dispatch_daily_digest, db)
    return {"ok": True, "info": "Digest dispatch queued"}


@api.post("/notifications/trigger-urgent-scan")
async def notif_trigger_urgent(background: BackgroundTasks, user=Depends(require_admin)):
    background.add_task(urgent_scan_and_dispatch, db)
    return {"ok": True, "info": "Urgent scan queued"}


@api.get("/notifications/urgent-log")
async def urgent_log(user=Depends(require_admin), limit: int = 20):
    cur = db.urgent_alerts_log.find({}).sort("sent_at", -1).limit(min(limit, 100))
    out = []
    async for r in cur:
        r["_id"] = str(r["_id"])
        out.append(r)
    return {"log": out}


@api.get("/notifications/log")
async def notif_log(user=Depends(require_admin), limit: int = 20):
    cur = db.notification_log.find({}).sort("generated_at", -1).limit(min(limit, 100))
    out = []
    async for r in cur:
        r["_id"] = str(r["_id"])
        out.append(r)
    return {"log": out}


# =============== PBG RECOVERY LEDGER =================
@api.get("/dashboard/pbg-ledger")
async def pbg_ledger(user=Depends(get_current_user)):
    """Return every PO with a PBG expiry date, sorted by days-to-expiry (asc).

    Frozen capital = contract_value * pbg_percent_default (10%) as a hint,
    though the field is a rough estimate; owners will refine per-record.
    """
    today = datetime.now(timezone.utc).date()
    rows = []
    total_frozen = 0.0
    total_value = 0.0
    async for c in _coll("purchase_orders").find({}):
        d = c.get("data", {})
        pbg = d.get("pbg_expiry_date")
        if not pbg:
            continue
        try:
            exp_date = datetime.fromisoformat(pbg).date()
            days_left = (exp_date - today).days
        except Exception:
            days_left = None
        try:
            cv = float(d.get("contract_value") or 0)
        except Exception:
            cv = 0.0
        # PBG is typically ~10% of contract value in Indian govt tenders
        frozen = round(cv * 0.10)
        total_frozen += frozen
        total_value += cv
        # Bucket
        if days_left is None:
            bucket = "unknown"
        elif days_left < 0:
            bucket = "expired"
        elif days_left <= 30:
            bucket = "30d"
        elif days_left <= 60:
            bucket = "60d"
        elif days_left <= 90:
            bucket = "90d"
        else:
            bucket = "later"
        rows.append({
            "id": str(c["_id"]),
            "po_number": d.get("po_number"),
            "buyer_name": d.get("buyer_name"),
            "department": d.get("department"),
            "product_name": d.get("product_name"),
            "contract_value": cv,
            "estimated_frozen_capital": frozen,
            "pbg_expiry_date": pbg,
            "pbg_pickup_reminder": d.get("pbg_pickup_reminder"),
            "days_to_expiry": days_left,
            "bucket": bucket,
            "status": d.get("status"),
            "responsible_person": d.get("responsible_person"),
            "agreement_ps_within_21d": d.get("agreement_ps_within_21d"),
        })
    rows.sort(key=lambda r: (r["days_to_expiry"] is None, r["days_to_expiry"] if r["days_to_expiry"] is not None else 999999))
    buckets = {"expired": 0, "30d": 0, "60d": 0, "90d": 0, "later": 0}
    for r in rows:
        buckets[r["bucket"] if r["bucket"] in buckets else "later"] += 1
    return {
        "rows": rows,
        "count": len(rows),
        "total_contract_value": total_value,
        "total_estimated_frozen_capital": total_frozen,
        "buckets": buckets,
    }


# =============== APPROVAL QUEUE =================
APPROVAL_MODULES = {
    "expenses": {"label": "Monthly Expenses", "amount_field": "amount"},
    "engineer_expense": {"label": "Field Engineer Expense", "amount_field": "total"},
    "samples": {"label": "Samples Received", "amount_field": None},
    "rnd": {"label": "R&D Projects", "amount_field": None},
    "procurement_quotations": {"label": "Procurement Quotations", "amount_field": "quoted_price"},
}


@api.get("/dashboard/approval-queue")
async def approval_queue(user=Depends(get_current_user), limit_per_module: int = 20):
    """Return pending-approval records grouped by module."""
    result = {"groups": [], "total_pending": 0, "total_amount_pending": 0.0}
    for mkey, meta in APPROVAL_MODULES.items():
        cur = _coll(mkey).find({"data.status": "Pending"}).sort("created_at", -1).limit(limit_per_module)
        items = []
        amount_sum = 0.0
        async for c in cur:
            d = c.get("data", {})
            amt = None
            if meta["amount_field"]:
                try:
                    amt = float(d.get(meta["amount_field"]) or 0)
                    amount_sum += amt
                except Exception:
                    amt = None
            items.append({
                "id": str(c["_id"]),
                "title": _approval_title(mkey, d),
                "subtitle": _approval_subtitle(mkey, d),
                "amount": amt,
                "created_at": c.get("created_at"),
                "created_by_name": c.get("created_by_name") or c.get("created_by"),
                "data": d,
            })
        total_count = await _coll(mkey).count_documents({"data.status": "Pending"})
        result["groups"].append({
            "module_key": mkey,
            "label": meta["label"],
            "count": total_count,
            "amount_pending": amount_sum,
            "items": items,
        })
        result["total_pending"] += total_count
        result["total_amount_pending"] += amount_sum
    return result


def _approval_title(mkey: str, d: dict) -> str:
    if mkey == "expenses":
        return f"{d.get('category', 'Expense')} — {d.get('vendor_person', '')}"
    if mkey == "engineer_expense":
        return f"{d.get('person_name', 'Field Visit')} · {d.get('visit_location', '')}"
    if mkey == "samples":
        return d.get("sample_name") or "Sample"
    if mkey == "rnd":
        return d.get("project_name") or "R&D Project"
    if mkey == "procurement_quotations":
        return f"{d.get('product_material', '')} · {d.get('vendor_name', '')}"
    return "Item"


def _approval_subtitle(mkey: str, d: dict) -> str:
    if mkey == "expenses":
        return f"{d.get('month', '')} · Paid by {d.get('paid_by', '—')}"
    if mkey == "engineer_expense":
        return f"{d.get('date', '')} · {d.get('customer_department', '')}"
    if mkey == "samples":
        return f"From {d.get('supplier_name', '—')} · Received {d.get('date_received', '')}"
    if mkey == "rnd":
        return f"Stage: {d.get('current_stage', '—')} · Assigned: {d.get('assigned_person', '—')}"
    if mkey == "procurement_quotations":
        return f"{d.get('date', '')} · Warranty {d.get('warranty', '—')}"
    return ""


@api.post("/modules/{module_key}/records/{record_id}/decision")
async def module_approve_reject(
    module_key: str,
    record_id: str,
    payload: dict,
    user=Depends(require_admin),
):
    """Body: {decision: 'Approved'|'Rejected', note?: '...'}"""
    if module_key not in APPROVAL_MODULES:
        raise HTTPException(status_code=400, detail="Module does not support approval workflow")
    decision = payload.get("decision")
    if decision not in ("Approved", "Rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'Approved' or 'Rejected'")
    try:
        oid = ObjectId(record_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid record id")
    existing = await _coll(module_key).find_one({"_id": oid})
    if not existing:
        raise HTTPException(status_code=404, detail="Not found")
    new_data = {**existing.get("data", {})}
    new_data["status"] = decision
    if module_key == "expenses" or module_key == "engineer_expense":
        new_data["approved_by"] = user.get("name") or user.get("email")
    if payload.get("note"):
        prev_remarks = new_data.get("remarks") or ""
        new_data["remarks"] = f"{prev_remarks}\n[{decision} by {user.get('name')}]: {payload['note']}".strip()
    await _coll(module_key).update_one(
        {"_id": oid},
        {"$set": {"data": new_data, "updated_at": now_iso(), "updated_by": user["email"]}},
    )
    await _log(f"decision:{decision.lower()}", module_key, record_id, user,
               before=existing.get("data"), after=new_data)
    return {"ok": True, "status": decision}


# Site-wide access gate (Basic Auth) — mount BEFORE registering the router so it wraps every /api/* call.
api.include_router(site_gate_router)

# Include router
app.include_router(api)

# Site gate middleware — added last so it runs FIRST for each request (Starlette wraps outward).
app.add_middleware(SiteGateMiddleware)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
logger.info(f"Site gate enabled: {gate_enabled()}")


# =============== Startup =================
async def seed_initial_data():
    # Admin
    admin_email = os.environ.get("ADMIN_EMAIL", "hardik.makker@gmail.com").lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "Admin@123")
    existing = await db.users.find_one({"email": admin_email})
    if not existing:
        legacy = await db.users.find_one({"email": "admin@hardikmeditech.com"})
        if legacy:
            await db.users.update_one(
                {"_id": legacy["_id"]},
                {"$set": {"email": admin_email, "name": "Hardik Makker",
                          "password_hash": hash_password(admin_password)}},
            )
            logger.info(f"Migrated admin: admin@hardikmeditech.com → {admin_email}")
        else:
            await db.users.insert_one({
                "email": admin_email,
                "password_hash": hash_password(admin_password),
                "name": "Hardik Makker",
                "role": "admin",
                "designation": "Owner",
                "department": "Management",
                "active": True,
                "created_at": now_iso(),
            })
            logger.info(f"Seeded admin: {admin_email}")
    else:
        if not verify_password(admin_password, existing.get("password_hash", "")):
            await db.users.update_one({"email": admin_email}, {"$set": {"password_hash": hash_password(admin_password)}})

    # Idempotent healers — always run so prior boots with placeholder name/legacy record self-heal.
    await db.users.update_one(
        {"email": admin_email},
        {"$set": {"name": "Hardik Makker", "role": "admin",
                  "designation": "Owner", "department": "Management", "active": True}},
    )
    if admin_email != "admin@hardikmeditech.com":
        await db.users.delete_one({"email": "admin@hardikmeditech.com"})

    # Test users
    test_users = [
        ("sales@hardikmeditech.com", "sales", "Sales Team Member", "Sales Executive", "Sales"),
        ("production@hardikmeditech.com", "production", "Production Supervisor", "Supervisor", "Production"),
        ("engineer@hardikmeditech.com", "engineer", "Field Engineer", "Engineer", "Field"),
    ]
    for email, role, name, designation, dept in test_users:
        if not await db.users.find_one({"email": email}):
            await db.users.insert_one({
                "email": email,
                "password_hash": hash_password("Test@123"),
                "name": name,
                "role": role,
                "designation": designation,
                "department": dept,
                "active": True,
                "created_at": now_iso(),
            })


async def seed_demo_data():
    """Seed light demo data so the dashboard isn't empty on first load."""
    if await _coll("purchase_orders").count_documents({}) > 0:
        return  # already seeded
    sys_user = {"email": "system@hardikmeditech.com", "name": "System"}
    today = datetime.now(timezone.utc).date()

    samples = {
        "purchase_orders": [
            {"po_number": "PO/2026/001", "po_date": today.isoformat(), "department": "AIIMS Delhi", "state": "Delhi",
             "buyer_name": "Dr. Mehta", "product_name": "Patient Monitor X200", "model_no": "X200",
             "quantity": 25, "contract_value": 1875000, "delivery_timeline": "30 days",
             "responsible_person": "Sales Team", "status": "In Progress", "remarks": "Top priority order.",
             "agreement_ps_within_21d": "Yes",
             "pbg_expiry_date": (today + timedelta(days=180)).isoformat(),
             "pbg_pickup_reminder": (today + timedelta(days=150)).isoformat()},
            {"po_number": "PO/2026/002", "po_date": today.isoformat(), "department": "PGI Chandigarh", "state": "Punjab",
             "buyer_name": "Mr. Verma", "product_name": "ECG Machine Pro", "model_no": "ECG-Pro",
             "quantity": 10, "contract_value": 580000, "delivery_timeline": "45 days",
             "responsible_person": "Dispatch", "status": "Delayed", "remarks": "Awaiting raw material.",
             "agreement_ps_within_21d": "Pending",
             "pbg_expiry_date": (today + timedelta(days=18)).isoformat(),
             "pbg_pickup_reminder": (today + timedelta(days=5)).isoformat()},
            {"po_number": "PO/2026/003", "po_date": today.isoformat(), "department": "Army Medical Corps", "state": "Maharashtra",
             "buyer_name": "Col. Singh", "product_name": "Defibrillator HM-D1", "model_no": "HM-D1",
             "quantity": 50, "contract_value": 3250000, "delivery_timeline": "60 days",
             "responsible_person": "Sales Team", "status": "New", "remarks": "Defence sector.",
             "agreement_ps_within_21d": "Not Applicable"},
        ],
        "tasks": [
            {"task_id": "T-1001", "task_title": "Prepare technical bid for AIIMS tender",
             "assigned_to": "Sales Team Member", "assigned_by": "Owner / Admin",
             "department": "Sales", "priority": "High", "due_date": (today + timedelta(days=3)).isoformat(),
             "status": "In Progress"},
            {"task_id": "T-1002", "task_title": "QC check for Batch B-104",
             "assigned_to": "Production Supervisor", "assigned_by": "Owner / Admin",
             "department": "Production", "priority": "Critical", "due_date": (today - timedelta(days=1)).isoformat(),
             "status": "Delayed"},
            {"task_id": "T-1003", "task_title": "Renew CDSCO certificate for X200",
             "assigned_to": "Owner / Admin", "assigned_by": "Owner / Admin",
             "department": "Compliance", "priority": "High", "due_date": (today + timedelta(days=10)).isoformat(),
             "status": "Not Started"},
        ],
        "expenses": [
            {"month": today.strftime("%Y-%m"), "category": "Raw Material", "vendor_person": "Steel Works Ltd.",
             "amount": 145000, "payment_mode": "Bank Transfer", "paid_by": "Accounts", "status": "Approved"},
            {"month": today.strftime("%Y-%m"), "category": "Salary", "vendor_person": "Payroll",
             "amount": 480000, "payment_mode": "Bank Transfer", "paid_by": "Accounts", "status": "Approved"},
            {"month": today.strftime("%Y-%m"), "category": "Electricity", "vendor_person": "MSEB",
             "amount": 32000, "payment_mode": "Bank Transfer", "paid_by": "Accounts", "status": "Pending"},
        ],
        "certificates": [
            {"certificate_name": "ISO 13485", "certificate_number": "IS/13485/2024/0091",
             "applies_to_products": "Patient Monitor X200, ECG Machine Pro",
             "issue_date": (today - timedelta(days=340)).isoformat(),
             "expiry_date": (today + timedelta(days=22)).isoformat(),
             "issuing_authority": "TUV India",
             "renewal_reminder": (today + timedelta(days=14)).isoformat(),
             "status": "Renewal In Progress",
             "remarks": "Renew before AIIMS site visit."},
            {"certificate_name": "CE",
             "certificate_number": "CE-MDR-2024/551",
             "applies_to_products": "ECG Machine Pro (ECG-Pro)",
             "issue_date": (today - timedelta(days=290)).isoformat(),
             "expiry_date": (today + timedelta(days=75)).isoformat(),
             "issuing_authority": "Notified Body TUV SUD",
             "status": "Active",
             "remarks": ""},
            {"certificate_name": "CDSCO",
             "certificate_number": "CDSCO/MD/2023/1108",
             "applies_to_products": "Defibrillator HM-D1",
             "issue_date": (today - timedelta(days=740)).isoformat(),
             "expiry_date": (today - timedelta(days=5)).isoformat(),
             "issuing_authority": "CDSCO India",
             "status": "Expired",
             "remarks": "EXPIRED — urgent renewal needed for defence tender."},
            {"certificate_name": "ISO 9001",
             "certificate_number": "IS/9001/2024/0033",
             "applies_to_products": "All Products (Company-wide QMS)",
             "issue_date": (today - timedelta(days=180)).isoformat(),
             "expiry_date": (today + timedelta(days=185)).isoformat(),
             "issuing_authority": "BSI India",
             "status": "Active",
             "remarks": ""},
        ],
        "tenders_published": [
            {"tender_id": "GeM/2026/T-481", "department": "AIIMS Patna", "state": "Bihar",
             "tender_title": "Supply of 50 Patient Monitors",
             "product_category": "Patient Monitor", "published_date": today.isoformat(),
             "closing_date": (today + timedelta(days=5)).isoformat(), "emd": 50000, "tender_value": 3500000,
             "relevant": "Relevant", "status": "Will Bid", "assigned_to": "Tender Team"},
            {"tender_id": "GeM/2026/T-492", "department": "ESIC Mumbai", "state": "Maharashtra",
             "tender_title": "Defibrillator Procurement",
             "product_category": "Defibrillator", "published_date": today.isoformat(),
             "closing_date": (today + timedelta(days=15)).isoformat(), "emd": 25000, "tender_value": 1200000,
             "relevant": "Relevant", "status": "Reviewing", "assigned_to": "Tender Team"},
        ],
        "sales_conversion": [
            {"lead_id": "LD-101", "customer_name": "Apollo Hospitals", "contact_person": "Mr. Rao",
             "product_interest": "Patient Monitor X200", "sale_type": "Private",
             "lead_source": "Trade show", "sales_person": "Sales Team Member", "status": "Negotiation",
             "expected_value": 950000, "next_followup_date": (today + timedelta(days=2)).isoformat()},
            {"lead_id": "LD-102", "customer_name": "Max Healthcare", "contact_person": "Ms. Iyer",
             "product_interest": "ECG Machine Pro", "sale_type": "Private",
             "lead_source": "Website", "sales_person": "Sales Team Member", "status": "Quotation Sent",
             "expected_value": 320000, "next_followup_date": (today + timedelta(days=4)).isoformat()},
            {"lead_id": "LD-103", "customer_name": "Govt Medical College Pune", "contact_person": "Dr. Joshi",
             "product_interest": "Defibrillator HM-D1", "sale_type": "Government",
             "lead_source": "Tender", "sales_person": "Sales Team Member", "status": "Demo Planned",
             "expected_value": 1750000, "next_followup_date": (today + timedelta(days=1)).isoformat()},
        ],
        "production": [
            {"date": today.isoformat(), "product_name": "Patient Monitor X200", "model_no": "X200",
             "batch_no": "B-104", "qty_produced": 30, "qty_rejected": 2, "qty_passed_qc": 28,
             "added_to_stock": 28, "invoiced_qty": 25, "balance_stock": 3,
             "production_supervisor": "Production Supervisor"},
            {"date": today.isoformat(), "product_name": "ECG Machine Pro", "model_no": "ECG-Pro",
             "batch_no": "B-105", "qty_produced": 15, "qty_rejected": 0, "qty_passed_qc": 15,
             "added_to_stock": 15, "invoiced_qty": 10, "balance_stock": 5,
             "production_supervisor": "Production Supervisor"},
        ],
        "dispatch": [
            {"po_number": "PO/2026/001", "product": "Patient Monitor X200", "total_qty": 25,
             "ready_qty": 25, "dispatched_qty": 25, "pending_qty": 0,
             "invoice_status": "Raised", "transport_status": "In Transit",
             "delivery_status": "Pending", "installation_pending": "Yes", "payment_pending": "Yes"},
            {"po_number": "PO/2026/002", "product": "ECG Machine Pro", "total_qty": 10,
             "ready_qty": 5, "dispatched_qty": 0, "pending_qty": 10,
             "invoice_status": "Pending", "transport_status": "Not Started",
             "delivery_status": "Pending", "installation_pending": "Yes", "payment_pending": "Yes"},
        ],
    }
    now = now_iso()
    for module_key, rows in samples.items():
        for r in rows:
            await _coll(module_key).insert_one({
                "data": r,
                "created_at": now,
                "created_by": sys_user["email"],
                "created_by_name": sys_user["name"],
                "updated_at": now,
                "updated_by": sys_user["email"],
            })


@app.on_event("startup")
async def on_startup():
    # Indexes
    await db.users.create_index("email", unique=True)
    await db.files.create_index("id", unique=True)
    await db.activity_log.create_index([("module_key", 1), ("record_id", 1)])
    await db.activity_log.create_index("at")
    await db.ai_jobs.create_index("job_id", unique=True)
    await db.urgent_alerts_sent.create_index("key", unique=True)

    try:
        init_storage()
        logger.info("Object storage initialised")
    except Exception as e:
        logger.warning(f"Object storage init failed: {e}")

    await seed_initial_data()
    await seed_demo_data()

    # Start nightly digest scheduler
    try:
        start_scheduler(db)
    except Exception as e:
        logger.warning(f"Scheduler failed to start: {e}")


@app.on_event("shutdown")
async def on_shutdown():
    try:
        stop_scheduler()
    except Exception:
        pass
    client.close()
