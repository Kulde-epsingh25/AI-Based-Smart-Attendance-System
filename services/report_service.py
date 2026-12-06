"""Teacher/staff services for manual attendance overrides, single-student roster ops, and cumulative reports."""

from datetime import date, datetime, time
from typing import Optional

from app.database import (
    get_connection,
    write_audit_log,
    _sync_face_identities,
    DB_PATH,
)
from app.backup import backup_sqlite_db
from services.academics_service import is_session_locked
from services.scope_service import get_policy_int


def _norm_iso(val: Optional[str], field_name: str, default_today: bool = False) -> Optional[str]:
    cleaned = (val or "").strip()
    if not cleaned:
        return date.today().isoformat() if default_today else None
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError(f"Invalid {field_name} format. Expected YYYY-MM-DD.")


def add_single_student_to_class(
    class_id: int,
    mssv: str,
    full_name: str,
    joining_date: Optional[str] = None,
    actor_username: str = "teacher",
) -> dict:
    clean_mssv = (mssv or "").strip()
    clean_name = (full_name or "").strip()
    if not clean_mssv:
        raise ValueError("Student Roll No. (MSSV) cannot be empty.")
    if not clean_name:
        raise ValueError("Student full name cannot be empty.")

    join_iso = _norm_iso(joining_date, "joining_date", default_today=True)

    conn = get_connection()
    try:
        cls = conn.execute("SELECT id FROM classes WHERE id = ?", (class_id,)).fetchone()
        if not cls:
            raise LookupError("Class not found.")

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO students (mssv, full_name, joining_date)
            VALUES (?, ?, ?)
            ON CONFLICT(mssv) DO UPDATE SET
                full_name = EXCLUDED.full_name,
                joining_date = COALESCE(students.joining_date, EXCLUDED.joining_date)
            """,
            (clean_mssv, clean_name, join_iso),
        )
        st_row = cur.execute(
            "SELECT id, mssv, full_name, db_key, joining_date FROM students WHERE mssv = ?",
            (clean_mssv,),
        ).fetchone()
        sid = int(st_row[0])
        cur.execute(
            "INSERT OR IGNORE INTO class_students (class_id, student_id) VALUES (?, ?)",
            (class_id, sid),
        )
        conn.commit()
        _sync_face_identities(conn)
        write_audit_log(
            "roster.student_added",
            entity_type="class",
            entity_id=str(class_id),
            details=f"mssv={clean_mssv};by={actor_username}",
        )
        return {
            "id": sid,
            "mssv": st_row[1],
            "full_name": st_row[2],
            "db_key": st_row[3],
            "joining_date": st_row[4],
        }
    finally:
        conn.close()


def remove_student_from_class(class_id: int, mssv: str, actor_username: str = "teacher") -> bool:
    clean_mssv = (mssv or "").strip()
    backup_sqlite_db(DB_PATH)
    conn = get_connection()
    try:
        st_row = conn.execute("SELECT id FROM students WHERE mssv = ?", (clean_mssv,)).fetchone()
        if not st_row:
            return False
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM class_students WHERE class_id = ? AND student_id = ?",
            (class_id, int(st_row[0])),
        )
        removed = cur.rowcount > 0
        conn.commit()
        if removed:
            write_audit_log(
                "roster.student_removed",
                entity_type="class",
                entity_id=str(class_id),
                details=f"mssv={clean_mssv};by={actor_username}",
            )
        return removed
    finally:
        conn.close()


def manual_mark_attendance(
    class_id: int,
    mssv: str,
    status_val: str,
    target_date: Optional[str] = None,
    subject_id: Optional[int] = None,
    actor_username: str = "teacher",
    reason: Optional[str] = None,
    bypass_lock: bool = False,
) -> dict:
    clean_status = (status_val or "").strip().upper()
    if clean_status not in {"PRESENT", "LATE", "ABSENT"}:
        raise ValueError("Status must be PRESENT, LATE, or ABSENT.")

    d_iso = _norm_iso(target_date, "date", default_today=True)
    if not bypass_lock and is_session_locked(class_id, d_iso, subject_id):
        raise PermissionError(
            "This attendance session is locked. Submit an Attendance Correction Request for HOD/Admin approval."
        )
    if not bypass_lock and d_iso == datetime.now().date().isoformat():
        from services.scope_service import check_attendance_window

        win = check_attendance_window(class_id=class_id, subject_id=subject_id)
        if not win["open"]:
            raise PermissionError(win["message"])
    clean_mssv = (mssv or "").strip()

    conn = get_connection()
    try:
        cur = conn.cursor()
        st = cur.execute(
            """
            SELECT s.id, s.mssv, s.full_name, s.db_key
            FROM students s
            JOIN class_students cs ON cs.student_id = s.id
            WHERE cs.class_id = ? AND LOWER(s.mssv) = LOWER(?)
            """,
            (class_id, clean_mssv),
        ).fetchone()
        if not st:
            raise LookupError("Student is not enrolled in this class.")

        sid, actual_mssv, full_name, db_key = int(st[0]), st[1], st[2], st[3]
        effective_key = db_key.strip() if isinstance(db_key, str) and db_key.strip() else actual_mssv

        if subject_id is not None:
            sub = cur.execute(
                "SELECT id FROM subjects WHERE id = ? AND class_id = ?",
                (subject_id, class_id),
            ).fetchone()
            if not sub:
                raise LookupError("Subject not found in this class.")

        # Ensure an attendance session exists on target_date
        sess = cur.execute(
            """
            SELECT id FROM attendance_sessions
            WHERE class_id = ? AND COALESCE(subject_id, 0) = COALESCE(?, 0)
              AND session_date = ? AND session_name = 'Default'
            """,
            (class_id, subject_id, d_iso),
        ).fetchone()
        now_iso = datetime.now().isoformat()
        if sess:
            session_id = int(sess[0])
        else:
            cur.execute(
                """
                INSERT INTO attendance_sessions (
                    class_id, subject_id, session_date, session_name, start_time,
                    deadline_hour, deadline_minute, created_at
                )
                VALUES (?, ?, ?, 'Default', ?, 8, 0, ?)
                """,
                (class_id, subject_id, d_iso, now_iso, now_iso),
            )
            session_id = int(cur.lastrowid)

        # Match existing row by student_id OR student_db_key
        existing = cur.execute(
            """
            SELECT id FROM attendance
            WHERE class_id = ? AND COALESCE(subject_id, 0) = COALESCE(?, 0) AND date = ?
              AND (student_id = ? OR student_db_key = ? OR student_db_key = ?)
            """,
            (class_id, subject_id, d_iso, sid, effective_key, actual_mssv),
        ).fetchone()

        if clean_status == "ABSENT":
            if existing:
                cur.execute("DELETE FROM attendance WHERE id = ?", (int(existing[0]),))
        else:
            from services.scope_service import get_policy_int

            conflict_mins = get_policy_int("duplicate_conflict_minutes", 60)
            stamp = f"{d_iso}T{datetime.now().strftime('%H:%M:%S')}"
            if conflict_mins > 0 and not bypass_lock and d_iso == datetime.now().date().isoformat():
                now_dt = datetime.now()
                other_rows = cur.execute(
                    """
                    SELECT a.class_id, COALESCE(cl.class_name, ''), a.timestamp, a.status
                    FROM attendance a
                    LEFT JOIN classes cl ON cl.id = a.class_id
                    WHERE (a.student_id = ? OR a.student_db_key = ? OR a.student_db_key = ?)
                      AND a.class_id != ? AND a.date = ? AND a.status IN ('PRESENT', 'LATE')
                    """,
                    (sid, effective_key, actual_mssv, class_id, d_iso),
                ).fetchall()
                for other_cid, other_cname, other_ts, _ in other_rows:
                    try:
                        diff_mins = abs((now_dt - datetime.fromisoformat(str(other_ts))).total_seconds()) / 60.0
                    except Exception:
                        diff_mins = 0.0
                    if diff_mins <= conflict_mins:
                        raise PermissionError(
                            f"Direct rejection: {full_name} ({actual_mssv}) was already marked in "
                            f"{other_cname or f'class #{other_cid}'} {int(diff_mins)}m ago. Cannot be present at two places simultaneously."
                        )
            if existing:
                cur.execute(
                    """
                    UPDATE attendance
                    SET status = ?, timestamp = ?, confidence = COALESCE(confidence, 1.0),
                        review_reason = ?, student_id = ?
                    WHERE id = ?
                    """,
                    (clean_status, stamp, (reason or "Manual teacher entry").strip(), sid, int(existing[0])),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO attendance (
                        student_db_key, class_id, subject_id, date, timestamp,
                        confidence, status, session_id, student_id, review_reason
                    )
                    VALUES (?, ?, ?, ?, ?, 1.0, ?, ?, ?, ?)
                    """,
                    (
                        effective_key,
                        class_id,
                        subject_id,
                        d_iso,
                        stamp,
                        clean_status,
                        session_id,
                        sid,
                        (reason or "Manual teacher entry").strip(),
                    ),
                )

        conn.commit()
        write_audit_log(
            "attendance.manual_override",
            entity_type="student",
            entity_id=actual_mssv,
            details=f"class_id={class_id};subject_id={subject_id};date={d_iso};status={clean_status};by={actor_username}",
        )
        return {
            "ok": True,
            "mssv": actual_mssv,
            "full_name": full_name,
            "date": d_iso,
            "subject_id": subject_id,
            "status": clean_status,
        }
    finally:
        conn.close()


def get_class_daily_attendance(
    class_id: int,
    target_date: Optional[str] = None,
    deadline_hour: int = 8,
    deadline_minute: int = 0,
    subject_id: Optional[int] = None,
) -> dict:
    d_iso = _norm_iso(target_date, "date", default_today=True)
    deadline_time = time(hour=deadline_hour, minute=deadline_minute)

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                s.id,
                s.mssv,
                s.full_name,
                s.db_key,
                a.timestamp,
                a.status,
                a.review_reason
            FROM students s
            JOIN class_students cs ON cs.student_id = s.id
            LEFT JOIN attendance a ON a.class_id = ?
                AND COALESCE(a.subject_id, 0) = COALESCE(?, 0)
                AND a.date = ?
                AND (a.student_id = s.id OR (s.db_key IS NOT NULL AND TRIM(s.db_key) != '' AND a.student_db_key = s.db_key) OR a.student_db_key = s.mssv)
            WHERE cs.class_id = ?
            ORDER BY s.full_name ASC
            """,
            (class_id, subject_id, d_iso, class_id),
        ).fetchall()

        formatted = []
        summary = {"present": 0, "late": 0, "absent": 0, "unknown": 0, "total": 0}
        for r in rows:
            sid, mssv, full_name, db_key, ts_raw, db_status, review_reason = r
            if ts_raw is None:
                status_val = "ABSENT" if (db_key and str(db_key).strip()) else "UNKNOWN"
                time_str = "--:--:--"
            else:
                try:
                    dt = datetime.fromisoformat(ts_raw)
                    time_str = dt.strftime("%H:%M:%S")
                    if review_reason:
                        status_val = (db_status or "PRESENT").upper()
                    else:
                        status_val = "PRESENT" if dt.time() <= deadline_time else "LATE"
                except Exception:
                    time_str = "--:--:--"
                    status_val = (db_status or "PRESENT").upper()

            formatted.append({
                "student_id": int(sid),
                "mssv": mssv,
                "full_name": full_name,
                "time": time_str,
                "status": status_val,
                "manual_override": bool(review_reason),
            })
            summary["total"] += 1
            if status_val == "PRESENT":
                summary["present"] += 1
            elif status_val == "LATE":
                summary["late"] += 1
            elif status_val == "ABSENT":
                summary["absent"] += 1
            else:
                summary["unknown"] += 1

        return {"date": d_iso, "rows": formatted, "summary": summary}
    finally:
        conn.close()


def get_class_cumulative_report(
    class_id: int,
    subject_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict:
    parsed_start = _norm_iso(start_date, "start_date", default_today=False)
    parsed_end = _norm_iso(end_date, "end_date", default_today=False) or date.today().isoformat()
    if parsed_start and parsed_start > parsed_end:
        raise ValueError("Start date must be on or before end date.")

    conn = get_connection()
    try:
        cur = conn.cursor()
        cls_row = cur.execute("SELECT id, class_name FROM classes WHERE id = ?", (class_id,)).fetchone()
        if not cls_row:
            raise LookupError("Class not found.")

        # Fetch roster students
        students = cur.execute(
            """
            SELECT s.id, s.mssv, s.full_name, s.db_key, s.joining_date
            FROM students s
            JOIN class_students cs ON cs.student_id = s.id
            WHERE cs.class_id = ?
            ORDER BY s.full_name ASC
            """,
            (class_id,),
        ).fetchall()

        # Holidays matching this class
        holiday_dates = {
            r[0]
            for r in cur.execute(
                """
                SELECT DISTINCT event_date
                FROM calendar_events
                WHERE event_type = 'HOLIDAY' AND (class_id IS NULL OR class_id = ?)
                """,
                (class_id,),
            ).fetchall()
        }

        # Held sessions: list of (subject_id, session_date)
        if subject_id is not None:
            sub_ids = [subject_id]
        else:
            sub_ids = [
                int(r[0])
                for r in cur.execute(
                    "SELECT id FROM subjects WHERE class_id = ?",
                    (class_id,),
                ).fetchall()
            ]

        held_sessions: list[tuple[Optional[int], str]] = []
        date_clauses = []
        d_params: list[str] = []
        if parsed_start:
            date_clauses.append("d >= ?")
            d_params.append(parsed_start)
        date_clauses.append("d <= ?")
        d_params.append(parsed_end)
        d_where = " AND ".join(date_clauses)

        if sub_ids:
            for sub_id in sub_ids:
                cur.execute(
                    f"""
                    SELECT DISTINCT d FROM (
                        SELECT session_date AS d FROM attendance_sessions WHERE class_id = ? AND subject_id = ?
                        UNION
                        SELECT date AS d FROM attendance WHERE class_id = ? AND subject_id = ?
                    )
                    WHERE {d_where}
                    """,
                    [class_id, sub_id, class_id, sub_id, *d_params],
                )
                for (d_str,) in cur.fetchall():
                    if d_str and d_str not in holiday_dates:
                        held_sessions.append((sub_id, d_str))
        else:
            cur.execute(
                f"""
                SELECT DISTINCT d FROM (
                    SELECT session_date AS d FROM attendance_sessions WHERE class_id = ? AND subject_id IS NULL
                    UNION
                    SELECT date AS d FROM attendance WHERE class_id = ? AND subject_id IS NULL
                )
                WHERE {d_where}
                """,
                [class_id, class_id, *d_params],
            )
            for (d_str,) in cur.fetchall():
                if d_str and d_str not in holiday_dates:
                    held_sessions.append((None, d_str))

        # Fetch approved leaves for students in this class
        leave_rows = cur.execute(
            """
            SELECT la.student_id, la.subject_id, la.start_date, la.end_date
            FROM leave_applications la
            JOIN class_students cs ON cs.student_id = la.student_id
            WHERE cs.class_id = ? AND la.status = 'APPROVED'
              AND (la.class_id IS NULL OR la.class_id = ?)
            """,
            (class_id, class_id),
        ).fetchall()
        leaves_by_student: dict[int, list[tuple[Optional[int], str, str]]] = {}
        for l_sid, l_sub_id, l_start, l_end in leave_rows:
            leaves_by_student.setdefault(int(l_sid), []).append(
                (int(l_sub_id) if l_sub_id is not None else None, l_start, l_end)
            )

        # Fetch all attendance marks for this class inside date window
        att_rows = cur.execute(
            """
            SELECT student_id, student_db_key, subject_id, date, status
            FROM attendance
            WHERE class_id = ? AND date <= ?
            """,
            (class_id, parsed_end),
        ).fetchall()
        att_by_id: dict[tuple[int, int, str], str] = {}
        att_by_key: dict[tuple[str, int, str], str] = {}
        for a_sid, a_key, a_sub, a_date, a_status in att_rows:
            sub_k = int(a_sub) if a_sub is not None else 0
            st_u = (a_status or "PRESENT").upper()
            if a_sid is not None:
                att_by_id[(int(a_sid), sub_k, a_date)] = st_u
            if a_key:
                att_by_key[(str(a_key), sub_k, a_date)] = st_u

        report_rows = []
        for s_id, mssv, full_name, db_key, join_date in students:
            sid_int = int(s_id)
            effective_join = join_date or parsed_start or "1900-01-01"
            present = 0
            late = 0
            on_leave = 0
            absent = 0
            counted = 0

            for sess_sub, sess_date in held_sessions:
                if sess_date < effective_join:
                    continue
                sub_k = int(sess_sub) if sess_sub is not None else 0
                mark = (
                    att_by_id.get((sid_int, sub_k, sess_date))
                    or (att_by_key.get((db_key, sub_k, sess_date)) if db_key else None)
                    or att_by_key.get((mssv, sub_k, sess_date))
                )
                if mark:
                    counted += 1
                    if mark == "LATE":
                        late += 1
                    elif mark == "ABSENT":
                        absent += 1
                    else:
                        present += 1
                else:
                    # Check approved leave
                    student_leaves = leaves_by_student.get(sid_int, [])
                    excused = any(
                        l_start <= sess_date <= l_end and (l_sub is None or sess_sub is None or l_sub == sess_sub)
                        for l_sub, l_start, l_end in student_leaves
                    )
                    if excused:
                        on_leave += 1
                    else:
                        counted += 1
                        absent += 1

            attended = present + late
            threshold = get_policy_int("attendance_threshold_pct", 75)
            pct = round((attended / counted) * 100, 1) if counted > 0 else 0.0
            is_defaulter = counted > 0 and pct < float(threshold)
            report_rows.append({
                "student_id": sid_int,
                "mssv": mssv,
                "full_name": full_name,
                "joining_date": join_date,
                "total_sessions": counted,
                "present": present,
                "late": late,
                "on_leave": on_leave,
                "absent": absent,
                "attended": attended,
                "percentage": pct,
                "is_defaulter": is_defaulter,
            })

        return {
            "class_id": int(cls_row[0]),
            "class_name": cls_row[1],
            "subject_id": subject_id,
            "start_date": parsed_start,
            "end_date": parsed_end,
            "rows": report_rows,
        }
    finally:
        conn.close()
