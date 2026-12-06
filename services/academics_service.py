"""Academic operations: Timetable, Faculty Substitution, Session Locking, Corrections/Disputes & Student Transfers."""

from datetime import date, datetime, timedelta
from typing import Optional

from app.auth import ROLE_ADMIN, ROLE_HOD, ROLE_STUDENT, ROLE_TEACHER
from app.database import get_connection, write_audit_log
from services.scope_service import (
    create_notification,
    get_policy_int,
    get_user_scope,
)


# -----------------------------------------------------------------------------
# Timetable Management
# -----------------------------------------------------------------------------
def list_timetable_slots(user: dict, class_id: Optional[int] = None) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        if not scope["all_access"]:
            if scope["role"] == ROLE_TEACHER:
                clauses.append(
                    "(ts.teacher_user_id = ? OR ts.id IN (SELECT timetable_slot_id FROM faculty_substitutions WHERE substitute_teacher_id = ? AND status = 'ACTIVE'))"
                )
                params.extend([int(scope["user_id"]), int(scope["user_id"])])
            else:
                cids = scope["class_ids"] or []
                if not cids:
                    return []
                ph = ",".join("?" * len(cids))
                clauses.append(f"ts.class_id IN ({ph})")
                params.extend(cids)
        if class_id is not None:
            clauses.append("ts.class_id = ?")
            params.append(int(class_id))

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"""
            SELECT ts.id, ts.class_id, c.class_name, ts.subject_id, sub.subject_name, sub.subject_code,
                   ts.teacher_user_id, u.username, ts.department_id,
                   ts.day_of_week, ts.start_time, ts.end_time, ts.room, ts.created_by, ts.created_at
            FROM timetable_slots ts
            JOIN classes c ON c.id = ts.class_id
            JOIN subjects sub ON sub.id = ts.subject_id
            LEFT JOIN users u ON u.id = ts.teacher_user_id
            {where_sql}
            ORDER BY ts.day_of_week ASC, ts.start_time ASC
            """,
            params,
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "class_id": int(r[1]),
                "class_name": r[2],
                "subject_id": int(r[3]),
                "subject_name": r[4],
                "subject_code": r[5],
                "teacher_user_id": int(r[6]) if r[6] is not None else None,
                "teacher_username": r[7],
                "department_id": int(r[8]) if r[8] is not None else None,
                "day_of_week": int(r[9]),
                "start_time": r[10],
                "end_time": r[11],
                "room": r[12],
                "created_by": r[13],
                "created_at": r[14],
            }
            for r in rows
        ]
    finally:
        conn.close()


def create_timetable_slot(
    class_id: int,
    subject_id: int,
    day_of_week: int,
    start_time: str,
    end_time: str,
    teacher_user_id: Optional[int],
    room: Optional[str],
    acting_user: dict,
) -> dict:
    if day_of_week not in range(0, 7):
        raise ValueError("day_of_week must be 0 (Monday) through 6 (Sunday).")
    if not (start_time or "").strip() or not (end_time or "").strip():
        raise ValueError("start_time and end_time are required.")

    scope = get_user_scope(acting_user)
    if not scope["all_access"] and int(class_id) not in (scope["class_ids"] or []):
        raise PermissionError("Cannot schedule timetable outside your department.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        cls_row = conn.execute("SELECT id, class_name, department_id FROM classes WHERE id = ?", (class_id,)).fetchone()
        if not cls_row:
            raise LookupError("Class not found.")
        sub_row = conn.execute(
            "SELECT id, class_id, subject_name, teacher_user_id FROM subjects WHERE id = ?",
            (subject_id,),
        ).fetchone()
        if not sub_row or int(sub_row[1]) != int(class_id):
            raise LookupError("Subject does not belong to this class.")

        eff_teacher = teacher_user_id if teacher_user_id is not None else sub_row[3]
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO timetable_slots (
                class_id, subject_id, teacher_user_id, department_id,
                day_of_week, start_time, end_time, room, created_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(class_id),
                int(subject_id),
                eff_teacher,
                cls_row[2],
                int(day_of_week),
                start_time.strip(),
                end_time.strip(),
                (room or "").strip() or None,
                acting_user.get("username"),
                now,
            ),
        )
        conn.commit()
        slot_id = int(cur.lastrowid)
        write_audit_log(
            "timetable.slot_created",
            entity_type="timetable_slot",
            entity_id=str(slot_id),
            details=f"class_id={class_id};subject_id={subject_id};day={day_of_week};by={acting_user.get('username')}",
        )
        return {
            "id": slot_id,
            "class_id": int(class_id),
            "class_name": cls_row[1],
            "subject_id": int(subject_id),
            "subject_name": sub_row[2],
            "teacher_user_id": eff_teacher,
            "day_of_week": int(day_of_week),
            "start_time": start_time.strip(),
            "end_time": end_time.strip(),
            "room": (room or "").strip() or None,
        }
    finally:
        conn.close()


def delete_timetable_slot(slot_id: int, acting_user: dict) -> bool:
    scope = get_user_scope(acting_user)
    conn = get_connection()
    try:
        row = conn.execute("SELECT id, class_id FROM timetable_slots WHERE id = ?", (slot_id,)).fetchone()
        if not row:
            return False
        if not scope["all_access"] and int(row[1]) not in (scope["class_ids"] or []):
            raise PermissionError("Cannot delete timetable slot outside your department.")
        conn.execute("DELETE FROM timetable_slots WHERE id = ?", (slot_id,))
        conn.commit()
        return True
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# Faculty Substitutions (HOD / Admin assigns temporary cover)
# -----------------------------------------------------------------------------
def list_substitutions(user: dict, class_id: Optional[int] = None) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        if not scope["all_access"]:
            if scope["role"] == ROLE_TEACHER:
                clauses.append("(fs.substitute_teacher_id = ? OR fs.original_teacher_id = ?)")
                params.extend([int(scope["user_id"]), int(scope["user_id"])])
            else:
                cids = scope["class_ids"] or []
                if not cids:
                    return []
                ph = ",".join("?" * len(cids))
                clauses.append(f"fs.class_id IN ({ph})")
                params.extend(cids)
        if class_id is not None:
            clauses.append("fs.class_id = ?")
            params.append(int(class_id))
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"""
            SELECT fs.id, fs.timetable_slot_id, fs.class_id, c.class_name,
                   fs.subject_id, sub.subject_name,
                   fs.original_teacher_id, orig.username,
                   fs.substitute_teacher_id, subu.username,
                   fs.sub_date, fs.reason, fs.status, fs.created_by, fs.created_at
            FROM faculty_substitutions fs
            JOIN classes c ON c.id = fs.class_id
            JOIN subjects sub ON sub.id = fs.subject_id
            LEFT JOIN users orig ON orig.id = fs.original_teacher_id
            JOIN users subu ON subu.id = fs.substitute_teacher_id
            {where_sql}
            ORDER BY fs.sub_date DESC, fs.id DESC
            """,
            params,
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "timetable_slot_id": int(r[1]) if r[1] is not None else None,
                "class_id": int(r[2]),
                "class_name": r[3],
                "subject_id": int(r[4]),
                "subject_name": r[5],
                "original_teacher_id": int(r[6]) if r[6] is not None else None,
                "original_teacher": r[7],
                "substitute_teacher_id": int(r[8]),
                "substitute_teacher": r[9],
                "sub_date": r[10],
                "reason": r[11],
                "status": r[12],
                "created_by": r[13],
                "created_at": r[14],
            }
            for r in rows
        ]
    finally:
        conn.close()


def create_substitution(
    class_id: int,
    subject_id: int,
    substitute_teacher_id: int,
    sub_date: str,
    original_teacher_id: Optional[int] = None,
    timetable_slot_id: Optional[int] = None,
    reason: Optional[str] = None,
    acting_user: Optional[dict] = None,
) -> dict:
    try:
        norm_date = datetime.strptime((sub_date or "").strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("Invalid sub_date format. Expected YYYY-MM-DD.")

    scope = get_user_scope(acting_user or {})
    if not scope["all_access"] and int(class_id) not in (scope["class_ids"] or []):
        raise PermissionError("Cannot create substitutions outside your department.")

    conn = get_connection()
    try:
        sub_row = conn.execute(
            "SELECT id, class_id, subject_name, teacher_user_id FROM subjects WHERE id = ?",
            (subject_id,),
        ).fetchone()
        if not sub_row or int(sub_row[1]) != int(class_id):
            raise LookupError("Subject not found in class.")
        t_row = conn.execute(
            "SELECT id, username FROM users WHERE id = ? AND is_active = 1",
            (substitute_teacher_id,),
        ).fetchone()
        if not t_row:
            raise LookupError("Substitute teacher account not found.")

        eff_orig = original_teacher_id if original_teacher_id is not None else sub_row[3]
        now = datetime.now().isoformat()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO faculty_substitutions (
                timetable_slot_id, class_id, subject_id, original_teacher_id,
                substitute_teacher_id, sub_date, reason, status, created_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
            """,
            (
                timetable_slot_id,
                int(class_id),
                int(subject_id),
                eff_orig,
                int(substitute_teacher_id),
                norm_date,
                (reason or "").strip() or None,
                (acting_user or {}).get("username"),
                now,
            ),
        )
        conn.commit()
        sid = int(cur.lastrowid)
        create_notification(
            int(substitute_teacher_id),
            "Faculty Substitution Assigned",
            f"You have been assigned to cover {sub_row[2]} on {norm_date}.",
            category="SUBSTITUTION",
            link_path="/live",
        )
        write_audit_log(
            "substitution.created",
            entity_type="faculty_substitution",
            entity_id=str(sid),
            details=f"sub_teacher={t_row[1]};date={norm_date}",
        )
        return {"id": sid, "sub_date": norm_date, "substitute_teacher": t_row[1], "subject_name": sub_row[2]}
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# Attendance Session Locking & Student Section Transfer
# -----------------------------------------------------------------------------
def is_session_locked(class_id: int, session_date: str, subject_id: Optional[int] = None) -> bool:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT is_locked FROM attendance_sessions
            WHERE class_id = ? AND COALESCE(subject_id, 0) = COALESCE(?, 0) AND session_date = ?
            LIMIT 1
            """,
            (class_id, subject_id, session_date),
        ).fetchone()
        if row and int(row[0] or 0) == 1:
            return True
        auto_days = get_policy_int("session_auto_lock_days", 30)
        if auto_days > 0:
            try:
                dt = date.fromisoformat(session_date)
                if (date.today() - dt).days > auto_days:
                    return True
            except ValueError:
                pass
        return False
    finally:
        conn.close()


def set_session_lock(
    class_id: int,
    session_date: str,
    subject_id: Optional[int],
    locked: bool,
    acting_user: dict,
) -> dict:
    try:
        norm_date = datetime.strptime((session_date or "").strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("Invalid session_date format. Expected YYYY-MM-DD.")

    scope = get_user_scope(acting_user)
    if not scope["all_access"] and int(class_id) not in (scope["class_ids"] or []):
        raise PermissionError("Cannot lock sessions outside your department.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        cur = conn.cursor()
        row = cur.execute(
            """
            SELECT id FROM attendance_sessions
            WHERE class_id = ? AND COALESCE(subject_id, 0) = COALESCE(?, 0) AND session_date = ?
            """,
            (class_id, subject_id, norm_date),
        ).fetchone()
        if row:
            cur.execute(
                "UPDATE attendance_sessions SET is_locked = ?, locked_by = ?, locked_at = ? WHERE id = ?",
                (1 if locked else 0, acting_user.get("username") if locked else None, now if locked else None, int(row[0])),
            )
        else:
            cur.execute(
                """
                INSERT INTO attendance_sessions (
                    class_id, subject_id, session_date, session_name, start_time,
                    deadline_hour, deadline_minute, is_locked, locked_by, locked_at, created_at
                )
                VALUES (?, ?, ?, 'Default', ?, 8, 0, ?, ?, ?, ?)
                """,
                (
                    class_id,
                    subject_id,
                    norm_date,
                    now,
                    1 if locked else 0,
                    acting_user.get("username") if locked else None,
                    now if locked else None,
                    now,
                ),
            )
        conn.commit()
        write_audit_log(
            "attendance.session_locked" if locked else "attendance.session_unlocked",
            entity_type="attendance_session",
            entity_id=f"{class_id}:{norm_date}",
            details=f"subject_id={subject_id};by={acting_user.get('username')}",
        )
        return {"ok": True, "class_id": class_id, "session_date": norm_date, "subject_id": subject_id, "locked": locked}
    finally:
        conn.close()


def transfer_student_section(
    student_id: int,
    from_class_id: Optional[int],
    to_class_id: int,
    remove_from_old: bool,
    acting_user: dict,
) -> dict:
    scope = get_user_scope(acting_user)
    if not scope["all_access"]:
        if int(to_class_id) not in (scope["class_ids"] or []):
            raise PermissionError("HOD can only transfer/promote students into classes in their department.")
        if from_class_id is not None and int(from_class_id) not in (scope["class_ids"] or []):
            raise PermissionError("Cannot transfer a student out of another department's class.")

    conn = get_connection()
    try:
        st = conn.execute("SELECT id, mssv, full_name FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            raise LookupError("Student not found.")
        dest = conn.execute("SELECT id, class_name FROM classes WHERE id = ?", (to_class_id,)).fetchone()
        if not dest:
            raise LookupError("Target class not found.")

        cur = conn.cursor()
        cur.execute(
            "INSERT OR IGNORE INTO class_students (class_id, student_id) VALUES (?, ?)",
            (int(to_class_id), int(student_id)),
        )
        if remove_from_old and from_class_id is not None and int(from_class_id) != int(to_class_id):
            cur.execute(
                "DELETE FROM class_students WHERE class_id = ? AND student_id = ?",
                (int(from_class_id), int(student_id)),
            )
        conn.commit()
        write_audit_log(
            "student.transferred",
            entity_type="student",
            entity_id=str(student_id),
            details=f"mssv={st[1]};from={from_class_id};to={to_class_id};by={acting_user.get('username')}",
        )
        return {"ok": True, "student_id": int(student_id), "mssv": st[1], "to_class_name": dest[1]}
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# Attendance Corrections & Student Disputes Workflow
# -----------------------------------------------------------------------------
def submit_correction_or_dispute(
    student_id: int,
    class_id: int,
    subject_id: Optional[int],
    target_date: str,
    requested_status: str,
    reason: str,
    acting_user: dict,
) -> dict:
    clean_status = (requested_status or "").strip().upper()
    if clean_status not in {"PRESENT", "LATE", "ABSENT"}:
        raise ValueError("requested_status must be PRESENT, LATE, or ABSENT.")
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise ValueError("A clear reason is required for correction/dispute requests.")
    try:
        norm_date = datetime.strptime((target_date or "").strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("Invalid target_date format. Expected YYYY-MM-DD.")

    role = acting_user.get("role")
    if role == ROLE_STUDENT:
        if int(acting_user.get("student_id") or 0) != int(student_id):
            raise PermissionError("Students can only submit disputes for their own attendance.")
        req_type = "DISPUTE"
    else:
        scope = get_user_scope(acting_user)
        if not scope["all_access"] and int(class_id) not in (scope["class_ids"] or []):
            raise PermissionError("Cannot submit correction for an unassigned class.")
        req_type = "CORRECTION"

    # Check institutional correction window for non-admins
    if role != ROLE_ADMIN:
        win_days = get_policy_int("correction_window_days", 7)
        if win_days > 0 and (date.today() - date.fromisoformat(norm_date)).days > win_days and role == ROLE_STUDENT:
            raise ValueError(f"Disputes can only be filed within {win_days} days of the session date.")

    conn = get_connection()
    try:
        cls_row = conn.execute("SELECT id, class_name, department_id FROM classes WHERE id = ?", (class_id,)).fetchone()
        if not cls_row:
            raise LookupError("Class not found.")
        st_row = conn.execute(
            """
            SELECT s.id, s.mssv, s.full_name, s.db_key
            FROM students s
            JOIN class_students cs ON cs.student_id = s.id
            WHERE s.id = ? AND cs.class_id = ?
            """,
            (student_id, class_id),
        ).fetchone()
        if not st_row:
            raise LookupError("Student is not enrolled in this class.")

        existing_att = conn.execute(
            """
            SELECT status FROM attendance
            WHERE class_id = ? AND COALESCE(subject_id, 0) = COALESCE(?, 0) AND date = ?
              AND (student_id = ? OR (student_db_key = ? OR student_db_key = ?))
            LIMIT 1
            """,
            (class_id, subject_id, norm_date, student_id, st_row[3] or "", st_row[1]),
        ).fetchone()
        current_status = existing_att[0] if existing_att else "ABSENT"

        now = datetime.now().isoformat()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO attendance_corrections (
                student_id, class_id, subject_id, department_id, target_date,
                requested_status, current_status, reason, request_type,
                requested_by_user_id, requested_by_role, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                int(student_id),
                int(class_id),
                subject_id,
                cls_row[2],
                norm_date,
                clean_status,
                current_status,
                clean_reason,
                req_type,
                int(acting_user["id"]),
                role,
                now,
            ),
        )
        conn.commit()
        cid = int(cur.lastrowid)
        write_audit_log(
            f"correction.{req_type.lower()}_submitted",
            entity_type="attendance_correction",
            entity_id=str(cid),
            details=f"student_id={student_id};date={norm_date};to={clean_status}",
        )
        return {
            "id": cid,
            "student_id": int(student_id),
            "mssv": st_row[1],
            "full_name": st_row[2],
            "class_id": int(class_id),
            "class_name": cls_row[1],
            "subject_id": subject_id,
            "target_date": norm_date,
            "current_status": current_status,
            "requested_status": clean_status,
            "request_type": req_type,
            "status": "PENDING",
            "created_at": now,
        }
    finally:
        conn.close()


def list_corrections_and_disputes(user: dict, status_filter: Optional[str] = None) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        if scope["role"] == ROLE_STUDENT:
            clauses.append("ac.student_id = ?")
            params.append(int(scope["student_id"]))
        elif not scope["all_access"]:
            cids = scope["class_ids"] or []
            if not cids:
                return []
            ph = ",".join("?" * len(cids))
            clauses.append(f"ac.class_id IN ({ph})")
            params.extend(cids)
        if status_filter and status_filter.strip().upper() in {"PENDING", "APPROVED", "REJECTED"}:
            clauses.append("ac.status = ?")
            params.append(status_filter.strip().upper())

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"""
            SELECT ac.id, ac.student_id, s.mssv, s.full_name,
                   ac.class_id, c.class_name, ac.subject_id, sub.subject_name,
                   ac.target_date, ac.current_status, ac.requested_status,
                   ac.reason, ac.request_type, ac.requested_by_user_id, ac.requested_by_role,
                   ac.status, ac.reviewed_by, ac.review_note, ac.reviewed_at, ac.created_at
            FROM attendance_corrections ac
            JOIN students s ON s.id = ac.student_id
            JOIN classes c ON c.id = ac.class_id
            LEFT JOIN subjects sub ON sub.id = ac.subject_id
            {where_sql}
            ORDER BY CASE WHEN ac.status='PENDING' THEN 0 ELSE 1 END, ac.id DESC
            """,
            params,
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "student_id": int(r[1]),
                "mssv": r[2],
                "full_name": r[3],
                "class_id": int(r[4]),
                "class_name": r[5],
                "subject_id": int(r[6]) if r[6] is not None else None,
                "subject_name": r[7],
                "target_date": r[8],
                "current_status": r[9],
                "requested_status": r[10],
                "reason": r[11],
                "request_type": r[12],
                "requested_by_user_id": int(r[13]),
                "requested_by_role": r[14],
                "status": r[15],
                "reviewed_by": r[16],
                "review_note": r[17],
                "reviewed_at": r[18],
                "created_at": r[19],
            }
            for r in rows
        ]
    finally:
        conn.close()


def review_correction_or_dispute(
    correction_id: int,
    decision: str,
    review_note: Optional[str],
    acting_user: dict,
) -> dict:
    clean_dec = (decision or "").strip().upper()
    if clean_dec not in {"APPROVED", "REJECTED"}:
        raise ValueError("Decision must be APPROVED or REJECTED.")

    scope = get_user_scope(acting_user)
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT ac.id, ac.student_id, s.mssv, ac.class_id, ac.subject_id,
                   ac.target_date, ac.requested_status, ac.requested_by_user_id, ac.reason
            FROM attendance_corrections ac
            JOIN students s ON s.id = ac.student_id
            WHERE ac.id = ?
            """,
            (correction_id,),
        ).fetchone()
        if not row:
            raise LookupError("Correction request not found.")

        _, sid, mssv, cid, sub_id, t_date, req_status, req_uid, req_reason = row
        if not scope["all_access"] and int(cid) not in (scope["class_ids"] or []):
            raise PermissionError("Cannot review corrections outside your department scope.")

        now = datetime.now().isoformat()
        conn.execute(
            "UPDATE attendance_corrections SET status = ?, reviewed_by = ?, review_note = ?, reviewed_at = ? WHERE id = ?",
            (clean_dec, acting_user.get("username"), (review_note or "").strip() or None, now, correction_id),
        )
        conn.commit()

        if clean_dec == "APPROVED":
            # Apply the approved attendance adjustment (bypasses session lock since HOD/Admin approved)
            from services.report_service import manual_mark_attendance
            manual_mark_attendance(
                class_id=int(cid),
                mssv=mssv,
                status_val=req_status,
                target_date=t_date,
                subject_id=int(sub_id) if sub_id is not None else None,
                actor_username=acting_user.get("username") or "hod",
                reason=f"Approved {req_status}: {req_reason}",
                bypass_lock=True,
            )

        create_notification(
            int(req_uid),
            f"Correction Request {clean_dec}",
            f"Your attendance request for {t_date} ({req_status}) was {clean_dec.lower()}.",
            category="CORRECTION",
        )
        write_audit_log(
            f"correction.{clean_dec.lower()}",
            entity_type="attendance_correction",
            entity_id=str(correction_id),
            details=f"mssv={mssv};date={t_date};by={acting_user.get('username')}",
        )
        return {"id": int(correction_id), "status": clean_dec, "reviewed_by": acting_user.get("username")}
    finally:
        conn.close()
