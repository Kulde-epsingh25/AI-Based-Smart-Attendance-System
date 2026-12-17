import sys
import os
import io
import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import subprocess
from pathlib import Path
from typing import Optional, List
from datetime import datetime

# Ensure repository root is on sys.path for imports
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Form, Query, Response, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

# Import services
from services.class_service import ClassService
from services.student_service import StudentService
from services.attendance_service import AttendanceService
from services.recognition_service import RecognitionService
from services.audit_service import AuditService
from services.calendar_service import (
    list_subjects,
    create_subject,
    delete_subject,
    list_calendar_events,
    create_calendar_event,
    delete_calendar_event,
    update_student_joining_date,
    build_student_attendance_and_calendar,
)
from services.leave_service import (
    submit_leave_application,
    list_student_leaves,
    list_staff_leaves,
    review_leave_application,
    escalate_leave_application,
    get_leave_attachment_for_viewer,
    withdraw_student_leave,
)
from services.admin_service import (
    list_users as admin_list_users,
    create_staff_user,
    set_user_active_status,
    reset_user_password,
    get_institution_overview,
)
from services.report_service import (
    add_single_student_to_class,
    remove_student_from_class,
    manual_mark_attendance,
    get_class_daily_attendance,
    get_class_cumulative_report,
)
from services.scope_service import (
    get_user_scope,
    assert_department_access,
    assert_class_access,
    assert_subject_access,
    get_all_policies,
    get_policy_bool,
    update_policies,
    list_notifications,
    mark_notifications_read,
    check_attendance_window,
)
from services.institution_service import (
    list_departments,
    create_department,
    delete_department,
    list_programs,
    create_program,
    assign_user_departments,
    create_hod_teacher_account,
    list_teachers_in_scope,
    create_hierarchical_class,
    list_classes_for_user,
    list_faculty_assignments,
    create_faculty_assignment,
    delete_faculty_assignment,
    get_hod_dashboard,
    list_notices,
    create_notice,
    delete_notice,
)
from services.academics_service import (
    list_timetable_slots,
    create_timetable_slot,
    delete_timetable_slot,
    list_substitutions,
    create_substitution,
    set_session_lock,
    transfer_student_section,
    submit_correction_or_dispute,
    list_corrections_and_disputes,
    review_correction_or_dispute,
)

# Import authentication helpers
from app.auth import can_perform, PERMISSIONS, ROLE_ADMIN, ROLE_HOD, ROLE_TEACHER, ROLE_STUDENT
from app.user_store import authenticate_user, get_user_by_username, get_user_by_id, change_user_password
from app.integrity import validate_integrity
from app.database import get_connection, write_audit_log

# Import camera control modules
from app.native_camera import (
    get_native_camera_preflight,
    start_native_camera_session,
    stop_native_camera_session,
    sync_native_camera_state,
)
from app.native_capture import (
    start_native_capture_session,
    stop_native_capture_session,
    sync_native_capture_state,
)
from app.add_face import get_existing_count, finalize_face_registration, clear_person_data, save_captured_frame
from app.face_quality import assess_capture_frame

app = FastAPI(title="Face Attendance API Adapter", version="1.0.0")

# Configure CORS from CORS_ALLOW_ORIGINS env (comma-separated) or allow all locally
_raw_cors_origins = os.environ.get("CORS_ALLOW_ORIGINS", "").strip()
_cors_origins = (
    [origin.strip().rstrip("/") for origin in _raw_cors_origins.split(",") if origin.strip()]
    if _raw_cors_origins
    else ["*"]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cached Haar cascade for browser frame enrollment checks
_HAAR_CASCADE = None


def _get_haar_cascade():
    global _HAAR_CASCADE
    if _HAAR_CASCADE is None:
        import cv2
        _HAAR_CASCADE = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
    return _HAAR_CASCADE


def _decode_base64_image(image_base64: str):
    import cv2
    import numpy as np

    if not image_base64 or not isinstance(image_base64, str):
        raise ValueError("Missing image payload.")
    payload = image_base64.split(",", 1)[1] if "," in image_base64 else image_base64
    raw = base64.b64decode(payload)
    arr = np.frombuffer(raw, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if frame is None or frame.size == 0:
        raise ValueError("Invalid image data.")
    return frame


def _next_capture_index(person_key: str) -> int:
    person_dir = Path("data/raw") / person_key
    if not person_dir.exists():
        return 0
    max_idx = -1
    prefix = f"{person_key}_"
    for p in person_dir.iterdir():
        if p.suffix.lower() in {".png", ".jpg", ".jpeg"} and p.stem.startswith(prefix):
            suffix = p.stem[len(prefix):]
            if suffix.isdigit():
                max_idx = max(max_idx, int(suffix))
    return max_idx + 1


# -----------------------------------------------------------------------------
# Global Process Registry (replaces Streamlit session_state for the API server)
# -----------------------------------------------------------------------------
process_registry = {
    "native_camera_process": None,
    "native_camera_log_handle": None,
    "native_camera_log_path": None,
    "native_camera_preflight": None,
    "native_camera_error": None,
    "native_camera_command": None,
    "run": False,
    
    "native_capture_process": None,
    "native_capture_person_key": None,
    "native_capture_command": None,
    "capture_mode": False
}

# Initialize global service instances
class_service = ClassService()
student_service = StudentService()
attendance_service = AttendanceService()
recognition_service = RecognitionService()
audit_service = AuditService()

# -----------------------------------------------------------------------------
# Auth Token Helpers (HMAC-SHA256 signed)
# -----------------------------------------------------------------------------
_TOKEN_SECRET_CACHE: Optional[bytes] = None


def _get_token_secret() -> bytes:
    global _TOKEN_SECRET_CACHE
    env_secret = os.environ.get("ATTENDANCE_TOKEN_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    if _TOKEN_SECRET_CACHE is not None:
        return _TOKEN_SECRET_CACHE
    secret_path = Path("data/.token_secret")
    try:
        if secret_path.exists():
            raw = secret_path.read_text(encoding="utf-8").strip()
            if raw:
                _TOKEN_SECRET_CACHE = raw.encode("utf-8")
                return _TOKEN_SECRET_CACHE
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        secret_path.write_text(generated, encoding="utf-8")
        _TOKEN_SECRET_CACHE = generated.encode("utf-8")
    except Exception:
        _TOKEN_SECRET_CACHE = secrets.token_bytes(32)
    return _TOKEN_SECRET_CACHE


class LoginRequest(BaseModel):
    username: str
    password: str


def encode_token(user_data: dict) -> str:
    payload_bytes = json.dumps(user_data, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii")
    sig = hmac.new(_get_token_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def decode_token(token: str) -> Optional[dict]:
    try:
        if not token or "." not in token:
            return None
        payload_b64, sig = token.rsplit(".", 1)
        expected_sig = hmac.new(_get_token_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8"))
        if not isinstance(payload, dict) or not payload.get("role"):
            return None
        return payload
    except Exception:
        return None


def get_current_user(
    response: Response,
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None)
) -> dict:
    active_token = None
    if authorization:
        if authorization.startswith("Bearer "):
            active_token = authorization[7:].strip()
        else:
            active_token = authorization.strip()
    elif token:
        active_token = token.strip()

    if not active_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is missing."
        )

    user = decode_token(active_token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token."
        )

    db_user = get_user_by_id(user.get("id"))
    if db_user is not None and int(db_user.get("is_active", 1)) != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account has been deactivated."
        )
    return user

# Permission check helper
def check_permission(user: dict, required_permission: str):
    role = user.get("role")
    if not role or not can_perform(role, required_permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account does not have permission to perform this action."
        )

def check_staff(user: dict):
    """Reject non-staff roles (such as students) from teacher/HOD/admin read endpoints."""
    if user.get("role") not in {ROLE_ADMIN, ROLE_HOD, ROLE_TEACHER}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff, HOD, or admin privileges are required for this resource."
        )


def check_any_permission(user: dict, permissions: List[str]):
    role = user.get("role")
    if not any(can_perform(role, perm) for perm in permissions):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account does not have permission to perform this action."
        )


def _assert_class_scope(user: dict, class_id: int) -> dict:
    try:
        return assert_class_access(user, class_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))


def _assert_subject_scope(user: dict, subject_id: Optional[int]) -> None:
    if subject_id is None:
        return
    try:
        assert_subject_access(user, subject_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))


def _assert_student_scope(user: dict, student_id: int) -> None:
    scope = get_user_scope(user)
    if scope["all_access"]:
        return
    conn = get_connection()
    try:
        exists = conn.execute("SELECT id FROM students WHERE id = ?", (student_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")
        cids = scope["class_ids"] or []
        if not cids:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this student.")
        placeholders = ",".join("?" for _ in cids)
        row = conn.execute(
            f"SELECT 1 FROM class_students WHERE student_id = ? AND class_id IN ({placeholders}) LIMIT 1",
            [int(student_id), *cids],
        ).fetchone()
        if not row:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Student is outside your assigned classes/department.")
    finally:
        conn.close()


def _assert_student_mssv_scope(user: dict, mssv: str) -> None:
    scope = get_user_scope(user)
    if scope["all_access"]:
        return
    conn = get_connection()
    try:
        row = conn.execute("SELECT id FROM students WHERE mssv = ?", (mssv.strip(),)).fetchone()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")
    finally:
        conn.close()
    _assert_student_scope(user, int(row[0]))

# -----------------------------------------------------------------------------
# 0. HEALTH CHECK ENDPOINTS (Render / Cloud Probes)
# -----------------------------------------------------------------------------
@app.get("/")
@app.get("/api/health")
async def health_check():
    from app.config import PAD_MODEL_PATH
    from app.database import get_connection

    db_ok = False
    try:
        conn = get_connection()
        conn.execute("SELECT 1").fetchone()
        conn.close()
        db_ok = True
    except Exception:
        db_ok = False

    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "pad_model_present": Path(PAD_MODEL_PATH).exists(),
    }


# -----------------------------------------------------------------------------
# 1. AUTHENTICATION ENDPOINTS
# -----------------------------------------------------------------------------
@app.post("/api/auth/login")
async def login(payload: LoginRequest):
    try:
        user = authenticate_user(payload.username, payload.password)
    except RuntimeError as e:
        # Missing bcrypt dependency
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )
        
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password, or account is inactive."
        )
        
    # Fetch role permissions
    role = user["role"]
    permissions = list(PERMISSIONS.get(role, set()))
    
    # Generate token
    token = encode_token(user)
    
    return {
        "user": user,
        "permissions": permissions,
        "token": token
    }

@app.post("/api/auth/logout")
async def logout(current_user: dict = Depends(get_current_user)):
    return {"ok": True}

@app.get("/api/auth/me")
async def me(current_user: dict = Depends(get_current_user)):
    role = current_user["role"]
    permissions = list(PERMISSIONS.get(role, set()))
    return {
        "user": current_user,
        "permissions": permissions
    }

# -----------------------------------------------------------------------------
# 2. CLASS MANAGEMENT ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/api/classes")
async def get_classes(current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    try:
        return {"classes": list_classes_for_user(current_user)}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"SQLite database error: {str(e)}"
        )

@app.post("/api/classes")
async def create_class(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "class.manage")
    class_name = payload.get("class_name", "").strip()
    raw_dept = payload.get("department_id")
    raw_prog = payload.get("program_id")
    raw_sem = payload.get("semester")
    department_id = int(raw_dept) if raw_dept not in (None, "", 0, "0") else None
    program_id = int(raw_prog) if raw_prog not in (None, "", 0, "0") else None
    semester = int(raw_sem) if raw_sem not in (None, "", 0, "0") else None
    try:
        return create_hierarchical_class(
            class_name=class_name,
            department_id=department_id,
            program_id=program_id,
            academic_year=payload.get("academic_year"),
            semester=semester,
            section=payload.get("section"),
            acting_user=current_user,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

@app.delete("/api/classes/{class_id}")
async def delete_class(class_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "class.delete")
    _assert_class_scope(current_user, class_id)
    try:
        class_service.delete_class(class_id)
        return {"ok": True}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete class: {str(e)}"
        )

@app.get("/api/classes/{class_id}/summary")
async def get_class_summary(class_id: int, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    _assert_class_scope(current_user, class_id)
    classes_df = class_service.get_classes()
    classes = classes_df.to_dict(orient="records")
    target_class = None
    for c in classes:
        if c["id"] == class_id:
            target_class = c
            break
            
    if not target_class:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Class not found."
        )
        
    class_name = target_class["class_name"]
    
    try:
        roster_df = class_service.get_class_roster(class_id)
        roster = roster_df.to_dict(orient="records")
        roster_count = len(roster)
        registered_count = sum(1 for r in roster if r.get("db_key") and str(r.get("db_key")).strip())
        has_roster = class_service.class_has_roster(class_id)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )
        
    return {
        "id": class_id,
        "class_name": class_name,
        "roster_count": roster_count,
        "registered_count": registered_count,
        "has_roster": has_roster
    }

# -----------------------------------------------------------------------------
# 3. ROSTER MANAGEMENT ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/api/classes/{class_id}/roster")
async def get_class_roster(class_id: int, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    _assert_class_scope(current_user, class_id)
    try:
        roster_df = class_service.get_class_roster(class_id)
        roster = roster_df.to_dict(orient="records")
        students = []
        for r in roster:
            students.append({
                "id": r.get("id"),
                "mssv": r.get("mssv"),
                "full_name": r.get("full_name"),
                "db_key": r.get("db_key"),
                "joining_date": r.get("joining_date"),
            })
        return {"students": students}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.get("/api/roster/template.csv")
async def get_roster_template(current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    csv_content = "MSSV,FullName\nCSE001,Student One\nCSE002,Student Two\n"
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=roster_template.csv"}
    )

@app.post("/api/classes/{class_id}/roster/default")
async def apply_default_roster(class_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "roster.import")
    _assert_class_scope(current_user, class_id)
    from src.recognize import load_db
    try:
        db = load_db()
        existing_faces = set(db.keys()) if db else None
        res = student_service.ensure_default_roster(class_id, existing_faces)
        if isinstance(res, dict):
            return {"added": res.get("added", 0), "skipped": res.get("skipped", 0)}
        added, skipped = res
        return {"added": int(added), "skipped": int(skipped)}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to apply default roster: {str(e)}"
        )

@app.post("/api/classes/{class_id}/roster/import")
async def import_roster(class_id: int, file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "roster.import")
    _assert_class_scope(current_user, class_id)
    contents = await file.read()
    
    try:
        import pandas as pd
        filename = (file.filename or "").lower()
        if filename.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(contents), dtype=str)
        elif filename.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(contents), dtype=str)
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported file format. Only .csv or .xlsx files are accepted."
            )
            
        # Validate DataFrame
        validation = student_service.validate_roster_dataframe(df)
        if isinstance(validation, dict):
            is_valid = validation.get("valid", False)
            val_msg = validation.get("message", "Invalid roster file.")
        else:
            is_valid, val_msg = validation
        if not is_valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=val_msg
            )
            
        from src.recognize import load_db
        db = load_db()
        existing_faces = set(db.keys()) if db else None
        
        res = student_service.upload_roster(class_id, df, existing_faces)
        if isinstance(res, dict):
            return {"added": res.get("added", 0), "skipped": res.get("skipped", 0)}
        added, skipped = res
        return {"added": int(added), "skipped": int(skipped)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to read and save roster file: {str(e)}"
        )

# -----------------------------------------------------------------------------
# 4. STUDENT & FACE LINKING ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/api/students")
async def get_students(face: Optional[str] = None, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    scope = get_user_scope(current_user)
    try:
        allowed_sids = None
        if not scope["all_access"]:
            cids = scope["class_ids"] or []
            if not cids:
                return {"students": []}
            conn = get_connection()
            try:
                placeholders = ",".join("?" for _ in cids)
                allowed_sids = {
                    int(r[0])
                    for r in conn.execute(
                        f"SELECT DISTINCT student_id FROM class_students WHERE class_id IN ({placeholders})",
                        cids,
                    ).fetchall()
                }
            finally:
                conn.close()
        all_students_df = student_service.get_all_students()
        all_students = all_students_df.to_dict(orient="records")
        result = []
        for s in all_students:
            if allowed_sids is not None and int(s.get("id") or 0) not in allowed_sids:
                continue
            db_key = s.get("db_key")
            if face == "missing" and db_key and str(db_key).strip():
                continue
                
            result.append({
                "id": s.get("id"),
                "mssv": s.get("mssv"),
                "full_name": s.get("full_name"),
                "db_key": db_key
            })
        return {"students": result}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.post("/api/students/{mssv}/face-link")
async def face_link(mssv: str, payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.register")
    _assert_student_mssv_scope(current_user, mssv)
    db_key = payload.get("db_key", "").strip()
    if not db_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Face DB key cannot be empty."
        )
        
    try:
        student_service.link_student_face(mssv, db_key)
        return {"ok": True}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.post("/api/classes/{class_id}/students")
async def ensure_student_in_class(class_id: int, payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.register")
    _assert_class_scope(current_user, class_id)
    full_name = payload.get("full_name", "").strip()
    db_key = payload.get("db_key", "").strip()
    mssv = payload.get("mssv", "").strip() or None
    
    if not full_name or not db_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Student full name or Face DB key is missing."
        )
        
    try:
        sid = student_service.ensure_student_in_class(class_id, full_name, db_key, mssv)
        return {"student_id": sid}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

# -----------------------------------------------------------------------------
# 5. CAMERA & ATTENDANCE RUN ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/api/classes/{class_id}/camera/preflight")
async def get_camera_preflight(class_id: int, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    _assert_class_scope(current_user, class_id)
    try:
        res = get_native_camera_preflight(class_id=class_id)
        return res
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.post("/api/classes/{class_id}/camera/start")
async def start_camera(class_id: int, payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "attendance.run")
    _assert_class_scope(current_user, class_id)
    
    # Check if face enrollment capture is currently running
    if process_registry["capture_mode"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot start attendance camera while face enrollment capture is active."
        )
        
    camera_index = int(payload.get("camera_index", 0))
    stream_url = (payload.get("stream_url") or "").strip() or None
    deadline_hour = int(payload.get("deadline_hour", 8))
    deadline_minute = int(payload.get("deadline_minute", 0))
    profile = payload.get("profile", "default")

    win = check_attendance_window(class_id=class_id)
    if not win["open"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=win["message"],
        )
    
    # Check Roster and Embeddings
    preflight = get_native_camera_preflight(class_id=class_id)
    if preflight["active_identity_count"] == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No students in this class have active enrolled faces yet."
        )
        
    # Reset trackers and clear today's attendance before starting a fresh run
    from src.recognize import reset_trackers
    try:
        attendance_service.clear_today(class_id)
        reset_trackers()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to reset attendance state: {str(e)}"
        )
        
    # Start session
    try:
        start_native_camera_session(
            process_registry,
            camera_index=camera_index,
            class_id=class_id,
            deadline_hour=deadline_hour,
            deadline_minute=deadline_minute,
            profile=profile,
            stream_url=stream_url,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to start native camera: {str(e)}"
        )
        
    return {
        "running": process_registry["run"],
        "log_path": process_registry["native_camera_log_path"],
        "command": process_registry["native_camera_command"]
    }

@app.post("/api/camera/stop")
async def stop_camera(current_user: dict = Depends(get_current_user)):
    # Require attendance permission
    check_permission(current_user, "attendance.run")
    stopped = stop_native_camera_session(process_registry)
    return {"running": process_registry["run"], "stopped": stopped}

@app.get("/api/camera/status")
async def get_camera_status():
    sync_native_camera_state(process_registry)
    return {
        "running": process_registry["run"],
        "error": process_registry.get("native_camera_error"),
        "log_path": process_registry.get("native_camera_log_path")
    }

@app.post("/api/classes/{class_id}/camera/reset")
async def reset_camera_session(class_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "attendance.run")
    _assert_class_scope(current_user, class_id)
    from src.recognize import reset_trackers
    reset_trackers()
    return {"ok": True}

@app.post("/api/classes/{class_id}/camera/frame")
async def process_browser_camera_frame(class_id: int, payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "attendance.run")
    _assert_class_scope(current_user, class_id)
    deadline_hour = int(payload.get("deadline_hour", 8))
    deadline_minute = int(payload.get("deadline_minute", 0))
    raw_subject_id = payload.get("subject_id")
    subject_id = int(raw_subject_id) if raw_subject_id not in (None, "", 0, "0") else None
    _assert_subject_scope(current_user, subject_id)

    win = check_attendance_window(class_id=class_id, subject_id=subject_id)
    if not win["open"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=win["message"],
        )

    try:
        frame = _decode_base64_image(payload.get("image_base64", ""))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid camera frame: {str(e)}"
        )

    from src.recognize import load_db, process_frame, face_trackers, _tracker_lock
    db = load_db()
    active_db = recognition_service.build_active_face_db(db, class_id)
    if not active_db:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No students in this class have active enrolled faces yet."
        )

    process_frame_fn = process_frame
    await asyncio.to_thread(
        process_frame_fn,
        frame,
        active_db,
        class_id=class_id,
        deadline_hour=deadline_hour,
        deadline_minute=deadline_minute,
        respect_skip=False,
        frame_scale=0.75,
        subject_id=subject_id,
    )

    faces = []
    with _tracker_lock:
        for tracker in face_trackers:
            if tracker.is_expired() or not hasattr(tracker, "bbox"):
                continue
            b, g, r = tracker.display_color
            faces.append({
                "bbox": list(tracker.bbox),
                "label": tracker.display_text,
                "color": f"rgb({r}, {g}, {b})",
                "identity": tracker.match_identity,
                "liveness_label": tracker.liveness_label,
                "liveness_score": tracker.liveness_score,
                "liveness_reason": tracker.liveness_reason,
            })

    frame_h, frame_w = frame.shape[:2]
    return {
        "faces": faces,
        "frame_width": int(frame_w),
        "frame_height": int(frame_h),
    }

@app.get("/api/classes/{class_id}/attendance/today")
async def get_today_attendance(
    class_id: int,
    deadline_hour: int = 8,
    deadline_minute: int = 0,
    subject_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    try:
        df = attendance_service.get_full_attendance(
            class_id, deadline_hour, deadline_minute, subject_id=subject_id
        )
        rows = df.to_dict(orient="records")
        
        # Format attendance rows and summary
        formatted_rows = []
        summary = {"present": 0, "late": 0, "absent": 0, "unknown": 0, "total": 0}
        
        for r in rows:
            status_val = r.get("Status", "ABSENT")
            formatted_rows.append({
                "mssv": r.get("MSSV"),
                "full_name": r.get("Full Name"),
                "time": r.get("Time"),
                "status": status_val
            })
            
            # Update summary counts
            summary["total"] += 1
            if status_val == "PRESENT":
                summary["present"] += 1
            elif status_val == "LATE":
                summary["late"] += 1
            elif status_val == "ABSENT":
                summary["absent"] += 1
            elif status_val == "UNKNOWN":
                summary["unknown"] += 1
                
        return {"rows": formatted_rows, "summary": summary}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.post("/api/classes/{class_id}/attendance/clear-today")
async def clear_today_attendance(
    class_id: int,
    subject_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "attendance.clear")
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    try:
        attendance_service.clear_today(class_id, subject_id=subject_id)
        from src.recognize import reset_trackers
        reset_trackers()
        return {"ok": True}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.get("/api/classes/{class_id}/attendance/export.csv")
async def export_attendance_csv(
    class_id: int,
    subject_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "report.export")
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    export_dir = Path("reports")
    export_dir.mkdir(exist_ok=True)
    suffix = f"_sub_{subject_id}" if subject_id is not None else ""
    export_path = export_dir / f"attendance_class_{class_id}{suffix}_{datetime.now().strftime('%Y%m%d')}.csv"
    
    try:
        attendance_service.export_csv(class_id, str(export_path), subject_id=subject_id)
        return FileResponse(
            path=str(export_path),
            filename=export_path.name,
            media_type="text/csv"
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to export CSV: {str(e)}"
        )

# -----------------------------------------------------------------------------
# 6. FACE ENROLLMENT ENDPOINTS (NATIVE CAMERA CAPTURE PROCESS MANAGEMENT)
# -----------------------------------------------------------------------------
@app.post("/api/faces/enroll/start")
async def start_enrollment(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.register")
    
    if process_registry["run"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot start enrollment capture camera while attendance camera is running."
        )
        
    person_key = payload.get("person_key", "").strip()
    camera_index = int(payload.get("camera_index", 0))
    profile = payload.get("profile", "default")
    start_index = int(payload.get("start_index", 0))
    
    if not person_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Person Key is required for enrollment."
        )
        
    process_registry["capture_mode"] = True
    
    try:
        start_native_capture_session(
            process_registry,
            camera_index=camera_index,
            person_key=person_key,
            start_index=start_index,
            profile=profile
        )
    except Exception as e:
        process_registry["capture_mode"] = False
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to start native capture: {str(e)}"
        )
        
    return {
        "running": True,
        "person_key": person_key,
        "start_index": start_index
    }

@app.get("/api/faces/enroll/status")
async def get_enrollment_status(person_key: str):
    running = sync_native_capture_state(process_registry)
    try:
        image_count = get_existing_count(person_key)
    except Exception:
        image_count = 0
        
    return {
        "running": running,
        "person_key": person_key,
        "image_count": image_count,
        "valid_count": image_count
    }

@app.post("/api/faces/enroll/frame")
async def enroll_browser_frame(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.register")
    person_key = payload.get("person_key", "").strip()
    if not person_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Person Key is required for enrollment."
        )

    save_if_valid = bool(payload.get("save_if_valid", True))
    try:
        frame = _decode_base64_image(payload.get("image_base64", ""))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid camera frame: {str(e)}"
        )

    import cv2
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = _get_haar_cascade().detectMultiScale(gray, 1.1, 4, minSize=(30, 30))
    quality = assess_capture_frame(frame, faces)

    saved = False
    if quality.ok and save_if_valid:
        next_idx = _next_capture_index(person_key)
        save_captured_frame(person_key, frame, next_idx)
        saved = True

    frame_h, frame_w = frame.shape[:2]
    bbox = [int(v) for v in faces[0]] if len(faces) == 1 else None
    return {
        "ok": quality.ok,
        "saved": saved,
        "reason": quality.reason,
        "message": quality.message,
        "image_count": get_existing_count(person_key),
        "bbox": bbox,
        "frame_width": int(frame_w),
        "frame_height": int(frame_h),
    }

@app.post("/api/faces/enroll/restart")
async def restart_enrollment(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.register")
    person_key = payload.get("person_key", "").strip()
    camera_index = int(payload.get("camera_index", 0))
    start_index = int(payload.get("start_index", 0))
    
    try:
        start_native_capture_session(
            process_registry,
            camera_index=camera_index,
            person_key=person_key,
            start_index=start_index
        )
        return {"running": True}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.post("/api/faces/enroll/finalize")
async def finalize_enrollment(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.register")
    person_key = payload.get("person_key", "").strip()
    start_index = int(payload.get("start_index", 0))
    
    # Verify minimum required image count
    try:
        img_count = get_existing_count(person_key)
    except Exception:
        img_count = 0
        
    if img_count < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only {img_count} images captured. At least 8 valid images are required."
        )
        
    # Stop capture process first
    stop_native_capture_session(process_registry)
    process_registry["capture_mode"] = False
    
    # Run finalization (preprocess + embedding extraction + duplicate rejection + save pkl)
    try:
        res = await asyncio.to_thread(finalize_face_registration, person_key, start_index)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to preprocess images and extract embeddings: {str(e)}"
        )

    if not res.ok and res.stage == "duplicate_face":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=res.message,
        )

    if res.ok:
        from src.recognize import reload_db, reset_trackers
        reload_db()
        reset_trackers()

    return {
        "ok": res.ok,
        "stage": res.stage,
        "message": res.message,
        "valid_images": res.valid_images
    }

@app.post("/api/faces/enroll/cancel")
async def cancel_enrollment(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.register")
    person_key = payload.get("person_key", "").strip()
    
    stop_native_capture_session(process_registry)
    process_registry["capture_mode"] = False
    
    try:
        clear_person_data(person_key)
        return {"ok": True}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to clean up raw capture data: {str(e)}"
        )

# -----------------------------------------------------------------------------
# 7. DIAGNOSTICS & SYSTEM ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/api/recognition/stats")
async def get_recognition_stats(class_id: Optional[int] = None, limit: int = 50, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    scope = get_user_scope(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    try:
        df = attendance_service.get_recognition_stats(class_id, limit)
        rows = df.to_dict(orient="records")
        if not scope["all_access"] and class_id is None:
            allowed_cids = set(scope["class_ids"] or [])
            rows = [r for r in rows if r.get("class_id") in allowed_cids]
        return {"rows": rows}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.get("/api/recognition/events")
async def get_recognition_events(class_id: Optional[int] = None, limit: int = 100, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    scope = get_user_scope(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    # Fetch raw recognition event rows from SQLite DB
    conn = get_connection()
    try:
        if class_id:
            query = """
                SELECT id, class_id, student_db_key, decision, confidence, distance, gap, 
                       created_at, liveness_score, liveness_label, attack_type, attendance_logged,
                       live_score, print_score, replay_score, spoof_score
                FROM recognition_events
                WHERE class_id = ?
                ORDER BY created_at DESC LIMIT ?
            """
            cursor = conn.execute(query, (class_id, limit))
        elif not scope["all_access"]:
            cids = scope["class_ids"] or []
            if not cids:
                return {"rows": []}
            placeholders = ",".join("?" for _ in cids)
            query = f"""
                SELECT id, class_id, student_db_key, decision, confidence, distance, gap, 
                       created_at, liveness_score, liveness_label, attack_type, attendance_logged,
                       live_score, print_score, replay_score, spoof_score
                FROM recognition_events
                WHERE class_id IN ({placeholders})
                ORDER BY created_at DESC LIMIT ?
            """
            cursor = conn.execute(query, [*cids, limit])
        else:
            query = """
                SELECT id, class_id, student_db_key, decision, confidence, distance, gap, 
                       created_at, liveness_score, liveness_label, attack_type, attendance_logged,
                       live_score, print_score, replay_score, spoof_score
                FROM recognition_events
                ORDER BY created_at DESC LIMIT ?
            """
            cursor = conn.execute(query, (limit,))
            
        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        
        # Convert true/false boolean
        for r in rows:
            r["attendance_logged"] = bool(r["attendance_logged"])
            
        return {"rows": rows}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )
    finally:
        conn.close()

@app.get("/api/audit/logs")
async def get_audit_logs(limit: int = 50, current_user: dict = Depends(get_current_user)):
    check_any_permission(current_user, ["audit.view_all", "audit.view_dept"])
    scope = get_user_scope(current_user)
    try:
        fetch_limit = limit if scope["all_access"] else max(limit * 4, 200)
        df = audit_service.get_recent_logs(fetch_limit)
        rows = df.to_dict(orient="records")
        if not scope["all_access"]:
            dids = set(scope["department_ids"] or [])
            cids = set(scope["class_ids"] or [])
            conn = get_connection()
            try:
                class_names = {
                    r[0]
                    for r in conn.execute(
                        f"SELECT class_name FROM classes WHERE id IN ({','.join('?' for _ in cids)})",
                        list(cids),
                    ).fetchall()
                } if cids else set()
                dept_codes = {
                    r[0]
                    for r in conn.execute(
                        f"SELECT code FROM departments WHERE id IN ({','.join('?' for _ in dids)})",
                        list(dids),
                    ).fetchall()
                } if dids else set()
            finally:
                conn.close()
            scoped = []
            for r in rows:
                eid = str(r.get("entity_id") or "")
                etype = str(r.get("entity_type") or "")
                details = str(r.get("details") or "")
                matched = (
                    (etype == "class" and eid.isdigit() and int(eid) in cids)
                    or any(f"class={cn}" in details or cn in details for cn in class_names)
                    or any(f"dept={dc}" in details or f"department={dc}" in details for dc in dept_codes)
                    or r.get("department_id") in dids
                )
                if matched:
                    scoped.append(r)
            rows = scoped[:limit]
        return {"rows": rows}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.post("/api/integrity/check")
async def check_integrity(current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "system.integrity")
    try:
        report = validate_integrity()
        return {
            "ok": report.ok,
            "students_missing_face_embeddings": report.students_missing_face_embeddings,
            "face_embeddings_missing_students": report.face_embeddings_missing_students,
            "missing_raw_dirs": report.missing_raw_dirs,
            "missing_processed_dirs": report.missing_processed_dirs,
            "attendance_keys_missing_students": report.attendance_keys_missing_students,
            "errors": report.errors
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

# Fallback stub endpoint to satisfy API contract when browser HUD is not implemented
@app.get("/api/camera/hud")
async def get_camera_hud():
    # HUD details are strictly handled in subprocess memory; return 501 Not Implemented
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="HUD telemetry is local in subprocess memory; browser HUD is not supported."
    )


# -----------------------------------------------------------------------------
# 8. STUDENT SELF-SERVICE PORTAL ENDPOINTS (SELF ONLY)
# -----------------------------------------------------------------------------
class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


def _parse_iso_date(date_str: Optional[str], field_name: str) -> Optional[str]:
    if not date_str:
        return None
    cleaned = date_str.strip()
    if not cleaned:
        return None
    try:
        parsed = datetime.strptime(cleaned, "%Y-%m-%d").date()
        return parsed.isoformat()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {field_name} format. Expected YYYY-MM-DD."
        )


@app.post("/api/student/change-password")
async def student_change_password(
    payload: ChangePasswordRequest,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "student.self_view")
    user_id = current_user.get("id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user session."
        )
    ok, msg = change_user_password(user_id, payload.current_password, payload.new_password)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg
        )
    return {"ok": True, "message": msg}


@app.get("/api/student/me/attendance")
async def get_student_self_attendance(
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    """Return subject-wise attendance and daily calendar strictly for the logged-in student."""
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This portal is reserved for authenticated students."
        )

    student_id = int(current_user["student_id"])
    parsed_start = _parse_iso_date(start_date, "start_date")
    parsed_end = _parse_iso_date(end_date, "end_date")
    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Start date must be on or before end date."
        )

    try:
        return build_student_attendance_and_calendar(
            student_id,
            class_id=class_id,
            subject_id=subject_id,
            start_date=parsed_start,
            end_date=parsed_end,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))



# -----------------------------------------------------------------------------
# 9. TEACHER/ADMIN SUBJECTS, HOLIDAYS/EVENTS & STUDENT CALENDAR ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/api/subjects")
async def get_all_subjects(class_id: Optional[int] = None, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    subjects = list_subjects(class_id)
    scope = get_user_scope(current_user)
    if not scope["all_access"]:
        if scope["role"] == ROLE_TEACHER:
            allowed_sids = set(scope["subject_ids"] or [])
            subjects = [s for s in subjects if int(s["id"]) in allowed_sids]
        else:
            allowed_cids = set(scope["class_ids"] or [])
            subjects = [s for s in subjects if int(s["class_id"]) in allowed_cids]
    return {"subjects": subjects}


@app.get("/api/classes/{class_id}/subjects")
async def get_class_subjects(class_id: int, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    scope = _assert_class_scope(current_user, class_id)
    subjects = list_subjects(class_id)
    if not scope["all_access"] and scope["role"] == ROLE_TEACHER:
        allowed_sids = set(scope["subject_ids"] or [])
        subjects = [s for s in subjects if int(s["id"]) in allowed_sids]
    return {"subjects": subjects}


@app.post("/api/classes/{class_id}/subjects")
async def add_class_subject(class_id: int, payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "subject.manage")
    _assert_class_scope(current_user, class_id)
    subject_name = (payload.get("subject_name") or "").strip()
    subject_code = (payload.get("subject_code") or "").strip() or None
    teacher_name = (payload.get("teacher_name") or "").strip() or None
    try:
        created = create_subject(
            class_id=class_id,
            subject_name=subject_name,
            subject_code=subject_code,
            teacher_name=teacher_name,
            created_by=current_user.get("username"),
        )
        return created
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))


@app.delete("/api/subjects/{subject_id}")
async def remove_subject(subject_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "subject.manage")
    scope = get_user_scope(current_user)
    if not scope["all_access"]:
        conn = get_connection()
        try:
            row = conn.execute("SELECT class_id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        finally:
            conn.close()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found.")
        _assert_class_scope(current_user, int(row[0]))
    if not delete_subject(subject_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found.")
    return {"ok": True}


@app.get("/api/calendar/events")
async def get_calendar_events_endpoint(
    class_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    parsed_start = _parse_iso_date(start_date, "start_date")
    parsed_end = _parse_iso_date(end_date, "end_date")
    events = list_calendar_events(class_id, parsed_start, parsed_end)
    scope = get_user_scope(current_user)
    if not scope["all_access"]:
        allowed_cids = set(scope["class_ids"] or [])
        events = [e for e in events if e.get("class_id") is None or int(e["class_id"]) in allowed_cids]
    return {"events": events}


@app.post("/api/calendar/events")
async def add_calendar_event(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "calendar.manage")
    raw_class_id = payload.get("class_id")
    class_id = int(raw_class_id) if raw_class_id not in (None, "", 0, "0") else None
    scope = get_user_scope(current_user)
    if not scope["all_access"]:
        if class_id is not None:
            _assert_class_scope(current_user, class_id)
        elif not scope["department_ids"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Department or class scope required.")
    try:
        created = create_calendar_event(
            event_date=payload.get("event_date", ""),
            title=payload.get("title", ""),
            event_type=payload.get("event_type", ""),
            class_id=class_id,
            description=payload.get("description"),
            created_by=current_user.get("username"),
        )
        if not scope["all_access"] and scope["department_ids"]:
            conn = get_connection()
            try:
                conn.execute(
                    "UPDATE calendar_events SET department_id = ? WHERE id = ? AND department_id IS NULL",
                    (int(scope["department_ids"][0]), int(created["id"])),
                )
                conn.commit()
            finally:
                conn.close()
        return created
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.delete("/api/calendar/events/{event_id}")
async def remove_calendar_event(event_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "calendar.manage")
    scope = get_user_scope(current_user)
    if not scope["all_access"]:
        conn = get_connection()
        try:
            row = conn.execute("SELECT class_id, department_id FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
        finally:
            conn.close()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar event not found.")
        c_ok = row[0] is not None and int(row[0]) in (scope["class_ids"] or [])
        d_ok = row[1] is not None and int(row[1]) in (scope["department_ids"] or [])
        if not (c_ok or d_ok):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete institutional calendar events outside your department.")
    if not delete_calendar_event(event_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar event not found.")
    return {"ok": True}


@app.patch("/api/students/{student_id}/joining-date")
async def set_student_joining_date(
    student_id: int,
    payload: dict,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "roster.import")
    _assert_student_scope(current_user, student_id)
    try:
        return update_student_joining_date(student_id, payload.get("joining_date", ""))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.get("/api/staff/students/{student_id}/calendar")
async def get_student_calendar_for_staff(
    student_id: int,
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    _assert_student_scope(current_user, student_id)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    parsed_start = _parse_iso_date(start_date, "start_date")
    parsed_end = _parse_iso_date(end_date, "end_date")
    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Start date must be on or before end date."
        )
    try:
        return build_student_attendance_and_calendar(
            student_id,
            class_id=class_id,
            subject_id=subject_id,
            start_date=parsed_start,
            end_date=parsed_end,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# -----------------------------------------------------------------------------
# 10. STUDENT LEAVE APPLICATIONS & TEACHER INLINE DOCUMENT VIEWER
# -----------------------------------------------------------------------------
class LeaveReviewRequest(BaseModel):
    decision: str
    reviewer_note: Optional[str] = None


@app.get("/api/student/me/leaves")
async def get_my_leave_applications(current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only authenticated students can view their leave applications.",
        )
    return {"leaves": list_student_leaves(int(current_user["student_id"]))}


@app.post("/api/student/me/leaves")
async def submit_my_leave_application(
    leave_type: str = Form("MEDICAL"),
    title: str = Form(...),
    reason: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(...),
    class_id: Optional[str] = Form(None),
    subject_id: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "leave.apply")
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only authenticated students can submit leave applications.",
        )

    parsed_class_id = int(class_id) if class_id and class_id.strip().isdigit() else None
    parsed_subject_id = int(subject_id) if subject_id and subject_id.strip().isdigit() else None

    file_bytes = None
    file_name = None
    file_mime = None
    if file is not None and file.filename:
        file_bytes = await file.read()
        file_name = file.filename
        file_mime = file.content_type

    try:
        created = submit_leave_application(
            student_id=int(current_user["student_id"]),
            leave_type=leave_type,
            title=title,
            reason=reason,
            start_date=start_date,
            end_date=end_date,
            class_id=parsed_class_id,
            subject_id=parsed_subject_id,
            attachment_filename=file_name,
            attachment_bytes=file_bytes,
            attachment_mime=file_mime,
        )
        return created
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.delete("/api/student/me/leaves/{leave_id}")
async def withdraw_my_leave(leave_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "leave.apply")
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only authenticated students can withdraw leave applications.",
        )
    try:
        withdraw_student_leave(leave_id, int(current_user["student_id"]))
        return {"ok": True}
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.get("/api/leaves")
async def get_all_leave_applications(
    status_filter: Optional[str] = Query(None, alias="status"),
    class_id: Optional[int] = None,
    escalated_only: bool = False,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    return list_staff_leaves(
        status_filter=status_filter,
        class_id=class_id,
        user=current_user,
        escalated_only=escalated_only,
    )


@app.post("/api/leaves/{leave_id}/review")
async def review_student_leave(
    leave_id: int,
    payload: LeaveReviewRequest,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "leave.review")
    try:
        return review_leave_application(
            leave_id=leave_id,
            decision=payload.decision,
            reviewer_username=current_user.get("username") or "teacher",
            reviewer_note=payload.reviewer_note,
            acting_user=current_user,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.post("/api/leaves/{leave_id}/escalate")
async def escalate_student_leave(
    leave_id: int,
    payload: dict,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "leave.review")
    try:
        return escalate_leave_application(
            leave_id=leave_id,
            escalation_note=payload.get("escalation_note") or payload.get("note"),
            acting_user=current_user,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.get("/api/leaves/{leave_id}/attachment")
async def view_leave_attachment_inline(
    leave_id: int,
    current_user: dict = Depends(get_current_user),
):
    """Stream attached proof file inline (no forced download) for authorized staff or owning student."""
    try:
        file_path, orig_name, mime = get_leave_attachment_for_viewer(leave_id, current_user)
        return FileResponse(
            path=str(file_path),
            filename=orig_name,
            media_type=mime,
            content_disposition_type="inline",
            headers={"Cache-Control": "no-store"},
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))



# -----------------------------------------------------------------------------
# 11. TEACHER ROSTER MANAGEMENT, MANUAL ATTENDANCE & CUMULATIVE REPORTS
# -----------------------------------------------------------------------------
class AddSingleStudentRequest(BaseModel):
    mssv: str
    full_name: str
    joining_date: Optional[str] = None


class ManualAttendanceRequest(BaseModel):
    mssv: str
    status: str
    date: Optional[str] = None
    subject_id: Optional[int] = None
    reason: Optional[str] = None


@app.post("/api/classes/{class_id}/roster/add-student")
async def add_student_to_class_endpoint(
    class_id: int,
    payload: AddSingleStudentRequest,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "roster.import")
    _assert_class_scope(current_user, class_id)
    try:
        return add_single_student_to_class(
            class_id=class_id,
            mssv=payload.mssv,
            full_name=payload.full_name,
            joining_date=payload.joining_date,
            actor_username=current_user.get("username") or "teacher",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.delete("/api/classes/{class_id}/roster/{mssv}")
async def remove_student_from_class_endpoint(
    class_id: int,
    mssv: str,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "roster.import")
    _assert_class_scope(current_user, class_id)
    removed = remove_student_from_class(
        class_id=class_id,
        mssv=mssv,
        actor_username=current_user.get("username") or "teacher",
    )
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found in this class.")
    return {"ok": True}


@app.post("/api/classes/{class_id}/attendance/manual")
async def mark_manual_attendance_endpoint(
    class_id: int,
    payload: ManualAttendanceRequest,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "attendance.manual")
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, payload.subject_id)
    try:
        return manual_mark_attendance(
            class_id=class_id,
            mssv=payload.mssv,
            status_val=payload.status,
            target_date=payload.date,
            subject_id=payload.subject_id,
            actor_username=current_user.get("username") or "teacher",
            reason=payload.reason,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.get("/api/classes/{class_id}/attendance/daily")
async def get_daily_class_attendance_endpoint(
    class_id: int,
    target_date: Optional[str] = Query(None, alias="date"),
    deadline_hour: int = 8,
    deadline_minute: int = 0,
    subject_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    try:
        return get_class_daily_attendance(
            class_id=class_id,
            target_date=target_date,
            deadline_hour=deadline_hour,
            deadline_minute=deadline_minute,
            subject_id=subject_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.get("/api/classes/{class_id}/reports/summary")
async def get_cumulative_class_report_endpoint(
    class_id: int,
    subject_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    try:
        return get_class_cumulative_report(
            class_id=class_id,
            subject_id=subject_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.get("/api/classes/{class_id}/reports/summary.csv")
async def export_cumulative_class_report_csv(
    class_id: int,
    subject_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "report.export")
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    try:
        report = get_class_cumulative_report(
            class_id=class_id,
            subject_id=subject_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

    lines = ["Roll No,Full Name,Joining Date,Held Sessions,Present,Late,On Leave,Absent,Attended,Percentage,Defaulter"]
    for row in report["rows"]:
        safe_name = f"\"{str(row['full_name']).replace(chr(34), chr(34) * 2)}\""
        lines.append(
            f"{row['mssv']},{safe_name},{row['joining_date'] or ''},"
            f"{row['total_sessions']},{row['present']},{row['late']},{row['on_leave']},"
            f"{row['absent']},{row['attended']},{row['percentage']}%,"
            f"{'YES' if row['is_defaulter'] else 'NO'}"
        )
    csv_body = "\n".join(lines) + "\n"
    return Response(
        content=csv_body,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=cumulative_class_{class_id}.csv"},
    )


# -----------------------------------------------------------------------------
# 12. ADMIN USER GOVERNANCE & INSTITUTION ANALYTICS ENDPOINTS
# -----------------------------------------------------------------------------
class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: str = "teacher"
    department_ids: Optional[List[int]] = None


class UserStatusRequest(BaseModel):
    is_active: bool


class ResetPasswordRequest(BaseModel):
    new_password: str


@app.get("/api/admin/overview")
async def admin_institution_overview(current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "admin.overview")
    return get_institution_overview()


@app.get("/api/admin/users")
async def admin_get_users(
    role: Optional[str] = None,
    search: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "admin.users")
    return {"users": admin_list_users(role_filter=role, search=search)}


@app.post("/api/admin/users")
async def admin_create_user(
    payload: CreateUserRequest,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "admin.users")
    try:
        return create_staff_user(
            username=payload.username,
            password=payload.password,
            role=payload.role,
            acting_username=current_user.get("username") or "admin",
            department_ids=payload.department_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))


@app.put("/api/admin/users/{user_id}/departments")
async def admin_assign_user_departments(
    user_id: int,
    payload: dict,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "admin.users")
    try:
        return assign_user_departments(
            user_id=user_id,
            department_ids=payload.get("department_ids") or [],
            acting_username=current_user.get("username") or "admin",
        )
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.patch("/api/admin/users/{user_id}/status")
async def admin_toggle_user_status(
    user_id: int,
    payload: UserStatusRequest,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "admin.users")
    try:
        return set_user_active_status(
            user_id=user_id,
            is_active=payload.is_active,
            acting_user_id=int(current_user.get("id") or 0),
            acting_username=current_user.get("username") or "admin",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.post("/api/admin/users/{user_id}/reset-password")
async def admin_reset_password(
    user_id: int,
    payload: ResetPasswordRequest,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "admin.users")
    try:
        return reset_user_password(
            user_id=user_id,
            new_password=payload.new_password,
            acting_username=current_user.get("username") or "admin",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# -----------------------------------------------------------------------------
# 13. FOUR-ROLE INSTITUTION, HOD DEPARTMENT, ASSIGNMENTS & POLICY ENDPOINTS
# -----------------------------------------------------------------------------
@app.get("/api/departments")
async def get_departments(current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    return {"departments": list_departments(current_user)}


@app.post("/api/departments")
async def add_department(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "department.manage")
    try:
        return create_department(
            code=payload.get("code", ""),
            name=payload.get("name", ""),
            description=payload.get("description"),
            acting_username=current_user.get("username") or "admin",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))


@app.delete("/api/departments/{department_id}")
async def remove_department(department_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "department.manage")
    try:
        if not delete_department(department_id, current_user.get("username") or "admin"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.get("/api/programs")
async def get_programs(department_id: Optional[int] = None, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    if department_id is not None:
        try:
            assert_department_access(current_user, department_id)
        except PermissionError as e:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    return {"programs": list_programs(current_user, department_id=department_id)}


@app.post("/api/programs")
async def add_program(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "program.manage")
    try:
        return create_program(
            department_id=int(payload["department_id"]),
            code=payload.get("code", ""),
            name=payload.get("name", ""),
            duration_years=int(payload.get("duration_years", 4)),
            acting_username=current_user.get("username") or "admin",
        )
    except KeyError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="department_id is required.")
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))


@app.get("/api/hod/dashboard")
async def hod_dashboard_endpoint(current_user: dict = Depends(get_current_user)):
    check_any_permission(current_user, ["hod.dashboard", "admin.overview"])
    return get_hod_dashboard(current_user)


@app.get("/api/teachers")
async def get_teachers_scoped(current_user: dict = Depends(get_current_user)):
    check_any_permission(current_user, ["department.teachers", "assignment.manage", "admin.users"])
    return {"teachers": list_teachers_in_scope(current_user)}


@app.post("/api/teachers")
async def create_department_teacher(payload: dict, current_user: dict = Depends(get_current_user)):
    check_any_permission(current_user, ["department.teachers", "admin.users"])
    scope = get_user_scope(current_user)
    raw_dept = payload.get("department_id")
    dept_id = int(raw_dept) if raw_dept not in (None, "", 0, "0") else (
        scope["department_ids"][0] if scope["department_ids"] else None
    )
    if dept_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="department_id is required.")
    try:
        return create_hod_teacher_account(
            username=payload.get("username", ""),
            password=payload.get("password", ""),
            department_id=dept_id,
            acting_user=current_user,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))


@app.get("/api/assignments")
async def get_assignments(
    class_id: Optional[int] = None,
    teacher_user_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    return {
        "assignments": list_faculty_assignments(
            current_user,
            class_id=class_id,
            teacher_user_id=teacher_user_id,
        )
    }


@app.post("/api/assignments")
async def add_assignment(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "assignment.manage")
    try:
        return create_faculty_assignment(
            teacher_user_id=int(payload["teacher_user_id"]),
            class_id=int(payload["class_id"]),
            subject_id=int(payload["subject_id"]),
            academic_year=payload.get("academic_year"),
            acting_user=current_user,
        )
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="teacher_user_id, class_id, and subject_id are required.",
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.delete("/api/assignments/{assignment_id}")
async def remove_assignment(assignment_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "assignment.manage")
    try:
        if not delete_faculty_assignment(assignment_id, current_user):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
        return {"ok": True}
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))


@app.get("/api/policies")
async def get_policies_endpoint(current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    return {"policies": get_all_policies()}


@app.put("/api/policies")
async def update_policies_endpoint(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "policy.manage")
    try:
        return {"policies": update_policies(payload, current_user.get("username") or "admin")}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# -----------------------------------------------------------------------------
# 14. TIMETABLE, SUBSTITUTIONS, SESSION LOCKING & SECTION TRANSFER
# -----------------------------------------------------------------------------
@app.get("/api/timetable")
async def get_timetable_endpoint(
    class_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    if class_id is not None and current_user.get("role") != ROLE_STUDENT:
        _assert_class_scope(current_user, class_id)
    return {"slots": list_timetable_slots(current_user, class_id=class_id)}


@app.post("/api/timetable")
async def create_timetable_slot_endpoint(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "timetable.manage")
    try:
        raw_tid = payload.get("teacher_user_id")
        teacher_user_id = int(raw_tid) if raw_tid not in (None, "", 0, "0") else None
        return create_timetable_slot(
            class_id=int(payload["class_id"]),
            subject_id=int(payload["subject_id"]),
            day_of_week=int(payload["day_of_week"]),
            start_time=str(payload["start_time"]),
            end_time=str(payload["end_time"]),
            teacher_user_id=teacher_user_id,
            room=payload.get("room"),
            acting_user=current_user,
        )
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="class_id, subject_id, day_of_week, start_time, and end_time are required.",
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.delete("/api/timetable/{slot_id}")
async def delete_timetable_slot_endpoint(slot_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "timetable.manage")
    try:
        if not delete_timetable_slot(slot_id, current_user):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timetable slot not found.")
        return {"ok": True}
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))


@app.get("/api/substitutions")
async def get_substitutions_endpoint(
    class_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    return {"substitutions": list_substitutions(current_user, class_id=class_id)}


@app.post("/api/substitutions")
async def create_substitution_endpoint(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "substitution.manage")
    try:
        raw_orig = payload.get("original_teacher_id")
        raw_slot = payload.get("timetable_slot_id")
        return create_substitution(
            class_id=int(payload["class_id"]),
            subject_id=int(payload["subject_id"]),
            substitute_teacher_id=int(payload["substitute_teacher_id"]),
            sub_date=str(payload["sub_date"]),
            original_teacher_id=int(raw_orig) if raw_orig not in (None, "", 0, "0") else None,
            timetable_slot_id=int(raw_slot) if raw_slot not in (None, "", 0, "0") else None,
            reason=payload.get("reason"),
            acting_user=current_user,
        )
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="class_id, subject_id, substitute_teacher_id, and sub_date are required.",
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.post("/api/classes/{class_id}/attendance/lock")
async def lock_attendance_session_endpoint(
    class_id: int,
    payload: dict,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "attendance.lock")
    _assert_class_scope(current_user, class_id)
    raw_sub = payload.get("subject_id")
    subject_id = int(raw_sub) if raw_sub not in (None, "", 0, "0") else None
    try:
        return set_session_lock(
            class_id=class_id,
            session_date=str(payload.get("date") or datetime.now().date().isoformat()),
            subject_id=subject_id,
            locked=bool(payload.get("locked", True)),
            acting_user=current_user,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.post("/api/students/{student_id}/transfer")
async def transfer_student_endpoint(
    student_id: int,
    payload: dict,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "student.transfer")
    try:
        raw_from = payload.get("from_class_id")
        return transfer_student_section(
            student_id=student_id,
            from_class_id=int(raw_from) if raw_from not in (None, "", 0, "0") else None,
            to_class_id=int(payload["to_class_id"]),
            remove_from_old=bool(payload.get("remove_from_old", True)),
            acting_user=current_user,
        )
    except KeyError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="to_class_id is required.")
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# -----------------------------------------------------------------------------
# 15. ATTENDANCE CORRECTIONS, STUDENT DISPUTES, NOTICES & NOTIFICATIONS
# -----------------------------------------------------------------------------
@app.get("/api/corrections")
async def get_corrections_endpoint(
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    return {"corrections": list_corrections_and_disputes(current_user, status_filter=status_filter)}


@app.post("/api/corrections")
async def create_correction_endpoint(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "correction.request")
    try:
        raw_sub = payload.get("subject_id")
        return submit_correction_or_dispute(
            student_id=int(payload["student_id"]),
            class_id=int(payload["class_id"]),
            subject_id=int(raw_sub) if raw_sub not in (None, "", 0, "0") else None,
            target_date=str(payload["date"]),
            requested_status=str(payload["requested_status"]),
            reason=str(payload.get("reason") or ""),
            acting_user=current_user,
        )
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="student_id, class_id, date, requested_status, and reason are required.",
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.post("/api/corrections/{correction_id}/review")
async def review_correction_endpoint(
    correction_id: int,
    payload: dict,
    current_user: dict = Depends(get_current_user),
):
    check_permission(current_user, "correction.approve")
    try:
        return review_correction_or_dispute(
            correction_id=correction_id,
            decision=str(payload.get("decision") or ""),
            review_note=payload.get("review_note"),
            acting_user=current_user,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.get("/api/student/me/disputes")
async def get_my_disputes(current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Students only.")
    return {"disputes": list_corrections_and_disputes(current_user)}


@app.post("/api/student/me/disputes")
async def submit_my_dispute(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "dispute.submit")
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Students only.")
    try:
        raw_sub = payload.get("subject_id")
        return submit_correction_or_dispute(
            student_id=int(current_user["student_id"]),
            class_id=int(payload["class_id"]),
            subject_id=int(raw_sub) if raw_sub not in (None, "", 0, "0") else None,
            target_date=str(payload["date"]),
            requested_status=str(payload.get("requested_status") or "PRESENT"),
            reason=str(payload.get("reason") or ""),
            acting_user=current_user,
        )
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="class_id, date, and reason are required.",
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.get("/api/notices")
async def get_notices_endpoint(current_user: dict = Depends(get_current_user)):
    return {"notices": list_notices(current_user)}


@app.post("/api/notices")
async def publish_notice_endpoint(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "notice.publish")
    try:
        raw_dept = payload.get("department_id")
        raw_cls = payload.get("class_id")
        return create_notice(
            title=str(payload.get("title") or ""),
            body=str(payload.get("body") or ""),
            target_role=str(payload.get("target_role") or payload.get("audience") or "ALL"),
            department_id=int(raw_dept) if raw_dept not in (None, "", 0, "0") else None,
            class_id=int(raw_cls) if raw_cls not in (None, "", 0, "0") else None,
            priority=str(payload.get("priority") or "NORMAL"),
            acting_user=current_user,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.delete("/api/notices/{notice_id}")
async def remove_notice_endpoint(notice_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "notice.publish")
    try:
        if not delete_notice(notice_id, current_user):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notice not found.")
        return {"ok": True}
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))


@app.get("/api/notifications")
async def get_my_notifications(limit: int = 30, current_user: dict = Depends(get_current_user)):
    uid = current_user.get("id")
    if not uid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session.")
    return list_notifications(int(uid), limit=limit)


@app.post("/api/notifications/read")
async def mark_my_notifications_read(payload: Optional[dict] = None, current_user: dict = Depends(get_current_user)):
    uid = current_user.get("id")
    if not uid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session.")
    nid = payload.get("notification_id") if payload else None
    mark_notifications_read(int(uid), int(nid) if nid is not None else None)
    return {"ok": True}


# -----------------------------------------------------------------------------
# 16. FAST ROLL NO. SEARCH, TIME WINDOW STATUS & STUDENT SELF FACE ENROLLMENT
# -----------------------------------------------------------------------------
@app.get("/api/students/search")
async def search_students_fast(
    q: str = "",
    class_id: Optional[int] = None,
    limit: int = 30,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    if class_id is not None:
        _assert_class_scope(current_user, class_id)
    scope = get_user_scope(current_user)
    term = (q or "").strip().lower()
    conn = get_connection()
    try:
        clauses = ["1=1"]
        params: list = []
        if class_id is not None:
            clauses.append("cs.class_id = ?")
            params.append(int(class_id))
        elif not scope["all_access"]:
            cids = scope["class_ids"] or []
            if not cids:
                return {"students": []}
            ph = ",".join("?" for _ in cids)
            clauses.append(f"cs.class_id IN ({ph})")
            params.extend(cids)
        if term:
            like = f"%{term}%"
            clauses.append("(LOWER(s.mssv) LIKE ? OR LOWER(s.full_name) LIKE ?)")
            params.extend([like, like])

        where_sql = " AND ".join(clauses)
        rows = conn.execute(
            f"""
            SELECT DISTINCT s.id, s.mssv, s.full_name, s.db_key, s.joining_date, c.id, c.class_name
            FROM students s
            JOIN class_students cs ON cs.student_id = s.id
            JOIN classes c ON c.id = cs.class_id
            WHERE {where_sql}
            ORDER BY s.mssv ASC, c.class_name ASC
            LIMIT ?
            """,
            [*params, max(1, min(int(limit), 100))],
        ).fetchall()
        return {
            "students": [
                {
                    "id": int(r[0]),
                    "mssv": r[1],
                    "full_name": r[2],
                    "db_key": r[3],
                    "joining_date": r[4],
                    "class_id": int(r[5]),
                    "class_name": r[6],
                }
                for r in rows
            ]
        }
    finally:
        conn.close()


@app.get("/api/classes/{class_id}/attendance/window-status")
async def get_attendance_window_status(
    class_id: int,
    subject_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    _assert_class_scope(current_user, class_id)
    _assert_subject_scope(current_user, subject_id)
    return check_attendance_window(class_id=class_id, subject_id=subject_id)


def _resolve_student_person_key(student_id: int) -> tuple[str, bool]:
    import re

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT mssv, full_name, db_key FROM students WHERE id = ?",
            (int(student_id),),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student record not found.")
        mssv, full_name, db_key = row[0], row[1], row[2]
        if db_key and str(db_key).strip():
            return str(db_key).strip(), True
        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", f"{mssv}_{full_name}").strip("_")
        return safe_name or f"student_{student_id}", False
    finally:
        conn.close()


@app.get("/api/student/me/face-enroll/status")
async def student_face_enroll_status(current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.self_enroll")
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Students only.")
    person_key, already_linked = _resolve_student_person_key(int(current_user["student_id"]))
    return {
        "allowed": get_policy_bool("allow_student_self_enroll", True),
        "person_key": person_key,
        "face_enrolled": already_linked,
        "image_count": get_existing_count(person_key),
    }


@app.post("/api/student/me/face-enroll/frame")
async def student_face_enroll_frame(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.self_enroll")
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Students only.")
    if not get_policy_bool("allow_student_self_enroll", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Student self face enrollment is currently disabled by institutional policy.",
        )

    person_key, _ = _resolve_student_person_key(int(current_user["student_id"]))
    save_if_valid = bool(payload.get("save_if_valid", True))
    try:
        frame = _decode_base64_image(payload.get("image_base64", ""))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid camera frame: {str(e)}",
        )

    import cv2
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = _get_haar_cascade().detectMultiScale(gray, 1.1, 4, minSize=(30, 30))
    quality = assess_capture_frame(frame, faces)
    saved = False
    if quality.ok and save_if_valid:
        next_idx = _next_capture_index(person_key)
        save_captured_frame(person_key, frame, next_idx)
        saved = True

    frame_h, frame_w = frame.shape[:2]
    bbox = [int(v) for v in faces[0]] if len(faces) == 1 else None
    return {
        "ok": quality.ok,
        "saved": saved,
        "reason": quality.reason,
        "message": quality.message,
        "person_key": person_key,
        "image_count": get_existing_count(person_key),
        "bbox": bbox,
        "frame_width": int(frame_w),
        "frame_height": int(frame_h),
    }


@app.post("/api/student/me/face-enroll/finalize")
async def student_face_enroll_finalize(current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.self_enroll")
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Students only.")
    if not get_policy_bool("allow_student_self_enroll", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Student self face enrollment is currently disabled by institutional policy.",
        )

    sid = int(current_user["student_id"])
    person_key, _ = _resolve_student_person_key(sid)
    img_count = get_existing_count(person_key)
    if img_count < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only {img_count} valid photos captured. Please capture at least 8 photos first.",
        )

    res = await asyncio.to_thread(finalize_face_registration, person_key, 0)
    if not res.ok and res.stage == "duplicate_face":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=res.message)

    if res.ok:
        conn = get_connection()
        try:
            conn.execute("UPDATE students SET db_key = ? WHERE id = ?", (person_key, sid))
            conn.commit()
        finally:
            conn.close()
        from src.recognize import reload_db, reset_trackers
        reload_db()
        reset_trackers()
        write_audit_log(
            "student.self_face_enrolled",
            entity_type="student",
            entity_id=str(sid),
            details=f"mssv={current_user.get('mssv')};db_key={person_key};valid_images={res.valid_images}",
        )

    return {
        "ok": res.ok,
        "stage": res.stage,
        "message": res.message,
        "valid_images": res.valid_images,
        "person_key": person_key,
    }


@app.post("/api/student/me/face-enroll/cancel")
async def student_face_enroll_cancel(current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "face.self_enroll")
    if current_user.get("role") != ROLE_STUDENT or not current_user.get("student_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Students only.")
    person_key, already_linked = _resolve_student_person_key(int(current_user["student_id"]))
    if not already_linked:
        clear_person_data(person_key)
    return {"ok": True}

