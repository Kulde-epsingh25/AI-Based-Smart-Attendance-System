"""Service for student leave applications, attachment storage/inline viewing, and teacher approval."""

from datetime import datetime
from pathlib import Path
from typing import Optional
from uuid import uuid4

from app.auth import ROLE_ADMIN, ROLE_HOD, ROLE_TEACHER
from app.database import get_connection, write_audit_log
from services.scope_service import create_notification, get_user_scope

LEAVE_ATTACHMENT_DIR = Path("data/leave_attachments")
ALLOWED_ATTACHMENT_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".txt"}
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB


def _normalize_iso_date(val: str, field_name: str) -> str:
    cleaned = (val or "").strip()
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError(f"Invalid {field_name} format. Expected YYYY-MM-DD.")


def _infer_mime_type(ext: str, provided_mime: Optional[str]) -> str:
    mapping = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".txt": "text/plain",
    }
    if ext in mapping:
        return mapping[ext]
    return (provided_mime or "application/octet-stream").strip() or "application/octet-stream"


def _row_to_leave_dict(r) -> dict:
    return {
        "id": int(r[0]),
        "student_id": int(r[1]),
        "mssv": r[2],
        "full_name": r[3],
        "class_id": int(r[4]) if r[4] is not None else None,
        "class_name": r[5],
        "subject_id": int(r[6]) if r[6] is not None else None,
        "subject_name": r[7],
        "leave_type": r[8],
        "title": r[9],
        "reason": r[10],
        "start_date": r[11],
        "end_date": r[12],
        "has_attachment": bool(r[13]),
        "attachment_name": r[14],
        "attachment_mime": r[15],
        "status": r[16],
        "reviewer_username": r[17],
        "reviewer_note": r[18],
        "reviewed_at": r[19],
        "created_at": r[20],
        "escalated_to_admin": bool(r[21]) if len(r) > 21 and r[21] is not None else False,
        "escalation_note": r[22] if len(r) > 22 else None,
    }


_LEAVE_SELECT_SQL = """
    SELECT
        la.id, la.student_id, s.mssv, s.full_name,
        la.class_id, c.class_name,
        la.subject_id, sub.subject_name,
        la.leave_type, la.title, la.reason,
        la.start_date, la.end_date,
        la.attachment_path, la.attachment_name, la.attachment_mime,
        la.status, la.reviewer_username, la.reviewer_note, la.reviewed_at, la.created_at,
        la.escalated_to_admin, la.escalation_note
    FROM leave_applications la
    JOIN students s ON s.id = la.student_id
    LEFT JOIN classes c ON c.id = la.class_id
    LEFT JOIN subjects sub ON sub.id = la.subject_id
"""


def submit_leave_application(
    student_id: int,
    leave_type: str,
    title: str,
    reason: str,
    start_date: str,
    end_date: str,
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    attachment_filename: Optional[str] = None,
    attachment_bytes: Optional[bytes] = None,
    attachment_mime: Optional[str] = None,
) -> dict:
    clean_title = (title or "").strip()
    clean_reason = (reason or "").strip()
    clean_type = (leave_type or "MEDICAL").strip().upper()

    if not clean_title:
        raise ValueError("Leave title cannot be empty.")
    if not clean_reason:
        raise ValueError("Leave reason cannot be empty.")
    if clean_type not in {"MEDICAL", "ACADEMIC", "PERSONAL", "DUTY"}:
        clean_type = "OTHER"

    norm_start = _normalize_iso_date(start_date, "start_date")
    norm_end = _normalize_iso_date(end_date, "end_date")
    if norm_start > norm_end:
        raise ValueError("Start date must be on or before end date.")

    saved_rel_path = None
    saved_orig_name = None
    saved_mime = None

    if attachment_bytes is not None and len(attachment_bytes) > 0:
        if len(attachment_bytes) > MAX_ATTACHMENT_BYTES:
            raise ValueError("Attachment exceeds maximum size of 5 MB.")
        orig_name = Path(attachment_filename or "document.pdf").name
        ext = Path(orig_name).suffix.lower()
        if ext not in ALLOWED_ATTACHMENT_EXTS:
            raise ValueError(
                f"Unsupported attachment type '{ext or 'unknown'}'. Allowed: PDF, PNG, JPG, JPEG, WEBP, GIF, TXT."
            )
        LEAVE_ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)
        unique_name = f"leave_{student_id}_{uuid4().hex}{ext}"
        dest_path = (LEAVE_ATTACHMENT_DIR / unique_name).resolve()
        dest_path.write_bytes(attachment_bytes)
        saved_rel_path = unique_name
        saved_orig_name = orig_name
        saved_mime = _infer_mime_type(ext, attachment_mime)

    conn = get_connection()
    try:
        cur = conn.cursor()
        # Verify student exists and enrolled scope if class/subject specified
        st_row = cur.execute("SELECT id, mssv FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st_row:
            raise LookupError("Student profile not found.")

        enrolled_cids = {
            int(r[0])
            for r in cur.execute(
                "SELECT class_id FROM class_students WHERE student_id = ?",
                (student_id,),
            ).fetchall()
        }

        resolved_class_id = class_id
        if subject_id is not None:
            sub_row = cur.execute(
                "SELECT id, class_id FROM subjects WHERE id = ?",
                (subject_id,),
            ).fetchone()
            if not sub_row:
                raise LookupError("Subject not found.")
            sub_cid = int(sub_row[1])
            if sub_cid not in enrolled_cids:
                raise PermissionError("You are not enrolled in this subject.")
            resolved_class_id = sub_cid
        elif resolved_class_id is not None:
            if resolved_class_id not in enrolled_cids:
                raise PermissionError("You are not enrolled in this class.")
        elif enrolled_cids:
            resolved_class_id = min(enrolled_cids)

        now = datetime.now().isoformat()
        cur.execute(
            """
            INSERT INTO leave_applications (
                student_id, class_id, subject_id, leave_type, title, reason,
                start_date, end_date, attachment_path, attachment_name, attachment_mime,
                status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                student_id,
                resolved_class_id,
                subject_id,
                clean_type,
                clean_title,
                clean_reason,
                norm_start,
                norm_end,
                saved_rel_path,
                saved_orig_name,
                saved_mime,
                now,
            ),
        )
        conn.commit()
        leave_id = int(cur.lastrowid)
        row = cur.execute(
            f"{_LEAVE_SELECT_SQL} WHERE la.id = ?",
            (leave_id,),
        ).fetchone()
        write_audit_log(
            "leave.submitted",
            entity_type="leave_application",
            entity_id=str(leave_id),
            details=f"student_id={student_id};range={norm_start}..{norm_end};has_file={bool(saved_rel_path)}",
        )
        return _row_to_leave_dict(row)
    except Exception:
        # Clean up stored file if DB insertion failed
        if saved_rel_path:
            candidate = LEAVE_ATTACHMENT_DIR / saved_rel_path
            if candidate.exists():
                candidate.unlink(missing_ok=True)
        raise
    finally:
        conn.close()


def list_student_leaves(student_id: int) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            f"{_LEAVE_SELECT_SQL} WHERE la.student_id = ? ORDER BY la.created_at DESC, la.id DESC",
            (student_id,),
        ).fetchall()
        return [_row_to_leave_dict(r) for r in rows]
    finally:
        conn.close()


def list_staff_leaves(
    status_filter: Optional[str] = None,
    class_id: Optional[int] = None,
    user: Optional[dict] = None,
    escalated_only: bool = False,
) -> dict:
    scope = get_user_scope(user) if user else {"all_access": True, "class_ids": None}
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        scope_clauses = []
        scope_params: list = []

        if not scope["all_access"]:
            cids = scope.get("class_ids") or []
            if not cids:
                return {"leaves": [], "counts": {"PENDING": 0, "APPROVED": 0, "REJECTED": 0, "TOTAL": 0}}
            ph = ",".join("?" * len(cids))
            scope_clauses.append(f"la.class_id IN ({ph})")
            scope_params.extend(cids)

        if class_id is not None:
            if not scope["all_access"] and int(class_id) not in (scope.get("class_ids") or []):
                raise PermissionError("Cannot view leave applications outside your scope.")
            clauses.append("la.class_id = ?")
            params.append(class_id)

        if status_filter and status_filter.strip().upper() in {"PENDING", "APPROVED", "REJECTED"}:
            clauses.append("la.status = ?")
            params.append(status_filter.strip().upper())

        if escalated_only:
            clauses.append("la.escalated_to_admin = 1")

        all_clauses = scope_clauses + clauses
        all_params = scope_params + params
        where_sql = ("WHERE " + " AND ".join(all_clauses)) if all_clauses else ""
        rows = conn.execute(
            f"{_LEAVE_SELECT_SQL} {where_sql} ORDER BY CASE WHEN la.status='PENDING' THEN 0 ELSE 1 END, la.created_at DESC, la.id DESC",
            all_params,
        ).fetchall()

        cnt_clauses = list(scope_clauses)
        cnt_params = list(scope_params)
        if class_id is not None:
            cnt_clauses.append("la.class_id = ?")
            cnt_params.append(class_id)
        cnt_where = ("WHERE " + " AND ".join(cnt_clauses)) if cnt_clauses else ""
        counts = {"PENDING": 0, "APPROVED": 0, "REJECTED": 0, "TOTAL": 0}
        for st, cnt in conn.execute(
            f"SELECT la.status, COUNT(*) FROM leave_applications la {cnt_where} GROUP BY la.status",
            cnt_params,
        ).fetchall():
            key = (st or "PENDING").upper()
            if key in counts:
                counts[key] = int(cnt)
            counts["TOTAL"] += int(cnt)

        return {
            "leaves": [_row_to_leave_dict(r) for r in rows],
            "counts": counts,
        }
    finally:
        conn.close()


def review_leave_application(
    leave_id: int,
    decision: str,
    reviewer_username: str,
    reviewer_note: Optional[str] = None,
    acting_user: Optional[dict] = None,
) -> dict:
    norm_decision = (decision or "").strip().upper()
    if norm_decision not in {"APPROVED", "REJECTED"}:
        raise ValueError("Decision must be 'APPROVED' or 'REJECTED'.")

    clean_note = (reviewer_note or "").strip() or None
    now = datetime.now().isoformat()
    scope = get_user_scope(acting_user) if acting_user else {"all_access": True, "class_ids": None}

    conn = get_connection()
    try:
        cur = conn.cursor()
        exists = cur.execute(
            "SELECT id, student_id, class_id, title FROM leave_applications WHERE id = ?",
            (leave_id,),
        ).fetchone()
        if not exists:
            raise LookupError("Leave application not found.")
        if not scope["all_access"] and exists[2] is not None and int(exists[2]) not in (scope.get("class_ids") or []):
            raise PermissionError("Cannot review leave applications outside your authorized scope.")

        cur.execute(
            """
            UPDATE leave_applications
            SET status = ?, reviewer_username = ?, reviewer_note = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (norm_decision, reviewer_username, clean_note, now, leave_id),
        )
        conn.commit()
        row = cur.execute(
            f"{_LEAVE_SELECT_SQL} WHERE la.id = ?",
            (leave_id,),
        ).fetchone()
        student_user = cur.execute("SELECT id FROM users WHERE student_id = ?", (exists[1],)).fetchone()
        if student_user:
            create_notification(
                int(student_user[0]),
                f"Leave Request {norm_decision}",
                f"Your leave '{exists[3]}' was {norm_decision.lower()} by {reviewer_username}.",
                category="LEAVE",
                link_path="/student",
            )
        write_audit_log(
            f"leave.{norm_decision.lower()}",
            entity_type="leave_application",
            entity_id=str(leave_id),
            details=f"reviewer={reviewer_username}",
        )
        return _row_to_leave_dict(row)
    finally:
        conn.close()


def escalate_leave_application(leave_id: int, escalation_note: Optional[str], acting_user: dict) -> dict:
    scope = get_user_scope(acting_user)
    conn = get_connection()
    try:
        row = conn.execute("SELECT id, class_id, title FROM leave_applications WHERE id = ?", (leave_id,)).fetchone()
        if not row:
            raise LookupError("Leave application not found.")
        if not scope["all_access"] and row[1] is not None and int(row[1]) not in (scope.get("class_ids") or []):
            raise PermissionError("Cannot escalate leave outside your department.")
        conn.execute(
            "UPDATE leave_applications SET escalated_to_admin = 1, escalation_note = ? WHERE id = ?",
            ((escalation_note or "").strip() or f"Escalated by {acting_user.get('username')}", leave_id),
        )
        conn.commit()
        for (admin_uid,) in conn.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1").fetchall():
            create_notification(
                int(admin_uid),
                "Escalated Leave Request",
                f"Leave #{leave_id} ('{row[2]}') was escalated to Super Admin.",
                category="LEAVE_ESCALATION",
                link_path="/leaves",
            )
        full_row = conn.execute(f"{_LEAVE_SELECT_SQL} WHERE la.id = ?", (leave_id,)).fetchone()
        write_audit_log("leave.escalated", entity_type="leave_application", entity_id=str(leave_id), details=f"by={acting_user.get('username')}")
        return _row_to_leave_dict(full_row)
    finally:
        conn.close()


def get_leave_attachment_for_viewer(leave_id: int, current_user: dict) -> tuple[Path, str, str]:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT student_id, class_id, attachment_path, attachment_name, attachment_mime
            FROM leave_applications
            WHERE id = ?
            """,
            (leave_id,),
        ).fetchone()
        if not row:
            raise LookupError("Leave application not found.")

        owner_student_id, lv_cid, rel_path, orig_name, mime = row
        role = current_user.get("role")
        is_staff = role in {ROLE_ADMIN, ROLE_HOD, ROLE_TEACHER}
        is_owner = current_user.get("student_id") is not None and int(current_user["student_id"]) == int(owner_student_id)
        if not is_staff and not is_owner:
            raise PermissionError("You do not have permission to view this attachment.")
        if is_staff and role != ROLE_ADMIN and lv_cid is not None:
            scope = get_user_scope(current_user)
            if int(lv_cid) not in (scope.get("class_ids") or []):
                raise PermissionError("You do not have permission to view attachments outside your scope.")

        if not rel_path:
            raise LookupError("This leave application has no attached file.")

        base_dir = LEAVE_ATTACHMENT_DIR.resolve()
        target_path = (base_dir / rel_path).resolve()
        if base_dir not in target_path.parents or not target_path.exists():
            raise LookupError("Attachment file was not found on disk.")

        return target_path, (orig_name or target_path.name), (mime or "application/octet-stream")
    finally:
        conn.close()


def withdraw_student_leave(leave_id: int, student_id: int) -> bool:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT student_id, status, attachment_path FROM leave_applications WHERE id = ?",
            (leave_id,),
        ).fetchone()
        if not row:
            raise LookupError("Leave application not found.")
        owner_id, cur_status, rel_path = int(row[0]), (row[1] or "").upper(), row[2]
        if owner_id != int(student_id):
            raise PermissionError("You can only withdraw your own leave applications.")
        if cur_status != "PENDING":
            raise ValueError("Only PENDING leave applications can be withdrawn.")

        conn.execute("DELETE FROM leave_applications WHERE id = ?", (leave_id,))
        conn.commit()
        if rel_path:
            target = (LEAVE_ATTACHMENT_DIR.resolve() / rel_path).resolve()
            if LEAVE_ATTACHMENT_DIR.resolve() in target.parents and target.exists():
                target.unlink(missing_ok=True)
        write_audit_log(
            "leave.withdrawn",
            entity_type="leave_application",
            entity_id=str(leave_id),
            details=f"student_id={student_id}",
        )
        return True
    finally:
        conn.close()
