"""Institutional hierarchy services: departments, programs, HOD appointments, assignments, HOD dashboard & notices."""

from datetime import datetime
from typing import Optional

from app.auth import ROLE_ADMIN, ROLE_HOD, ROLE_TEACHER, hash_password
from app.database import get_connection, write_audit_log
from services.report_service import get_class_cumulative_report
from services.scope_service import (
    create_notification,
    get_policy_bool,
    get_policy_int,
    get_user_scope,
)


# -----------------------------------------------------------------------------
# Departments & Programs (Super Admin creates, HOD reads own scope)
# -----------------------------------------------------------------------------
def list_departments(user: dict) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        cur = conn.cursor()
        if scope["all_access"]:
            rows = cur.execute(
                "SELECT id, code, name, description, created_at FROM departments ORDER BY name ASC"
            ).fetchall()
        else:
            dids = scope["department_ids"]
            if not dids:
                return []
            ph = ",".join("?" * len(dids))
            rows = cur.execute(
                f"SELECT id, code, name, description, created_at FROM departments WHERE id IN ({ph}) ORDER BY name ASC",
                dids,
            ).fetchall()

        results = []
        for did, code, name, desc, created_at in rows:
            cls_cnt = int(cur.execute("SELECT COUNT(*) FROM classes WHERE department_id = ?", (did,)).fetchone()[0])
            prog_cnt = int(cur.execute("SELECT COUNT(*) FROM programs WHERE department_id = ?", (did,)).fetchone()[0])
            hod_rows = cur.execute(
                """
                SELECT u.id, u.username
                FROM user_departments ud
                JOIN users u ON u.id = ud.user_id
                WHERE ud.department_id = ? AND u.role = 'hod' AND u.is_active = 1
                """,
                (did,),
            ).fetchall()
            results.append({
                "id": int(did),
                "code": code,
                "name": name,
                "description": desc,
                "created_at": created_at,
                "class_count": cls_cnt,
                "program_count": prog_cnt,
                "classes_count": cls_cnt,
                "programs_count": prog_cnt,
                "hod_usernames": [h[1] for h in hod_rows],
                "hods": [{"id": int(h[0]), "username": h[1]} for h in hod_rows],
            })
        return results
    finally:
        conn.close()


def create_department(code: str, name: str, description: Optional[str], acting_username: str) -> dict:
    clean_code = (code or "").strip().upper()
    clean_name = (name or "").strip()
    if not clean_code or not clean_name:
        raise ValueError("Department code and name are required.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        cur = conn.cursor()
        dup = cur.execute(
            "SELECT id FROM departments WHERE UPPER(code) = ? OR LOWER(name) = LOWER(?)",
            (clean_code, clean_name),
        ).fetchone()
        if dup:
            raise FileExistsError("A department with this code or name already exists.")

        cur.execute(
            "INSERT INTO departments (code, name, description, created_at) VALUES (?, ?, ?, ?)",
            (clean_code, clean_name, (description or "").strip() or None, now),
        )
        conn.commit()
        did = int(cur.lastrowid)
        write_audit_log(
            "department.created",
            entity_type="department",
            entity_id=str(did),
            details=f"code={clean_code};name={clean_name};by={acting_username}",
        )
        return {
            "id": did,
            "code": clean_code,
            "name": clean_name,
            "description": (description or "").strip() or None,
            "created_at": now,
            "classes_count": 0,
            "programs_count": 0,
            "hods": [],
        }
    finally:
        conn.close()


def delete_department(department_id: int, acting_username: str) -> bool:
    conn = get_connection()
    try:
        cur = conn.cursor()
        row = cur.execute("SELECT id, code FROM departments WHERE id = ?", (department_id,)).fetchone()
        if not row:
            return False
        cur.execute("UPDATE classes SET department_id = NULL WHERE department_id = ?", (department_id,))
        cur.execute("DELETE FROM departments WHERE id = ?", (department_id,))
        conn.commit()
        write_audit_log(
            "department.deleted",
            entity_type="department",
            entity_id=str(department_id),
            details=f"code={row[1]};by={acting_username}",
        )
        return True
    finally:
        conn.close()


def list_programs(user: dict, department_id: Optional[int] = None) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        if not scope["all_access"]:
            dids = scope["department_ids"]
            if not dids:
                return []
            ph = ",".join("?" * len(dids))
            clauses.append(f"p.department_id IN ({ph})")
            params.extend(dids)
        if department_id is not None:
            clauses.append("p.department_id = ?")
            params.append(department_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"""
            SELECT p.id, p.department_id, d.name, d.code, p.code, p.name, p.duration_years, p.created_at
            FROM programs p
            JOIN departments d ON d.id = p.department_id
            {where_sql}
            ORDER BY d.name ASC, p.name ASC
            """,
            params,
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "department_id": int(r[1]),
                "department_name": r[2],
                "department_code": r[3],
                "code": r[4],
                "name": r[5],
                "duration_years": int(r[6] or 4),
                "created_at": r[7],
            }
            for r in rows
        ]
    finally:
        conn.close()


def create_program(
    department_id: int,
    code: str,
    name: str,
    duration_years: int = 4,
    acting_username: str = "admin",
) -> dict:
    clean_code = (code or "").strip().upper()
    clean_name = (name or "").strip()
    if not clean_code or not clean_name:
        raise ValueError("Program code and name are required.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        dept = conn.execute("SELECT id, name, code FROM departments WHERE id = ?", (department_id,)).fetchone()
        if not dept:
            raise LookupError("Department not found.")
        dup = conn.execute(
            "SELECT id FROM programs WHERE department_id = ? AND UPPER(code) = ?",
            (department_id, clean_code),
        ).fetchone()
        if dup:
            raise FileExistsError("Program already exists in this department.")
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO programs (department_id, code, name, duration_years, created_at) VALUES (?, ?, ?, ?, ?)",
            (department_id, clean_code, clean_name, int(duration_years or 4), now),
        )
        conn.commit()
        pid = int(cur.lastrowid)
        write_audit_log(
            "program.created",
            entity_type="program",
            entity_id=str(pid),
            details=f"department_id={department_id};code={clean_code};by={acting_username}",
        )
        return {
            "id": pid,
            "department_id": int(department_id),
            "department_name": dept[1],
            "department_code": dept[2],
            "code": clean_code,
            "name": clean_name,
            "duration_years": int(duration_years or 4),
            "created_at": now,
        }
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# User Department Appointments & HOD Teacher Provisioning
# -----------------------------------------------------------------------------
def assign_user_departments(
    user_id: int,
    department_ids: list[int],
    acting_username: str = "admin",
) -> dict:
    clean_ids = sorted({int(d) for d in (department_ids or [])})
    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        u = conn.execute("SELECT id, username, role FROM users WHERE id = ?", (user_id,)).fetchone()
        if not u:
            raise LookupError("User account not found.")

        if clean_ids:
            ph = ",".join("?" * len(clean_ids))
            found = conn.execute(f"SELECT id FROM departments WHERE id IN ({ph})", clean_ids).fetchall()
            if len(found) != len(clean_ids):
                raise LookupError("One or more specified departments do not exist.")

        cur = conn.cursor()
        cur.execute("DELETE FROM user_departments WHERE user_id = ?", (user_id,))
        for idx, did in enumerate(clean_ids):
            cur.execute(
                "INSERT INTO user_departments (user_id, department_id, is_primary, assigned_at) VALUES (?, ?, ?, ?)",
                (user_id, did, 1 if idx == 0 else 0, now),
            )
        conn.commit()
        write_audit_log(
            "user.departments_assigned",
            entity_type="user",
            entity_id=str(user_id),
            details=f"username={u[1]};departments={clean_ids};by={acting_username}",
        )
        return {"user_id": int(user_id), "username": u[1], "department_ids": clean_ids}
    finally:
        conn.close()


def create_hod_teacher_account(
    username: str,
    password: str,
    department_id: int,
    acting_user: dict,
) -> dict:
    scope = get_user_scope(acting_user)
    if acting_user.get("role") == ROLE_HOD:
        if not get_policy_bool("allow_hod_create_teacher", True):
            raise PermissionError("Institutional policy disables teacher account creation by HOD.")
        if int(department_id) not in scope["department_ids"]:
            raise PermissionError("You can only create teachers inside your assigned department.")

    clean_user = (username or "").strip()
    if len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if len(password or "") < 4:
        raise ValueError("Password must be at least 4 characters.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        if conn.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (clean_user,)).fetchone():
            raise FileExistsError("Username already exists.")
        if not conn.execute("SELECT id FROM departments WHERE id = ?", (department_id,)).fetchone():
            raise LookupError("Department not found.")

        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (username, password_hash, role, created_at, is_active) VALUES (?, ?, ?, ?, 1)",
            (clean_user, hash_password(password), ROLE_TEACHER, now),
        )
        uid = int(cur.lastrowid)
        cur.execute(
            "INSERT INTO user_departments (user_id, department_id, is_primary, assigned_at) VALUES (?, ?, 1, ?)",
            (uid, int(department_id), now),
        )
        conn.commit()
        write_audit_log(
            "teacher.created",
            entity_type="user",
            entity_id=str(uid),
            details=f"username={clean_user};department_id={department_id};by={acting_user.get('username')}",
        )
        return {"id": uid, "username": clean_user, "role": ROLE_TEACHER, "department_ids": [int(department_id)], "is_active": True}
    finally:
        conn.close()


def list_teachers_in_scope(user: dict) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT u.id, u.username, u.is_active, u.created_at
            FROM users u
            WHERE u.role = 'teacher'
            ORDER BY u.username ASC
            """
        ).fetchall()
        out = []
        for uid, uname, is_act, created in rows:
            depts = conn.execute(
                """
                SELECT d.id, d.code, d.name
                FROM user_departments ud
                JOIN departments d ON d.id = ud.department_id
                WHERE ud.user_id = ?
                """,
                (uid,),
            ).fetchall()
            dept_ids = [int(d[0]) for d in depts]
            if not scope["all_access"]:
                # HOD sees teachers in their department (or assigned to classes in their dept)
                assigned_in_dept = False
                if scope["class_ids"]:
                    ph = ",".join("?" * len(scope["class_ids"]))
                    assigned_in_dept = (
                        conn.execute(
                            f"SELECT 1 FROM faculty_assignments WHERE teacher_user_id = ? AND class_id IN ({ph}) LIMIT 1",
                            [uid, *scope["class_ids"]],
                        ).fetchone()
                        is not None
                    )
                if not (set(dept_ids) & set(scope["department_ids"])) and not assigned_in_dept:
                    continue
            out.append({
                "id": int(uid),
                "username": uname,
                "role": "teacher",
                "is_active": int(is_act) == 1,
                "created_at": created,
                "department_ids": dept_ids,
                "department_names": [d[1] or d[2] for d in depts],
                "departments": [{"id": int(d[0]), "code": d[1], "name": d[2]} for d in depts],
            })
        return out
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# Class Lifecycle with Department/Program Hierarchy & Faculty Assignments
# -----------------------------------------------------------------------------
def create_hierarchical_class(
    class_name: str,
    department_id: Optional[int],
    program_id: Optional[int],
    academic_year: Optional[str],
    semester: Optional[int],
    section: Optional[str],
    acting_user: dict,
) -> dict:
    clean_name = (class_name or "").strip()
    if not clean_name:
        raise ValueError("Class name cannot be empty.")

    scope = get_user_scope(acting_user)
    if acting_user.get("role") == ROLE_HOD:
        if not get_policy_bool("allow_hod_create_class", True):
            raise PermissionError("Institutional policy disables class creation by HOD.")
        if department_id is None:
            if len(scope["department_ids"]) == 1:
                department_id = scope["department_ids"][0]
            else:
                raise PermissionError("HOD must specify a department they head.")
        if int(department_id) not in scope["department_ids"]:
            raise PermissionError("HOD can only create classes inside their own department.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        dup = conn.execute(
            "SELECT id FROM classes WHERE LOWER(class_name) = LOWER(?)",
            (clean_name,),
        ).fetchone()
        if dup:
            raise FileExistsError("Class name already exists.")
        if department_id is not None and not conn.execute("SELECT id FROM departments WHERE id = ?", (department_id,)).fetchone():
            raise LookupError("Department not found.")

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO classes (class_name, department_id, program_id, academic_year, semester, section, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_name,
                department_id,
                program_id,
                (academic_year or "").strip() or None,
                int(semester) if semester is not None else None,
                (section or "").strip() or None,
                now,
            ),
        )
        conn.commit()
        cid = int(cur.lastrowid)
        write_audit_log(
            "class.created",
            entity_type="class",
            entity_id=str(cid),
            details=f"class_name={clean_name};department_id={department_id};by={acting_user.get('username')}",
        )
        return {
            "id": cid,
            "class_name": clean_name,
            "department_id": department_id,
            "program_id": program_id,
            "academic_year": academic_year,
            "semester": semester,
            "section": section,
            "created_at": now,
        }
    finally:
        conn.close()


def list_classes_for_user(user: dict) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT c.id, c.class_name, c.created_at, c.department_id, d.name, d.code,
                   c.program_id, p.name, c.academic_year, c.semester, c.section
            FROM classes c
            LEFT JOIN departments d ON d.id = c.department_id
            LEFT JOIN programs p ON p.id = c.program_id
            ORDER BY c.class_name ASC
            """
        ).fetchall()
        results = []
        for r in rows:
            cid = int(r[0])
            if not scope["all_access"]:
                if cid not in (scope["class_ids"] or []):
                    continue
            results.append({
                "id": cid,
                "class_name": r[1],
                "created_at": r[2],
                "department_id": int(r[3]) if r[3] is not None else None,
                "department_name": r[4],
                "department_code": r[5],
                "program_id": int(r[6]) if r[6] is not None else None,
                "program_name": r[7],
                "academic_year": r[8],
                "semester": int(r[9]) if r[9] is not None else None,
                "section": r[10],
            })
        return results
    finally:
        conn.close()


def list_faculty_assignments(
    user: dict,
    class_id: Optional[int] = None,
    teacher_user_id: Optional[int] = None,
) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        clauses = ["fa.is_active = 1"]
        params: list = []
        if not scope["all_access"]:
            if scope["role"] == ROLE_HOD:
                cids = scope["class_ids"] or []
                if not cids:
                    return []
                ph = ",".join("?" * len(cids))
                clauses.append(f"fa.class_id IN ({ph})")
                params.extend(cids)
            elif scope["role"] == ROLE_TEACHER:
                clauses.append("fa.teacher_user_id = ?")
                params.append(int(scope["user_id"]))
        if class_id is not None:
            clauses.append("fa.class_id = ?")
            params.append(int(class_id))
        if teacher_user_id is not None:
            clauses.append("fa.teacher_user_id = ?")
            params.append(int(teacher_user_id))

        where_sql = "WHERE " + " AND ".join(clauses)
        rows = conn.execute(
            f"""
            SELECT fa.id, fa.teacher_user_id, u.username,
                   fa.class_id, c.class_name,
                   fa.subject_id, sub.subject_name, sub.subject_code,
                   fa.department_id, d.name, fa.academic_year, fa.assigned_by, fa.created_at
            FROM faculty_assignments fa
            JOIN users u ON u.id = fa.teacher_user_id
            JOIN classes c ON c.id = fa.class_id
            JOIN subjects sub ON sub.id = fa.subject_id
            LEFT JOIN departments d ON d.id = COALESCE(fa.department_id, c.department_id)
            {where_sql}
            ORDER BY c.class_name ASC, sub.subject_name ASC
            """,
            params,
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "teacher_user_id": int(r[1]),
                "teacher_username": r[2],
                "class_id": int(r[3]),
                "class_name": r[4],
                "subject_id": int(r[5]),
                "subject_name": r[6],
                "subject_code": r[7],
                "department_id": int(r[8]) if r[8] is not None else None,
                "department_name": r[9],
                "academic_year": r[10],
                "assigned_by": r[11],
                "created_at": r[12],
            }
            for r in rows
        ]
    finally:
        conn.close()


def create_faculty_assignment(
    teacher_user_id: int,
    class_id: int,
    subject_id: int,
    academic_year: Optional[str],
    acting_user: dict,
) -> dict:
    scope = get_user_scope(acting_user)
    conn = get_connection()
    try:
        t_row = conn.execute(
            "SELECT id, username, role FROM users WHERE id = ? AND is_active = 1",
            (teacher_user_id,),
        ).fetchone()
        if not t_row or t_row[2] not in {ROLE_TEACHER, ROLE_HOD, ROLE_ADMIN}:
            raise LookupError("Active teacher user not found.")

        cls_row = conn.execute(
            "SELECT id, class_name, department_id FROM classes WHERE id = ?",
            (class_id,),
        ).fetchone()
        if not cls_row:
            raise LookupError("Class not found.")

        sub_row = conn.execute(
            "SELECT id, class_id, subject_name, department_id FROM subjects WHERE id = ?",
            (subject_id,),
        ).fetchone()
        if not sub_row or int(sub_row[1]) != int(class_id):
            raise LookupError("Subject does not belong to the selected class.")

        dept_id = cls_row[2] if cls_row[2] is not None else sub_row[3]
        if not scope["all_access"]:
            if int(class_id) not in (scope["class_ids"] or []):
                raise PermissionError("HOD can only assign faculty within their assigned department classes.")

        now = datetime.now().isoformat()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO faculty_assignments (
                teacher_user_id, class_id, subject_id, department_id, academic_year, is_active, assigned_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(teacher_user_id, class_id, subject_id) DO UPDATE SET
                is_active = 1,
                academic_year = excluded.academic_year,
                assigned_by = excluded.assigned_by
            """,
            (
                int(teacher_user_id),
                int(class_id),
                int(subject_id),
                dept_id,
                (academic_year or "").strip() or None,
                acting_user.get("username"),
                now,
            ),
        )
        cur.execute(
            "UPDATE subjects SET teacher_user_id = ?, teacher_name = COALESCE(teacher_name, ?) WHERE id = ?",
            (int(teacher_user_id), t_row[1], int(subject_id)),
        )
        conn.commit()
        aid = int(
            cur.execute(
                "SELECT id FROM faculty_assignments WHERE teacher_user_id = ? AND class_id = ? AND subject_id = ?",
                (int(teacher_user_id), int(class_id), int(subject_id)),
            ).fetchone()[0]
        )
        write_audit_log(
            "assignment.created",
            entity_type="faculty_assignment",
            entity_id=str(aid),
            details=f"teacher={t_row[1]};class={cls_row[1]};subject={sub_row[2]};by={acting_user.get('username')}",
        )
        create_notification(
            int(teacher_user_id),
            "New Subject Assignment",
            f"You were assigned to teach {sub_row[2]} for class {cls_row[1]}.",
            category="ASSIGNMENT",
            link_path="/classes",
        )
        return {
            "id": aid,
            "teacher_user_id": int(teacher_user_id),
            "teacher_username": t_row[1],
            "class_id": int(class_id),
            "class_name": cls_row[1],
            "subject_id": int(subject_id),
            "subject_name": sub_row[2],
            "department_id": dept_id,
        }
    finally:
        conn.close()


def delete_faculty_assignment(assignment_id: int, acting_user: dict) -> bool:
    scope = get_user_scope(acting_user)
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, class_id FROM faculty_assignments WHERE id = ?",
            (assignment_id,),
        ).fetchone()
        if not row:
            return False
        if not scope["all_access"] and int(row[1]) not in (scope["class_ids"] or []):
            raise PermissionError("Cannot remove assignment outside your department.")
        conn.execute("DELETE FROM faculty_assignments WHERE id = ?", (assignment_id,))
        conn.commit()
        write_audit_log(
            "assignment.deleted",
            entity_type="faculty_assignment",
            entity_id=str(assignment_id),
            details=f"by={acting_user.get('username')}",
        )
        return True
    finally:
        conn.close()


def get_hod_dashboard(user: dict) -> dict:
    scope = get_user_scope(user)
    threshold = get_policy_int("attendance_threshold_pct", 75)
    conn = get_connection()
    try:
        cur = conn.cursor()
        depts = list_departments(user)
        dept_cids = scope["class_ids"] if not scope["all_access"] else [
            int(r[0]) for r in cur.execute("SELECT id FROM classes").fetchall()
        ]
        teachers = list_teachers_in_scope(user)

        students_count = 0
        faces_count = 0
        subjects_count = 0
        pending_leaves = 0
        pending_corrections = 0
        defaulters = []
        class_metrics = []
        workload = []

        if dept_cids:
            ph = ",".join("?" * len(dept_cids))
            students_count = int(
                cur.execute(
                    f"SELECT COUNT(DISTINCT student_id) FROM class_students WHERE class_id IN ({ph})",
                    dept_cids,
                ).fetchone()[0]
            )
            faces_count = int(
                cur.execute(
                    f"""
                    SELECT COUNT(DISTINCT s.id)
                    FROM students s
                    JOIN class_students cs ON cs.student_id = s.id
                    WHERE cs.class_id IN ({ph}) AND s.db_key IS NOT NULL AND TRIM(s.db_key) != ''
                    """,
                    dept_cids,
                ).fetchone()[0]
            )
            subjects_count = int(
                cur.execute(
                    f"SELECT COUNT(*) FROM subjects WHERE class_id IN ({ph})",
                    dept_cids,
                ).fetchone()[0]
            )
            pending_leaves = int(
                cur.execute(
                    f"SELECT COUNT(*) FROM leave_applications WHERE status = 'PENDING' AND class_id IN ({ph})",
                    dept_cids,
                ).fetchone()[0]
            )
            pending_corrections = int(
                cur.execute(
                    f"SELECT COUNT(*) FROM attendance_corrections WHERE status = 'PENDING' AND class_id IN ({ph})",
                    dept_cids,
                ).fetchone()[0]
            )

            for cid in dept_cids:
                rep = get_class_cumulative_report(cid)
                pcts = [r["percentage"] for r in rep["rows"] if r["total_sessions"] > 0]
                avg_pct = round(sum(pcts) / len(pcts), 1) if pcts else 0.0
                cls_defs = [r for r in rep["rows"] if r["total_sessions"] > 0 and r["percentage"] < threshold]
                class_metrics.append({
                    "class_id": cid,
                    "class_name": rep["class_name"],
                    "student_count": len(rep["rows"]),
                    "avg_attendance_pct": avg_pct,
                    "defaulters_count": len(cls_defs),
                })
                for r in cls_defs:
                    defaulters.append({
                        "class_id": cid,
                        "class_name": rep["class_name"],
                        "mssv": r["mssv"],
                        "full_name": r["full_name"],
                        "percentage": r["percentage"],
                        "total_sessions": r["total_sessions"],
                        "attended": r["attended"],
                    })

            # Teacher workload inside scope
            for t in teachers:
                t_uid = t["id"]
                asg_cnt = int(
                    cur.execute(
                        f"SELECT COUNT(*) FROM faculty_assignments WHERE teacher_user_id = ? AND is_active = 1 AND class_id IN ({ph})",
                        [t_uid, *dept_cids],
                    ).fetchone()[0]
                )
                tt_cnt = int(
                    cur.execute(
                        f"SELECT COUNT(*) FROM timetable_slots WHERE teacher_user_id = ? AND class_id IN ({ph})",
                        [t_uid, *dept_cids],
                    ).fetchone()[0]
                )
                sess_cnt = int(
                    cur.execute(
                        f"""
                        SELECT COUNT(*)
                        FROM attendance_sessions a
                        JOIN faculty_assignments fa ON fa.class_id = a.class_id AND COALESCE(a.subject_id, 0) = fa.subject_id
                        WHERE fa.teacher_user_id = ? AND fa.is_active = 1 AND a.class_id IN ({ph})
                        """,
                        [t_uid, *dept_cids],
                    ).fetchone()[0]
                )
                workload.append({
                    "teacher_user_id": t_uid,
                    "teacher_username": t["username"],
                    "assigned_subjects": asg_cnt,
                    "weekly_slots": tt_cnt,
                    "completed_sessions": sess_cnt,
                })

        return {
            "departments": depts,
            "threshold_pct": threshold,
            "totals": {
                "departments": len(depts),
                "classes": len(dept_cids),
                "subjects": subjects_count,
                "teachers": len(teachers),
                "students": students_count,
                "enrolled_faces": faces_count,
                "pending_leaves": pending_leaves,
                "pending_corrections": pending_corrections,
                "defaulters_count": len(defaulters),
            },
            "class_metrics": class_metrics,
            "defaulters": sorted(defaulters, key=lambda d: d["percentage"])[:40],
            "teacher_workload": workload,
        }
    finally:
        conn.close()


# -----------------------------------------------------------------------------
# Notices & Announcements (Institutional + Departmental)
# -----------------------------------------------------------------------------
def list_notices(user: dict) -> list[dict]:
    scope = get_user_scope(user)
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT n.id, n.title, n.body, n.target_role, n.department_id, d.name,
                   n.class_id, c.class_name, n.priority, n.created_by, n.created_at
            FROM notices n
            LEFT JOIN departments d ON d.id = n.department_id
            LEFT JOIN classes c ON c.id = n.class_id
            ORDER BY n.id DESC
            LIMIT 50
            """
        ).fetchall()
        out = []
        for r in rows:
            did = int(r[4]) if r[4] is not None else None
            cid = int(r[6]) if r[6] is not None else None
            target = (r[3] or "ALL").upper()
            if not scope["all_access"]:
                if scope["role"] == "student":
                    if target not in {"ALL", "STUDENT"}:
                        continue
                    if cid is not None and cid not in (scope["class_ids"] or []):
                        continue
                    if did is not None and scope["class_ids"]:
                        cls_depts = {
                            int(dr[0])
                            for dr in conn.execute(
                                f"SELECT COALESCE(department_id, 0) FROM classes WHERE id IN ({','.join('?' * len(scope['class_ids']))})",
                                scope["class_ids"],
                            ).fetchall()
                        }
                        if did not in cls_depts:
                            continue
                elif scope["role"] == ROLE_HOD:
                    if did is not None and did not in scope["department_ids"]:
                        continue
                elif scope["role"] == ROLE_TEACHER:
                    if target not in {"ALL", "TEACHER", "STAFF"}:
                        continue
                    if did is not None and scope["department_ids"] and did not in scope["department_ids"]:
                        continue
                    if cid is not None and cid not in (scope["class_ids"] or []):
                        continue
            out.append({
                "id": int(r[0]),
                "title": r[1],
                "body": r[2],
                "target_role": target,
                "department_id": did,
                "department_name": r[5] or "Institution-Wide",
                "class_id": cid,
                "class_name": r[7],
                "priority": r[8],
                "created_by": r[9],
                "created_at": r[10],
            })
        return out
    finally:
        conn.close()


def create_notice(
    title: str,
    body: str,
    target_role: str,
    department_id: Optional[int],
    class_id: Optional[int],
    priority: str,
    acting_user: dict,
) -> dict:
    clean_title = (title or "").strip()
    clean_body = (body or "").strip()
    if not clean_title or not clean_body:
        raise ValueError("Notice title and message are required.")

    scope = get_user_scope(acting_user)
    if acting_user.get("role") == ROLE_HOD:
        if department_id is None:
            if len(scope["department_ids"]) == 1:
                department_id = scope["department_ids"][0]
            else:
                raise PermissionError("HOD notices must belong to an assigned department.")
        if int(department_id) not in scope["department_ids"]:
            raise PermissionError("HOD cannot publish notices for another department.")

    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO notices (title, body, target_role, department_id, class_id, priority, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_title,
                clean_body,
                (target_role or "ALL").strip().upper(),
                department_id,
                class_id,
                (priority or "NORMAL").strip().upper(),
                acting_user.get("username"),
                now,
            ),
        )
        conn.commit()
        nid = int(cur.lastrowid)
        write_audit_log(
            "notice.published",
            entity_type="notice",
            entity_id=str(nid),
            details=f"title={clean_title};dept={department_id};by={acting_user.get('username')}",
        )
        return {
            "id": nid,
            "title": clean_title,
            "body": clean_body,
            "target_role": (target_role or "ALL").strip().upper(),
            "department_id": department_id,
            "class_id": class_id,
            "priority": (priority or "NORMAL").strip().upper(),
            "created_by": acting_user.get("username"),
            "created_at": now,
        }
    finally:
        conn.close()


def delete_notice(notice_id: int, acting_user: dict) -> bool:
    scope = get_user_scope(acting_user)
    conn = get_connection()
    try:
        row = conn.execute("SELECT id, department_id FROM notices WHERE id = ?", (notice_id,)).fetchone()
        if not row:
            return False
        if not scope["all_access"]:
            if row[1] is None or int(row[1]) not in scope["department_ids"]:
                raise PermissionError("Cannot delete a notice outside your department.")
        conn.execute("DELETE FROM notices WHERE id = ?", (notice_id,))
        conn.commit()
        return True
    finally:
        conn.close()
