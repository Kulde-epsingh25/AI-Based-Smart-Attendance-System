"""Central Scope-Based Access Control (SBAC), policy helpers, and user notifications."""

from datetime import date, datetime
from typing import Optional

from app.auth import ROLE_ADMIN, ROLE_HOD, ROLE_STUDENT, ROLE_TEACHER
from app.database import get_connection


def get_policy(key: str, default: str = "") -> str:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT value FROM system_policies WHERE key = ?",
            (key,),
        ).fetchone()
        return str(row[0]) if row else default
    finally:
        conn.close()


def get_policy_bool(key: str, default: bool = False) -> bool:
    raw = get_policy(key, "true" if default else "false").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def get_policy_int(key: str, default: int = 0) -> int:
    try:
        return int(get_policy(key, str(default)).strip())
    except Exception:
        return default


def get_all_policies() -> dict[str, str]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT key, value, updated_by, updated_at FROM system_policies ORDER BY key ASC"
        ).fetchall()
        return {
            r[0]: {"value": r[1], "updated_by": r[2], "updated_at": r[3]}
            for r in rows
        }
    finally:
        conn.close()


def update_policies(updates: dict[str, str], acting_username: str) -> dict:
    allowed_keys = {
        "attendance_threshold_pct",
        "correction_window_days",
        "session_auto_lock_days",
        "allow_hod_create_teacher",
        "allow_hod_create_class",
        "enforce_attendance_window",
        "attendance_window_start",
        "attendance_window_end",
        "duplicate_conflict_minutes",
        "allow_student_self_enroll",
    }
    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        cur = conn.cursor()
        for k, v in updates.items():
            if k not in allowed_keys:
                raise ValueError(f"Unsupported policy key '{k}'.")
            str_v = str(v).strip()
            if k in {"attendance_window_start", "attendance_window_end"}:
                try:
                    datetime.strptime(str_v, "%H:%M")
                except ValueError:
                    raise ValueError(f"Policy '{k}' must use HH:MM 24-hour format.")
            cur.execute(
                """
                INSERT INTO system_policies (key, value, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (k, str_v, acting_username, now),
            )
        conn.commit()
        return get_all_policies()
    finally:
        conn.close()


def get_user_scope(user: dict) -> dict:
    """Resolve authoritative live scope from SQLite for the authenticated user."""
    role = (user or {}).get("role") or ""
    user_id = (user or {}).get("id")
    if role == ROLE_ADMIN:
        return {
            "role": ROLE_ADMIN,
            "user_id": user_id,
            "all_access": True,
            "department_ids": [],
            "class_ids": None,
            "subject_ids": None,
        }

    conn = get_connection()
    try:
        cur = conn.cursor()
        if role == ROLE_HOD:
            dept_rows = cur.execute(
                "SELECT department_id FROM user_departments WHERE user_id = ?",
                (int(user_id),),
            ).fetchall()
            dept_ids = sorted({int(r[0]) for r in dept_rows})
            if dept_ids:
                ph = ",".join("?" * len(dept_ids))
                cls_rows = cur.execute(
                    f"SELECT id FROM classes WHERE department_id IN ({ph})",
                    dept_ids,
                ).fetchall()
                class_ids = sorted({int(r[0]) for r in cls_rows})
                sub_rows = cur.execute(
                    f"SELECT id FROM subjects WHERE department_id IN ({ph})"
                    + (
                        f" OR class_id IN ({','.join('?' * len(class_ids))})"
                        if class_ids
                        else ""
                    ),
                    dept_ids + class_ids,
                ).fetchall()
                subject_ids = sorted({int(r[0]) for r in sub_rows})
            else:
                class_ids = []
                subject_ids = []
            return {
                "role": ROLE_HOD,
                "user_id": user_id,
                "all_access": False,
                "department_ids": dept_ids,
                "class_ids": class_ids,
                "subject_ids": subject_ids,
            }

        if role == ROLE_TEACHER:
            dept_rows = cur.execute(
                "SELECT department_id FROM user_departments WHERE user_id = ?",
                (int(user_id),),
            ).fetchall()
            dept_ids = sorted({int(r[0]) for r in dept_rows})

            assign_rows = cur.execute(
                """
                SELECT class_id, subject_id
                FROM faculty_assignments
                WHERE teacher_user_id = ? AND is_active = 1
                """,
                (int(user_id),),
            ).fetchall()
            # Also include active today substitutions for this teacher
            today_iso = date.today().isoformat()
            sub_rows = cur.execute(
                """
                SELECT class_id, subject_id
                FROM faculty_substitutions
                WHERE substitute_teacher_id = ? AND sub_date = ? AND status = 'ACTIVE'
                """,
                (int(user_id), today_iso),
            ).fetchall()

            pairs = {(int(r[0]), int(r[1])) for r in assign_rows + sub_rows}
            class_ids = sorted({p[0] for p in pairs})
            subject_ids = sorted({p[1] for p in pairs})
            return {
                "role": ROLE_TEACHER,
                "user_id": user_id,
                "all_access": False,
                "department_ids": dept_ids,
                "class_ids": class_ids,
                "subject_ids": subject_ids,
                "assigned_pairs": pairs,
            }

        if role == ROLE_STUDENT:
            sid = user.get("student_id")
            if sid:
                c_rows = cur.execute(
                    "SELECT class_id FROM class_students WHERE student_id = ?",
                    (int(sid),),
                ).fetchall()
                class_ids = sorted({int(r[0]) for r in c_rows})
            else:
                class_ids = []
            return {
                "role": ROLE_STUDENT,
                "user_id": user_id,
                "student_id": sid,
                "all_access": False,
                "department_ids": [],
                "class_ids": class_ids,
                "subject_ids": [],
            }

        return {
            "role": role,
            "user_id": user_id,
            "all_access": False,
            "department_ids": [],
            "class_ids": [],
            "subject_ids": [],
        }
    finally:
        conn.close()


def assert_department_access(user: dict, department_id: Optional[int]) -> dict:
    scope = get_user_scope(user)
    if scope["all_access"]:
        return scope
    if department_id is None or int(department_id) not in scope["department_ids"]:
        raise PermissionError("You do not have access to this department.")
    return scope


def assert_class_access(user: dict, class_id: int) -> dict:
    scope = get_user_scope(user)
    if scope["all_access"]:
        return scope
    if int(class_id) not in (scope["class_ids"] or []):
        raise PermissionError("You are not authorized to access this class.")
    return scope


def assert_subject_access(user: dict, subject_id: int) -> dict:
    scope = get_user_scope(user)
    if scope["all_access"]:
        return scope
    if int(subject_id) not in (scope["subject_ids"] or []):
        raise PermissionError("You are not authorized to access this subject.")
    return scope


def create_notification(
    user_id: int,
    title: str,
    message: str,
    category: str = "INFO",
    link_path: Optional[str] = None,
):
    if not user_id:
        return
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO notifications (user_id, title, message, category, link_path, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (int(user_id), title, message, category, link_path, datetime.now().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def list_notifications(user_id: int, limit: int = 30) -> dict:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, title, message, category, link_path, is_read, created_at
            FROM notifications
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (int(user_id), int(limit)),
        ).fetchall()
        unread = sum(1 for r in rows if int(r[5]) == 0)
        return {
            "unread_count": unread,
            "notifications": [
                {
                    "id": int(r[0]),
                    "title": r[1],
                    "message": r[2],
                    "category": r[3],
                    "link_path": r[4],
                    "is_read": int(r[5]) == 1,
                    "created_at": r[6],
                }
                for r in rows
            ],
        }
    finally:
        conn.close()


def mark_notifications_read(user_id: int, notification_id: Optional[int] = None):
    conn = get_connection()
    try:
        if notification_id is not None:
            conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                (int(notification_id), int(user_id)),
            )
        else:
            conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE user_id = ?",
                (int(user_id),),
            )
        conn.commit()
    finally:
        conn.close()


def check_attendance_window(
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
) -> dict:
    """Check whether live/manual attendance marking is open right now under policy & timetable rules."""
    enforce = get_policy_bool("enforce_attendance_window", False)
    start_str = get_policy("attendance_window_start", "08:00").strip() or "08:00"
    end_str = get_policy("attendance_window_end", "18:00").strip() or "18:00"
    conflict_mins = get_policy_int("duplicate_conflict_minutes", 60)

    if not enforce:
        return {
            "open": True,
            "enforce": False,
            "start": start_str,
            "end": end_str,
            "conflict_minutes": conflict_mins,
            "message": f"Attendance open (default policy; scheduled window {start_str}–{end_str} not enforced).",
        }

    now_dt = datetime.now()
    now_hm = now_dt.strftime("%H:%M")

    # 1. Check matching timetable slots for today (+- 15 min grace)
    if class_id is not None:
        conn = get_connection()
        try:
            dow = now_dt.weekday()
            q = "SELECT start_time, end_time FROM timetable_slots WHERE class_id = ? AND day_of_week = ?"
            params: list = [int(class_id), dow]
            if subject_id is not None:
                q += " AND subject_id = ?"
                params.append(int(subject_id))
            slots = conn.execute(q, params).fetchall()
            if slots:
                now_mins = now_dt.hour * 60 + now_dt.minute
                for s_t, e_t in slots:
                    try:
                        sh, sm = map(int, str(s_t).split(":")[:2])
                        eh, em = map(int, str(e_t).split(":")[:2])
                        if (sh * 60 + sm - 15) <= now_mins <= (eh * 60 + em + 15):
                            return {
                                "open": True,
                                "enforce": True,
                                "start": str(s_t),
                                "end": str(e_t),
                                "conflict_minutes": conflict_mins,
                                "message": f"Timetable lecture slot open ({s_t}–{e_t}).",
                            }
                    except Exception:
                        continue
        finally:
            conn.close()

    # 2. Check institutional window bounds
    in_window = start_str <= now_hm <= end_str
    return {
        "open": in_window,
        "enforce": True,
        "start": start_str,
        "end": end_str,
        "conflict_minutes": conflict_mins,
        "message": (
            f"Attendance window open ({start_str}–{end_str})."
            if in_window
            else f"Attendance closed: permitted hours are {start_str} to {end_str} (current time {now_hm})."
        ),
    }
