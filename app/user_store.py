"""Database-backed user lookup and authentication helpers."""

from datetime import datetime

from app.auth import (
    ROLE_STUDENT,
    hash_password,
    sanitize_user_for_session,
    verify_password,
)
from app.database import get_connection


def _attach_scope(conn, user):
    if user is None:
        return None
    uid = int(user["id"])
    dept_rows = conn.execute(
        """
        SELECT d.id, d.name
        FROM user_departments ud
        JOIN departments d ON d.id = ud.department_id
        WHERE ud.user_id = ?
        ORDER BY ud.is_primary DESC, d.name ASC
        """,
        (uid,),
    ).fetchall()
    user["department_ids"] = [int(r[0]) for r in dept_rows]
    user["department_names"] = [str(r[1]) for r in dept_rows]

    assign_rows = conn.execute(
        """
        SELECT DISTINCT class_id, subject_id
        FROM faculty_assignments
        WHERE teacher_user_id = ? AND is_active = 1
        """,
        (uid,),
    ).fetchall()
    user["assigned_class_ids"] = sorted({int(r[0]) for r in assign_rows if r[0] is not None})
    user["assigned_subject_ids"] = sorted({int(r[1]) for r in assign_rows if r[1] is not None})
    return user


def _row_to_user(row):
    if row is None:
        return None
    return {
        "id": row[0],
        "username": row[1],
        "password_hash": row[2],
        "role": row[3],
        "is_active": row[4],
        "student_id": row[5],
        "mssv": row[6],
        "full_name": row[7],
    }


def get_user_by_username(username, include_hash=False):
    username = str(username or "").strip()
    if not username:
        return None

    conn = get_connection()
    row = conn.execute(
        """
        SELECT u.id, u.username, u.password_hash, u.role, u.is_active,
               u.student_id, s.mssv, s.full_name
        FROM users u
        LEFT JOIN students s ON u.student_id = s.id
        WHERE LOWER(u.username) = LOWER(?)
        """,
        (username,),
    ).fetchone()
    user = _row_to_user(row)
    if user is not None:
        _attach_scope(conn, user)
    conn.close()

    if user is None:
        return None
    if include_hash:
        return user
    return sanitize_user_for_session(user)


def get_user_by_id(user_id):
    if user_id is None:
        return None
    conn = get_connection()
    row = conn.execute(
        """
        SELECT u.id, u.username, u.password_hash, u.role, u.is_active,
               u.student_id, s.mssv, s.full_name
        FROM users u
        LEFT JOIN students s ON u.student_id = s.id
        WHERE u.id = ?
        """,
        (int(user_id),),
    ).fetchone()
    user = _row_to_user(row)
    if user is not None:
        _attach_scope(conn, user)
    conn.close()
    return user


def _provision_student_user_if_matched(username, password):
    """Auto-create a student user account on first Roll No. login (default password = Roll No.)."""
    username = str(username or "").strip()
    if not username or not password:
        return None

    conn = get_connection()
    row = conn.execute(
        """
        SELECT id, mssv, full_name
        FROM students
        WHERE LOWER(mssv) = LOWER(?)
        """,
        (username,),
    ).fetchone()
    if row is None:
        conn.close()
        return None

    student_id, mssv, full_name = row
    if password != mssv:
        conn.close()
        return None

    pw_hash = hash_password(password)
    now = datetime.now().isoformat()
    try:
        conn.execute(
            """
            INSERT INTO users (username, password_hash, role, created_at, is_active, student_id)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (mssv, pw_hash, ROLE_STUDENT, now, student_id),
        )
        conn.commit()
    except Exception:
        conn.close()
        return None

    user_id = conn.execute(
        "SELECT id FROM users WHERE username=?",
        (mssv,),
    ).fetchone()[0]
    conn.close()
    return sanitize_user_for_session(
        {
            "id": user_id,
            "username": mssv,
            "role": ROLE_STUDENT,
            "student_id": student_id,
            "mssv": mssv,
            "full_name": full_name,
        }
    )


def authenticate_user(username, password):
    user = get_user_by_username(username, include_hash=True)
    if user is None:
        return _provision_student_user_if_matched(username, password)
    if int(user["is_active"]) != 1:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    return sanitize_user_for_session(user)


def get_user_by_id(user_id):
    if user_id is None:
        return None
    conn = get_connection()
    row = conn.execute(
        """
        SELECT u.id, u.username, u.password_hash, u.role, u.is_active,
               u.student_id, s.mssv, s.full_name
        FROM users u
        LEFT JOIN students s ON u.student_id = s.id
        WHERE u.id = ?
        """,
        (int(user_id),),
    ).fetchone()
    conn.close()
    return _row_to_user(row)


def change_user_password(user_id, current_password, new_password):
    """Update a user's password after verifying their current password."""
    if not new_password or len(new_password) < 4:
        return False, "New password must be at least 4 characters long."

    conn = get_connection()
    row = conn.execute(
        "SELECT password_hash FROM users WHERE id=? AND is_active=1",
        (int(user_id),),
    ).fetchone()
    if row is None or not verify_password(current_password, row[0]):
        conn.close()
        return False, "Current password is incorrect."

    conn.execute(
        "UPDATE users SET password_hash=? WHERE id=?",
        (hash_password(new_password), int(user_id)),
    )
    conn.commit()
    conn.close()
    return True, "Password updated successfully."
