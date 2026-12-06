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

# Import authentication helpers
from app.auth import can_perform, PERMISSIONS, ROLE_ADMIN, ROLE_TEACHER, ROLE_STUDENT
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

# Configure CORS so the React frontend can connect
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, restrict this to the frontend origin (e.g. localhost:5173)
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
    """Reject non-staff roles (such as students) from teacher/admin read endpoints."""
    if user.get("role") not in {ROLE_ADMIN, ROLE_TEACHER}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff or admin privileges are required for this resource."
        )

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
        classes_df = class_service.get_classes()
        result = classes_df.to_dict(orient="records")
        return {"classes": result}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"SQLite database error: {str(e)}"
        )

@app.post("/api/classes")
async def create_class(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "class.delete")  # Admin class management permission
    class_name = payload.get("class_name", "").strip()
    if not class_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Class name cannot be empty."
        )
    
    # Check duplicate class name
    classes_df = class_service.get_classes()
    classes = classes_df.to_dict(orient="records")
    for c in classes:
        name = c["class_name"]
        if name.lower() == class_name.lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Class name already exists."
            )
            
    class_id = class_service.create_class(class_name)
    if not class_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create class."
        )
    return {"id": class_id, "class_name": class_name}

@app.delete("/api/classes/{class_id}")
async def delete_class(class_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "class.delete")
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
    try:
        all_students_df = student_service.get_all_students()
        all_students = all_students_df.to_dict(orient="records")
        result = []
        for s in all_students:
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
    
    # Check if face enrollment capture is currently running
    if process_registry["capture_mode"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot start attendance camera while face enrollment capture is active."
        )
        
    camera_index = int(payload.get("camera_index", 0))
    deadline_hour = int(payload.get("deadline_hour", 8))
    deadline_minute = int(payload.get("deadline_minute", 0))
    profile = payload.get("profile", "default")
    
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
            profile=profile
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
    from src.recognize import reset_trackers
    reset_trackers()
    return {"ok": True}

@app.post("/api/classes/{class_id}/camera/frame")
async def process_browser_camera_frame(class_id: int, payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "attendance.run")
    deadline_hour = int(payload.get("deadline_hour", 8))
    deadline_minute = int(payload.get("deadline_minute", 0))
    raw_subject_id = payload.get("subject_id")
    subject_id = int(raw_subject_id) if raw_subject_id not in (None, "", 0, "0") else None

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
    
    # Run finalization (preprocess + embedding extraction + save pkl)
    try:
        res = await asyncio.to_thread(finalize_face_registration, person_key, start_index)
        
        # Reload Face DB
        from src.recognize import reload_db, reset_trackers
        reload_db()
        reset_trackers()
        
        return {
            "ok": res.ok,
            "stage": res.stage,
            "message": res.message,
            "valid_images": res.valid_images
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to preprocess images and extract embeddings: {str(e)}"
        )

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
    try:
        df = attendance_service.get_recognition_stats(class_id, limit)
        return {"rows": df.to_dict(orient="records")}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.get("/api/recognition/events")
async def get_recognition_events(class_id: Optional[int] = None, limit: int = 100, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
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
    check_permission(current_user, "admin.users")
    try:
        df = audit_service.get_recent_logs(limit)
        return {"rows": df.to_dict(orient="records")}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

@app.post("/api/integrity/check")
async def check_integrity(current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "admin.users")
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
    return {"subjects": list_subjects(class_id)}


@app.get("/api/classes/{class_id}/subjects")
async def get_class_subjects(class_id: int, current_user: dict = Depends(get_current_user)):
    check_staff(current_user)
    return {"subjects": list_subjects(class_id)}


@app.post("/api/classes/{class_id}/subjects")
async def add_class_subject(class_id: int, payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "subject.manage")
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
    parsed_start = _parse_iso_date(start_date, "start_date")
    parsed_end = _parse_iso_date(end_date, "end_date")
    return {"events": list_calendar_events(class_id, parsed_start, parsed_end)}


@app.post("/api/calendar/events")
async def add_calendar_event(payload: dict, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "calendar.manage")
    raw_class_id = payload.get("class_id")
    class_id = int(raw_class_id) if raw_class_id not in (None, "", 0, "0") else None
    try:
        return create_calendar_event(
            event_date=payload.get("event_date", ""),
            title=payload.get("title", ""),
            event_type=payload.get("event_type", ""),
            class_id=class_id,
            description=payload.get("description"),
            created_by=current_user.get("username"),
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.delete("/api/calendar/events/{event_id}")
async def remove_calendar_event(event_id: int, current_user: dict = Depends(get_current_user)):
    check_permission(current_user, "calendar.manage")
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
    current_user: dict = Depends(get_current_user),
):
    check_staff(current_user)
    return list_staff_leaves(status_filter=status_filter, class_id=class_id)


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
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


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
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))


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

