"""Services for teacher-defined subjects, holidays/events, student joining dates, and calendars."""

from datetime import date, datetime, timedelta
from typing import Optional

from app.database import get_connection, write_audit_log
from app.backup import backup_sqlite_db
from app.database import DB_PATH
from services.scope_service import get_policy_int


def list_subjects(class_id: Optional[int] = None) -> list[dict]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        if class_id is not None:
            cur.execute(
                """
                SELECT s.id, s.class_id, c.class_name, s.subject_name, s.subject_code, s.teacher_name, s.created_by, s.created_at
                FROM subjects s
                JOIN classes c ON c.id = s.class_id
                WHERE s.class_id = ?
                ORDER BY s.subject_name ASC
                """,
                (class_id,),
            )
        else:
            cur.execute(
                """
                SELECT s.id, s.class_id, c.class_name, s.subject_name, s.subject_code, s.teacher_name, s.created_by, s.created_at
                FROM subjects s
                JOIN classes c ON c.id = s.class_id
                ORDER BY c.class_name ASC, s.subject_name ASC
                """
            )
        rows = cur.fetchall()
        return [
            {
                "id": int(r[0]),
                "class_id": int(r[1]),
                "class_name": r[2],
                "subject_name": r[3],
                "subject_code": r[4],
                "teacher_name": r[5],
                "created_by": r[6],
                "created_at": r[7],
            }
            for r in rows
        ]
    finally:
        conn.close()


def create_subject(
    class_id: int,
    subject_name: str,
    subject_code: Optional[str] = None,
    teacher_name: Optional[str] = None,
    created_by: Optional[str] = None,
) -> dict:
    clean_name = (subject_name or "").strip()
    if not clean_name:
        raise ValueError("Subject name cannot be empty.")

    clean_code = (subject_code or "").strip() or None
    clean_teacher = (teacher_name or "").strip() or None
    now = datetime.now().isoformat()

    conn = get_connection()
    try:
        cur = conn.cursor()
        cls = cur.execute("SELECT id, class_name, department_id FROM classes WHERE id = ?", (class_id,)).fetchone()
        if not cls:
            raise LookupError("Class not found.")

        dup = cur.execute(
            "SELECT id FROM subjects WHERE class_id = ? AND LOWER(subject_name) = LOWER(?)",
            (class_id, clean_name),
        ).fetchone()
        if dup:
            raise FileExistsError("Subject already exists in this class.")

        cur.execute(
            """
            INSERT INTO subjects (class_id, department_id, subject_name, subject_code, teacher_name, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (class_id, cls[2], clean_name, clean_code, clean_teacher, created_by, now),
        )
        conn.commit()
        subject_id = int(cur.lastrowid)
        write_audit_log(
            "subject.created",
            entity_type="subject",
            entity_id=str(subject_id),
            details=f"class_id={class_id};subject_name={clean_name}",
        )
        return {
            "id": subject_id,
            "class_id": int(class_id),
            "class_name": cls[1],
            "subject_name": clean_name,
            "subject_code": clean_code,
            "teacher_name": clean_teacher,
            "created_by": created_by,
            "created_at": now,
        }
    finally:
        conn.close()


def delete_subject(subject_id: int) -> bool:
    backup_sqlite_db(DB_PATH)
    conn = get_connection()
    try:
        cur = conn.cursor()
        row = cur.execute("SELECT id FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not row:
            return False
        cur.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        conn.commit()
        write_audit_log("subject.deleted", entity_type="subject", entity_id=str(subject_id))
        return True
    finally:
        conn.close()


def list_calendar_events(
    class_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list[dict]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        clauses = []
        params: list = []
        if class_id is not None:
            clauses.append("(ce.class_id IS NULL OR ce.class_id = ?)")
            params.append(class_id)
        if start_date:
            clauses.append("ce.event_date >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("ce.event_date <= ?")
            params.append(end_date)

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        cur.execute(
            f"""
            SELECT ce.id, ce.event_date, ce.title, ce.event_type, ce.class_id, c.class_name, ce.description, ce.created_by, ce.created_at
            FROM calendar_events ce
            LEFT JOIN classes c ON c.id = ce.class_id
            {where_sql}
            ORDER BY ce.event_date DESC, ce.id DESC
            """,
            params,
        )
        return [
            {
                "id": int(r[0]),
                "event_date": r[1],
                "title": r[2],
                "event_type": r[3],
                "class_id": int(r[4]) if r[4] is not None else None,
                "class_name": r[5] if r[4] is not None else "All Classes",
                "description": r[6],
                "created_by": r[7],
                "created_at": r[8],
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def create_calendar_event(
    event_date: str,
    title: str,
    event_type: str,
    class_id: Optional[int] = None,
    description: Optional[str] = None,
    created_by: Optional[str] = None,
) -> dict:
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("Event title cannot be empty.")

    try:
        normalized_date = datetime.strptime((event_date or "").strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("Invalid event_date format. Expected YYYY-MM-DD.")

    normalized_type = (event_type or "").strip().upper()
    if normalized_type not in {"HOLIDAY", "EVENT"}:
        raise ValueError("event_type must be 'HOLIDAY' or 'EVENT'.")

    clean_desc = (description or "").strip() or None
    now = datetime.now().isoformat()

    conn = get_connection()
    try:
        cur = conn.cursor()
        class_name = "All Classes"
        if class_id is not None:
            cls = cur.execute("SELECT class_name FROM classes WHERE id = ?", (class_id,)).fetchone()
            if not cls:
                raise LookupError("Class not found.")
            class_name = cls[0]

        cur.execute(
            """
            INSERT INTO calendar_events (event_date, title, event_type, class_id, description, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (normalized_date, clean_title, normalized_type, class_id, clean_desc, created_by, now),
        )
        conn.commit()
        event_id = int(cur.lastrowid)
        write_audit_log(
            "calendar.event_created",
            entity_type="calendar_event",
            entity_id=str(event_id),
            details=f"date={normalized_date};type={normalized_type};title={clean_title}",
        )
        return {
            "id": event_id,
            "event_date": normalized_date,
            "title": clean_title,
            "event_type": normalized_type,
            "class_id": int(class_id) if class_id is not None else None,
            "class_name": class_name,
            "description": clean_desc,
            "created_by": created_by,
            "created_at": now,
        }
    finally:
        conn.close()


def delete_calendar_event(event_id: int) -> bool:
    conn = get_connection()
    try:
        cur = conn.cursor()
        row = cur.execute("SELECT id FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
        if not row:
            return False
        cur.execute("DELETE FROM calendar_events WHERE id = ?", (event_id,))
        conn.commit()
        write_audit_log("calendar.event_deleted", entity_type="calendar_event", entity_id=str(event_id))
        return True
    finally:
        conn.close()


def update_student_joining_date(student_id: int, joining_date: str) -> dict:
    try:
        normalized = datetime.strptime((joining_date or "").strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("Invalid joining_date format. Expected YYYY-MM-DD.")

    conn = get_connection()
    try:
        cur = conn.cursor()
        row = cur.execute(
            "SELECT id, mssv, full_name FROM students WHERE id = ?",
            (student_id,),
        ).fetchone()
        if not row:
            raise LookupError("Student not found.")
        cur.execute(
            "UPDATE students SET joining_date = ? WHERE id = ?",
            (normalized, student_id),
        )
        conn.commit()
        write_audit_log(
            "student.joining_date_updated",
            entity_type="student",
            entity_id=str(student_id),
            details=f"joining_date={normalized}",
        )
        return {
            "id": int(row[0]),
            "mssv": row[1],
            "full_name": row[2],
            "joining_date": normalized,
        }
    finally:
        conn.close()


def build_student_attendance_and_calendar(
    student_id: int,
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict:
    """Compute subject-wise attendance and daily calendar from joining_date till today for a student."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        student_row = cur.execute(
            "SELECT id, mssv, full_name, db_key, joining_date FROM students WHERE id = ?",
            (student_id,),
        ).fetchone()
        if not student_row:
            raise LookupError("Student profile not found.")

        sid, mssv, full_name, db_key, raw_joining_date = student_row
        db_key_clean = db_key.strip() if isinstance(db_key, str) and db_key.strip() else None
        today_str = date.today().isoformat()
        joining_date_str = raw_joining_date.strip() if isinstance(raw_joining_date, str) and raw_joining_date.strip() else today_str

        # Classes this student belongs to (Class != Subject)
        cur.execute(
            """
            SELECT c.id, c.class_name
            FROM classes c
            JOIN class_students cs ON cs.class_id = c.id
            WHERE cs.student_id = ?
            ORDER BY c.class_name ASC
            """,
            (sid,),
        )
        enrolled_classes = [{"id": int(r[0]), "class_name": r[1]} for r in cur.fetchall()]
        enrolled_class_ids = [c["id"] for c in enrolled_classes]

        if class_id is not None and class_id not in enrolled_class_ids:
            raise PermissionError("Student is not enrolled in the requested class.")

        # Teacher-defined subjects across enrolled classes
        if enrolled_class_ids:
            placeholders = ",".join("?" * len(enrolled_class_ids))
            cur.execute(
                f"""
                SELECT s.id, s.class_id, c.class_name, s.subject_name, s.subject_code, s.teacher_name
                FROM subjects s
                JOIN classes c ON c.id = s.class_id
                WHERE s.class_id IN ({placeholders})
                ORDER BY c.class_name ASC, s.subject_name ASC
                """,
                enrolled_class_ids,
            )
            enrolled_subjects = [
                {
                    "id": int(r[0]),
                    "class_id": int(r[1]),
                    "class_name": r[2],
                    "subject_name": r[3],
                    "subject_code": r[4],
                    "teacher_name": r[5],
                }
                for r in cur.fetchall()
            ]
        else:
            enrolled_subjects = []

        if subject_id is not None and not any(s["id"] == subject_id for s in enrolled_subjects):
            raise PermissionError("Student is not enrolled in the requested subject.")

        # Effective window for attendance & calendar: from joining_date till today (narrowed by filters)
        effective_start = max(joining_date_str, start_date) if start_date else joining_date_str
        effective_end = min(today_str, end_date) if end_date else today_str

        # Relevant classes & subjects based on optional filters
        active_class_ids = [class_id] if class_id is not None else enrolled_class_ids
        if subject_id is not None:
            target_subjects = [s for s in enrolled_subjects if s["id"] == subject_id]
            active_class_ids = [target_subjects[0]["class_id"]] if target_subjects else []
        elif class_id is not None:
            target_subjects = [s for s in enrolled_subjects if s["class_id"] == class_id]
        else:
            target_subjects = enrolled_subjects

        # Fetch holidays and events within [effective_start, effective_end]
        events_by_date: dict[str, list[dict]] = {}
        holiday_dates_by_class: dict[Optional[int], set[str]] = {}
        events_list: list[dict] = []

        if effective_start <= effective_end:
            if active_class_ids:
                cls_placeholders = ",".join("?" * len(active_class_ids))
                cur.execute(
                    f"""
                    SELECT ce.id, ce.event_date, ce.title, ce.event_type, ce.class_id, c.class_name, ce.description
                    FROM calendar_events ce
                    LEFT JOIN classes c ON c.id = ce.class_id
                    WHERE ce.event_date >= ? AND ce.event_date <= ?
                      AND (ce.class_id IS NULL OR ce.class_id IN ({cls_placeholders}))
                    ORDER BY ce.event_date ASC, ce.id ASC
                    """,
                    [effective_start, effective_end, *active_class_ids],
                )
            else:
                cur.execute(
                    """
                    SELECT ce.id, ce.event_date, ce.title, ce.event_type, ce.class_id, c.class_name, ce.description
                    FROM calendar_events ce
                    LEFT JOIN classes c ON c.id = ce.class_id
                    WHERE ce.event_date >= ? AND ce.event_date <= ?
                      AND ce.class_id IS NULL
                    ORDER BY ce.event_date ASC, ce.id ASC
                    """,
                    [effective_start, effective_end],
                )

            for r in cur.fetchall():
                ev = {
                    "id": int(r[0]),
                    "event_date": r[1],
                    "title": r[2],
                    "event_type": r[3],
                    "class_id": int(r[4]) if r[4] is not None else None,
                    "class_name": r[5] if r[4] is not None else "All Classes",
                    "description": r[6],
                }
                events_list.append(ev)
                events_by_date.setdefault(ev["event_date"], []).append(ev)
                if ev["event_type"] == "HOLIDAY":
                    holiday_dates_by_class.setdefault(ev["class_id"], set()).add(ev["event_date"])

        def _is_holiday_for_class(d_str: str, cid: int) -> bool:
            return d_str in holiday_dates_by_class.get(None, set()) or d_str in holiday_dates_by_class.get(cid, set())

        # Fetch APPROVED leaves for this student (auto-excused on calendar & subject stats)
        cur.execute(
            """
            SELECT id, class_id, subject_id, leave_type, title, start_date, end_date
            FROM leave_applications
            WHERE student_id = ? AND status = 'APPROVED'
            ORDER BY start_date ASC
            """,
            (sid,),
        )
        approved_leaves = [
            {
                "id": int(r[0]),
                "class_id": int(r[1]) if r[1] is not None else None,
                "subject_id": int(r[2]) if r[2] is not None else None,
                "leave_type": r[3],
                "title": r[4],
                "start_date": r[5],
                "end_date": r[6],
            }
            for r in cur.fetchall()
        ]

        def _matching_approved_leave(d_str: str, cid: Optional[int] = None, sub_id: Optional[int] = None):
            for lv in approved_leaves:
                if not (lv["start_date"] <= d_str <= lv["end_date"]):
                    continue
                if lv["subject_id"] is not None and sub_id is not None and lv["subject_id"] != sub_id:
                    continue
                if lv["class_id"] is not None and cid is not None and lv["class_id"] != cid:
                    continue
                return lv
            return None

        # Fetch upcoming holidays & events (>= today) for student planning
        if enrolled_class_ids:
            cls_ph = ",".join("?" * len(enrolled_class_ids))
            cur.execute(
                f"""
                SELECT ce.id, ce.event_date, ce.title, ce.event_type, ce.class_id, c.class_name, ce.description
                FROM calendar_events ce
                LEFT JOIN classes c ON c.id = ce.class_id
                WHERE ce.event_date >= ?
                  AND (ce.class_id IS NULL OR ce.class_id IN ({cls_ph}))
                ORDER BY ce.event_date ASC, ce.id ASC
                LIMIT 20
                """,
                [today_str, *enrolled_class_ids],
            )
        else:
            cur.execute(
                """
                SELECT ce.id, ce.event_date, ce.title, ce.event_type, ce.class_id, c.class_name, ce.description
                FROM calendar_events ce
                LEFT JOIN classes c ON c.id = ce.class_id
                WHERE ce.event_date >= ? AND ce.class_id IS NULL
                ORDER BY ce.event_date ASC, ce.id ASC
                LIMIT 20
                """,
                [today_str],
            )
        upcoming_events = [
            {
                "id": int(r[0]),
                "event_date": r[1],
                "title": r[2],
                "event_type": r[3],
                "class_id": int(r[4]) if r[4] is not None else None,
                "class_name": r[5] if r[4] is not None else "All Classes",
                "description": r[6],
            }
            for r in cur.fetchall()
        ]

        subject_summaries = []
        records = []
        calendar_entries_by_date: dict[str, list[dict]] = {}

        if effective_start <= effective_end:
            for sub in target_subjects:
                sub_id = sub["id"]
                cid = sub["class_id"]

                # All dates where this teacher-defined subject held a session
                cur.execute(
                    """
                    SELECT session_date AS d FROM attendance_sessions
                    WHERE class_id = ? AND subject_id = ? AND session_date >= ? AND session_date <= ?
                    UNION
                    SELECT date AS d FROM attendance
                    WHERE class_id = ? AND subject_id = ? AND date >= ? AND date <= ?
                    ORDER BY d DESC
                    """,
                    (cid, sub_id, effective_start, effective_end, cid, sub_id, effective_start, effective_end),
                )
                held_dates = [r[0] for r in cur.fetchall() if r[0]]

                # Fetch ONLY this student's attendance rows for this subject
                if db_key_clean:
                    cur.execute(
                        """
                        SELECT date, timestamp, confidence, status
                        FROM attendance
                        WHERE class_id = ? AND subject_id = ?
                          AND (student_id = ? OR student_db_key = ?)
                          AND date >= ? AND date <= ?
                        """,
                        (cid, sub_id, sid, db_key_clean, effective_start, effective_end),
                    )
                else:
                    cur.execute(
                        """
                        SELECT date, timestamp, confidence, status
                        FROM attendance
                        WHERE class_id = ? AND subject_id = ?
                          AND student_id = ?
                          AND date >= ? AND date <= ?
                        """,
                        (cid, sub_id, sid, effective_start, effective_end),
                    )

                att_by_date: dict[str, dict] = {}
                for r in cur.fetchall():
                    att_by_date[r[0]] = {
                        "check_in_time": r[1],
                        "confidence": float(r[2]) if r[2] is not None else None,
                        "status": (r[3] or "PRESENT").upper(),
                    }

                present_count = 0
                late_count = 0
                absent_count = 0
                on_leave_count = 0
                counted_sessions = 0

                for d_str in held_dates:
                    match = att_by_date.get(d_str)
                    if match:
                        st = match["status"]
                        counted_sessions += 1
                        if st == "LATE":
                            late_count += 1
                        elif st == "ABSENT":
                            absent_count += 1
                        else:
                            present_count += 1
                        rec = {
                            "date": d_str,
                            "class_id": cid,
                            "class_name": sub["class_name"],
                            "subject_id": sub_id,
                            "subject_name": sub["subject_name"],
                            "subject_code": sub["subject_code"],
                            "status": st,
                            "check_in_time": match["check_in_time"],
                            "confidence": match["confidence"],
                        }
                        records.append(rec)
                        calendar_entries_by_date.setdefault(d_str, []).append(rec)
                    elif _is_holiday_for_class(d_str, cid):
                        continue
                    else:
                        leave_match = _matching_approved_leave(d_str, cid=cid, sub_id=sub_id)
                        if leave_match:
                            on_leave_count += 1
                            rec = {
                                "date": d_str,
                                "class_id": cid,
                                "class_name": sub["class_name"],
                                "subject_id": sub_id,
                                "subject_name": sub["subject_name"],
                                "subject_code": sub["subject_code"],
                                "status": "ON_LEAVE",
                                "check_in_time": None,
                                "confidence": None,
                            }
                            records.append(rec)
                            calendar_entries_by_date.setdefault(d_str, []).append(rec)
                        else:
                            counted_sessions += 1
                            absent_count += 1
                            rec = {
                                "date": d_str,
                                "class_id": cid,
                                "class_name": sub["class_name"],
                                "subject_id": sub_id,
                                "subject_name": sub["subject_name"],
                                "subject_code": sub["subject_code"],
                                "status": "ABSENT",
                                "check_in_time": None,
                                "confidence": None,
                            }
                            records.append(rec)
                            calendar_entries_by_date.setdefault(d_str, []).append(rec)

                attended = present_count + late_count
                pct = round((attended / counted_sessions) * 100, 1) if counted_sessions > 0 else 0.0
                # Recovery / safe skip calculation for 75% target:
                # Need (attended + k) / (counted_sessions + k) >= 0.75 => k >= 3*counted_sessions - 4*attended
                needed_for_75 = max(0, 3 * counted_sessions - 4 * attended)
                # Can miss m consecutive sessions: attended / (counted_sessions + m) >= 0.75 => m <= (4*attended)//3 - counted_sessions
                safe_skips = max(0, (4 * attended) // 3 - counted_sessions) if counted_sessions > 0 else 0
                subject_summaries.append({
                    "subject_id": sub_id,
                    "subject_name": sub["subject_name"],
                    "subject_code": sub["subject_code"],
                    "teacher_name": sub["teacher_name"],
                    "class_id": cid,
                    "class_name": sub["class_name"],
                    "total_sessions": counted_sessions,
                    "present": present_count,
                    "late": late_count,
                    "absent": absent_count,
                    "on_leave": on_leave_count,
                    "attended": attended,
                    "percentage": pct,
                    "needed_for_75": needed_for_75,
                    "safe_skips": safe_skips,
                })

            # Include historical untagged attendance rows (subject_id IS NULL) on calendar & records if no specific subject filter is active
            if subject_id is None and active_class_ids:
                cls_placeholders = ",".join("?" * len(active_class_ids))
                if db_key_clean:
                    cur.execute(
                        f"""
                        SELECT a.date, a.class_id, c.class_name, a.timestamp, a.confidence, a.status
                        FROM attendance a
                        JOIN classes c ON c.id = a.class_id
                        WHERE a.subject_id IS NULL
                          AND a.class_id IN ({cls_placeholders})
                          AND (a.student_id = ? OR a.student_db_key = ?)
                          AND a.date >= ? AND a.date <= ?
                        """,
                        [*active_class_ids, sid, db_key_clean, effective_start, effective_end],
                    )
                else:
                    cur.execute(
                        f"""
                        SELECT a.date, a.class_id, c.class_name, a.timestamp, a.confidence, a.status
                        FROM attendance a
                        JOIN classes c ON c.id = a.class_id
                        WHERE a.subject_id IS NULL
                          AND a.class_id IN ({cls_placeholders})
                          AND a.student_id = ?
                          AND a.date >= ? AND a.date <= ?
                        """,
                        [*active_class_ids, sid, effective_start, effective_end],
                    )
                for r in cur.fetchall():
                    rec = {
                        "date": r[0],
                        "class_id": int(r[1]),
                        "class_name": r[2],
                        "subject_id": None,
                        "subject_name": f"{r[2]} (General Session)",
                        "subject_code": None,
                        "status": (r[5] or "PRESENT").upper(),
                        "check_in_time": r[3],
                        "confidence": float(r[4]) if r[4] is not None else None,
                    }
                    records.append(rec)
                    calendar_entries_by_date.setdefault(r[0], []).append(rec)

        records.sort(key=lambda r: (r["date"], r["subject_name"]), reverse=True)

        # Build continuous calendar array from effective_start till effective_end
        calendar_days = []
        day_counts = {
            "total_days": 0,
            "present_days": 0,
            "late_days": 0,
            "partial_days": 0,
            "absent_days": 0,
            "on_leave_days": 0,
            "holiday_days": 0,
            "event_days": 0,
            "weekend_days": 0,
            "no_session_days": 0,
        }

        if effective_start <= effective_end:
            cursor_date = date.fromisoformat(effective_start)
            end_dt = date.fromisoformat(effective_end)
            while cursor_date <= end_dt:
                d_str = cursor_date.isoformat()
                day_events = events_by_date.get(d_str, [])
                day_entries = calendar_entries_by_date.get(d_str, [])
                has_holiday = any(e["event_type"] == "HOLIDAY" for e in day_events)
                has_event = any(e["event_type"] == "EVENT" for e in day_events)
                day_leave = _matching_approved_leave(
                    d_str, cid=class_id, sub_id=subject_id
                )

                statuses = {e["status"] for e in day_entries}
                if day_entries:
                    attended_any = bool(statuses & {"PRESENT", "LATE"})
                    missed_any = "ABSENT" in statuses
                    on_leave_any = "ON_LEAVE" in statuses
                    if attended_any and missed_any:
                        day_status = "PARTIAL"
                        day_counts["partial_days"] += 1
                    elif "LATE" in statuses and not missed_any:
                        day_status = "LATE"
                        day_counts["late_days"] += 1
                    elif attended_any:
                        day_status = "PRESENT"
                        day_counts["present_days"] += 1
                    elif on_leave_any:
                        day_status = "ON_LEAVE"
                        day_counts["on_leave_days"] += 1
                    elif has_holiday:
                        day_status = "HOLIDAY"
                        day_counts["holiday_days"] += 1
                    else:
                        day_status = "ABSENT"
                        day_counts["absent_days"] += 1
                elif day_leave:
                    day_status = "ON_LEAVE"
                    day_counts["on_leave_days"] += 1
                elif has_holiday:
                    day_status = "HOLIDAY"
                    day_counts["holiday_days"] += 1
                elif has_event:
                    day_status = "EVENT"
                    day_counts["event_days"] += 1
                elif cursor_date.weekday() == 6:
                    day_status = "WEEKEND"
                    day_counts["weekend_days"] += 1
                else:
                    day_status = "NO_SESSION"
                    day_counts["no_session_days"] += 1

                day_counts["total_days"] += 1
                calendar_days.append({
                    "date": d_str,
                    "weekday": cursor_date.weekday(),
                    "day_status": day_status,
                    "events": day_events,
                    "entries": day_entries,
                })
                cursor_date += timedelta(days=1)

        total_all = sum(s["total_sessions"] for s in subject_summaries)
        present_all = sum(s["present"] for s in subject_summaries)
        late_all = sum(s["late"] for s in subject_summaries)
        absent_all = sum(s["absent"] for s in subject_summaries)
        attended_all = present_all + late_all
        overall_pct = round((attended_all / total_all) * 100, 1) if total_all > 0 else 0.0
        threshold = get_policy_int("attendance_threshold_pct", 75)

        # Student personal weekly timetable across enrolled classes
        tt_rows = []
        if enrolled_class_ids:
            cph = ",".join("?" * len(enrolled_class_ids))
            for r in cur.execute(
                f"""
                SELECT ts.id, ts.class_id, c.class_name, ts.subject_id, sub.subject_name, sub.subject_code,
                       u.username, ts.day_of_week, ts.start_time, ts.end_time, ts.room
                FROM timetable_slots ts
                JOIN classes c ON c.id = ts.class_id
                JOIN subjects sub ON sub.id = ts.subject_id
                LEFT JOIN users u ON u.id = ts.teacher_user_id
                WHERE ts.class_id IN ({cph})
                ORDER BY ts.day_of_week ASC, ts.start_time ASC
                """,
                enrolled_class_ids,
            ).fetchall():
                tt_rows.append({
                    "id": int(r[0]),
                    "class_id": int(r[1]),
                    "class_name": r[2],
                    "subject_id": int(r[3]),
                    "subject_name": r[4],
                    "subject_code": r[5],
                    "teacher_username": r[6],
                    "day_of_week": int(r[7]),
                    "start_time": r[8],
                    "end_time": r[9],
                    "room": r[10],
                })

        return {
            "student": {
                "id": int(sid),
                "mssv": mssv,
                "full_name": full_name,
                "joining_date": joining_date_str,
                "face_enrolled": db_key_clean is not None,
            },
            "today": today_str,
            "threshold_pct": threshold,
            "enrolled_classes": enrolled_classes,
            "enrolled_subjects": enrolled_subjects,
            "timetable": tt_rows,
            "filters": {
                "class_id": class_id,
                "subject_id": subject_id,
                "start_date": start_date,
                "end_date": end_date,
                "effective_start": effective_start,
                "effective_end": effective_end,
            },
            "overall": {
                "total_sessions": total_all,
                "present": present_all,
                "late": late_all,
                "absent": absent_all,
                "attended": attended_all,
                "percentage": overall_pct,
            },
            "subjects": subject_summaries,
            "records": records,
            "calendar": {
                "start_date": effective_start,
                "end_date": effective_end,
                "summary": day_counts,
                "days": calendar_days,
                "events": events_list,
                "upcoming_events": upcoming_events,
            },
        }
    finally:
        conn.close()
