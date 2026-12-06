"""Admin-only user/role management and institution-wide overview services."""

from datetime import datetime
from typing import Optional

from app.auth import ROLE_ADMIN, ROLE_HOD, ROLE_TEACHER, hash_password
from app.database import get_connection, write_audit_log
from services.report_service import get_class_cumulative_report
from services.scope_service import get_policy_int


def list_users(role_filter: Optional[str] = None, search: Optional[str] = None) -> list[dict]:
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        if role_filter and role_filter.strip().lower() in {"admin", "hod", "teacher", "student", "viewer"}:
            clauses.append("LOWER(u.role) = LOWER(?)")
            params.append(role_filter.strip())
        if search and search.strip():
            term = f"%{search.strip()}%"
            clauses.append("(u.username LIKE ? OR COALESCE(s.full_name, '') LIKE ? OR COALESCE(s.mssv, '') LIKE ?)")
            params.extend([term, term, term])

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"""
            SELECT u.id, u.username, u.role, u.is_active, u.created_at, u.student_id, s.mssv, s.full_name
            FROM users u
            LEFT JOIN students s ON u.student_id = s.id
            {where_sql}
            ORDER BY CASE u.role WHEN 'admin' THEN 0 WHEN 'hod' THEN 1 WHEN 'teacher' THEN 2 ELSE 3 END, u.username ASC
            """,
            params,
        ).fetchall()
        out = []
        for r in rows:
            uid = int(r[0])
            depts = conn.execute(
                """
                SELECT d.id, d.code, d.name
                FROM user_departments ud
                JOIN departments d ON d.id = ud.department_id
                WHERE ud.user_id = ?
                ORDER BY ud.is_primary DESC, d.name ASC
                """,
                (uid,),
            ).fetchall()
            out.append({
                "id": uid,
                "username": r[1],
                "role": r[2],
                "is_active": int(r[3]) == 1,
                "created_at": r[4],
                "student_id": int(r[5]) if r[5] is not None else None,
                "mssv": r[6],
                "full_name": r[7],
                "department_ids": [int(d[0]) for d in depts],
                "departments": [{"id": int(d[0]), "code": d[1], "name": d[2]} for d in depts],
            })
        return out
    finally:
        conn.close()


def create_staff_user(
    username: str,
    password: str,
    role: str,
    acting_username: str,
    department_ids: Optional[list[int]] = None,
) -> dict:
    clean_user = (username or "").strip()
    clean_role = (role or ROLE_TEACHER).strip().lower()
    if not clean_user or len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters long.")
    if not password or len(password) < 4:
        raise ValueError("Password must be at least 4 characters long.")
    if clean_role not in {ROLE_ADMIN, ROLE_HOD, ROLE_TEACHER}:
        raise ValueError("Staff accounts must have role 'admin', 'hod', or 'teacher'.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        dup = conn.execute(
            "SELECT id FROM users WHERE LOWER(username) = LOWER(?)",
            (clean_user,),
        ).fetchone()
        if dup:
            raise FileExistsError("An account with this username already exists.")

        clean_depts = sorted({int(d) for d in (department_ids or [])})
        if clean_depts:
            ph = ",".join("?" * len(clean_depts))
            found = conn.execute(f"SELECT id FROM departments WHERE id IN ({ph})", clean_depts).fetchall()
            if len(found) != len(clean_depts):
                raise LookupError("One or more specified departments do not exist.")

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO users (username, password_hash, role, created_at, is_active)
            VALUES (?, ?, ?, ?, 1)
            """,
            (clean_user, hash_password(password), clean_role, now),
        )
        user_id = int(cur.lastrowid)
        for idx, did in enumerate(clean_depts):
            cur.execute(
                "INSERT INTO user_departments (user_id, department_id, is_primary, assigned_at) VALUES (?, ?, ?, ?)",
                (user_id, did, 1 if idx == 0 else 0, now),
            )
        conn.commit()
        write_audit_log(
            "admin.user_created",
            entity_type="user",
            entity_id=str(user_id),
            details=f"username={clean_user};role={clean_role};depts={clean_depts};by={acting_username}",
        )
        return {
            "id": user_id,
            "username": clean_user,
            "role": clean_role,
            "is_active": True,
            "created_at": now,
            "student_id": None,
            "mssv": None,
            "full_name": None,
            "department_ids": clean_depts,
        }
    finally:
        conn.close()


def set_user_active_status(
    user_id: int,
    is_active: bool,
    acting_user_id: int,
    acting_username: str,
) -> dict:
    if int(user_id) == int(acting_user_id) and not is_active:
        raise ValueError("You cannot deactivate your own active admin account.")

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            raise LookupError("User account not found.")

        conn.execute(
            "UPDATE users SET is_active = ? WHERE id = ?",
            (1 if is_active else 0, user_id),
        )
        conn.commit()
        write_audit_log(
            "admin.user_status_changed",
            entity_type="user",
            entity_id=str(user_id),
            details=f"username={row[1]};is_active={is_active};by={acting_username}",
        )
        return {
            "id": int(row[0]),
            "username": row[1],
            "role": row[2],
            "is_active": bool(is_active),
        }
    finally:
        conn.close()


def reset_user_password(user_id: int, new_password: str, acting_username: str) -> dict:
    if not new_password or len(new_password) < 4:
        raise ValueError("New password must be at least 4 characters long.")

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            raise LookupError("User account not found.")

        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        conn.commit()
        write_audit_log(
            "admin.password_reset",
            entity_type="user",
            entity_id=str(user_id),
            details=f"username={row[1]};by={acting_username}",
        )
        return {"ok": True, "id": int(row[0]), "username": row[1]}
    finally:
        conn.close()


def get_institution_overview() -> dict:
    conn = get_connection()
    try:
        cur = conn.cursor()
        classes = cur.execute(
            "SELECT id, class_name FROM classes ORDER BY class_name ASC"
        ).fetchall()

        total_students = int(cur.execute("SELECT COUNT(*) FROM students").fetchone()[0])
        enrolled_faces = int(
            cur.execute(
                "SELECT COUNT(*) FROM students WHERE db_key IS NOT NULL AND TRIM(db_key) != ''"
            ).fetchone()[0]
        )
        teacher_count = int(
            cur.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'teacher' AND is_active = 1"
            ).fetchone()[0]
        )
        hod_count = int(
            cur.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'hod' AND is_active = 1"
            ).fetchone()[0]
        )
        dept_count = int(cur.execute("SELECT COUNT(*) FROM departments").fetchone()[0])
        prog_count = int(cur.execute("SELECT COUNT(*) FROM programs").fetchone()[0])
        subject_count = int(cur.execute("SELECT COUNT(*) FROM subjects").fetchone()[0])
        pending_leaves = int(
            cur.execute("SELECT COUNT(*) FROM leave_applications WHERE status = 'PENDING'").fetchone()[0]
        )
        pending_corrections = int(
            cur.execute("SELECT COUNT(*) FROM attendance_corrections WHERE status = 'PENDING'").fetchone()[0]
        )
        threshold = get_policy_int("attendance_threshold_pct", 75)

        class_summaries = []
        defaulters = []

        for cid, cname in classes:
            roster_cnt = int(
                cur.execute(
                    "SELECT COUNT(*) FROM class_students WHERE class_id = ?",
                    (cid,),
                ).fetchone()[0]
            )
            face_cnt = int(
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM students s
                    JOIN class_students cs ON cs.student_id = s.id
                    WHERE cs.class_id = ? AND s.db_key IS NOT NULL AND TRIM(s.db_key) != ''
                    """,
                    (cid,),
                ).fetchone()[0]
            )
            sub_cnt = int(
                cur.execute("SELECT COUNT(*) FROM subjects WHERE class_id = ?", (cid,)).fetchone()[0]
            )
            class_summaries.append({
                "class_id": int(cid),
                "class_name": cname,
                "students": roster_cnt,
                "enrolled_faces": face_cnt,
                "subjects": sub_cnt,
            })

            report = get_class_cumulative_report(int(cid))
            for row in report["rows"]:
                if row["total_sessions"] > 0 and row["is_defaulter"]:
                    defaulters.append({
                        "class_id": int(cid),
                        "class_name": cname,
                        "mssv": row["mssv"],
                        "full_name": row["full_name"],
                        "total_sessions": row["total_sessions"],
                        "attended": row["attended"],
                        "percentage": row["percentage"],
                    })

        defaulters.sort(key=lambda d: (d["percentage"], d["class_name"], d["full_name"]))
        face_pct = round((enrolled_faces / total_students) * 100, 1) if total_students > 0 else 0.0

        return {
            "threshold_pct": threshold,
            "totals": {
                "departments": dept_count,
                "programs": prog_count,
                "hods": hod_count,
                "classes": len(classes),
                "students": total_students,
                "enrolled_faces": enrolled_faces,
                "face_coverage_pct": face_pct,
                "teachers": teacher_count,
                "subjects": subject_count,
                "pending_leaves": pending_leaves,
                "pending_corrections": pending_corrections,
                "defaulters_count": len(defaulters),
            },
            "classes": class_summaries,
            "defaulters": defaulters[:50],
        }
    finally:
        conn.close()
