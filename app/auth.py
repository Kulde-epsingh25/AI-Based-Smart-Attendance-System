ROLE_ADMIN = "admin"
ROLE_HOD = "hod"
ROLE_TEACHER = "teacher"
ROLE_STUDENT = "student"
ROLE_VIEWER = "viewer"
SESSION_USER_KEY = "current_user"

try:
    import bcrypt
except ImportError:  # pragma: no cover - exercised only in misconfigured envs
    bcrypt = None

PERMISSIONS = {
    ROLE_ADMIN: {
        "department.manage",
        "program.manage",
        "hod.manage",
        "admin.users",
        "admin.overview",
        "policy.manage",
        "class.manage",
        "class.delete",
        "subject.manage",
        "assignment.manage",
        "timetable.manage",
        "calendar.manage",
        "roster.import",
        "student.transfer",
        "attendance.manual",
        "attendance.clear",
        "attendance.lock",
        "correction.request",
        "correction.approve",
        "leave.review",
        "leave.escalate",
        "report.export",
        "audit.view_all",
        "substitution.manage",
        "notice.publish",
        "system.monitor",
    },
    ROLE_HOD: {
        "hod.dashboard",
        "department.view",
        "department.teachers",
        "class.manage",
        "subject.manage",
        "assignment.manage",
        "timetable.manage",
        "calendar.manage",
        "roster.import",
        "student.transfer",
        "attendance.manual",
        "attendance.lock",
        "correction.request",
        "correction.approve",
        "leave.review",
        "report.export",
        "audit.view_dept",
        "substitution.manage",
        "notice.publish",
        "system.monitor",
    },
    ROLE_TEACHER: {
        "teacher.dashboard",
        "attendance.run",
        "attendance.manual",
        "correction.request",
        "roster.import",
        "face.register",
        "report.export",
        "system.monitor",
        "leave.review",
    },
    ROLE_STUDENT: {
        "student.self_view",
        "leave.apply",
        "dispute.submit",
        "face.self_enroll",
    },
    ROLE_VIEWER: {
        "system.monitor",
    },
}


def can_perform(role, permission):
    return permission in PERMISSIONS.get(role, set())


def _require_bcrypt():
    if bcrypt is None:
        raise RuntimeError(
            "bcrypt is required for password hashing. Install requirements.txt first."
        )


def hash_password(password):
    """Hash a plaintext password with bcrypt."""
    if not isinstance(password, str) or not password:
        raise ValueError("password must be a non-empty string")
    _require_bcrypt()
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password, password_hash):
    """Return True when a plaintext password matches a bcrypt hash."""
    if not password or not password_hash:
        return False
    _require_bcrypt()
    try:
        return bcrypt.checkpw(
            str(password).encode("utf-8"),
            str(password_hash).encode("utf-8"),
        )
    except (TypeError, ValueError):
        return False


def sanitize_user_for_session(user):
    """Keep only non-sensitive user fields in session state."""
    if not user:
        return None
    sanitized = {
        "id": int(user["id"]),
        "username": str(user["username"]),
        "role": str(user["role"]),
    }
    if user.get("student_id") is not None:
        sanitized["student_id"] = int(user["student_id"])
    if user.get("mssv"):
        sanitized["mssv"] = str(user["mssv"])
    if user.get("full_name"):
        sanitized["full_name"] = str(user["full_name"])
    if isinstance(user.get("department_ids"), list):
        sanitized["department_ids"] = [int(d) for d in user["department_ids"]]
    if isinstance(user.get("department_names"), list):
        sanitized["department_names"] = [str(n) for n in user["department_names"]]
    if isinstance(user.get("assigned_class_ids"), list):
        sanitized["assigned_class_ids"] = [int(c) for c in user["assigned_class_ids"]]
    if isinstance(user.get("assigned_subject_ids"), list):
        sanitized["assigned_subject_ids"] = [int(s) for s in user["assigned_subject_ids"]]
    return sanitized


def set_session_user(session_state, user):
    session_user = sanitize_user_for_session(user)
    session_state[SESSION_USER_KEY] = session_user
    session_state["user_role"] = session_user["role"]
    return session_user


def get_session_user(session_state):
    return sanitize_user_for_session(session_state.get(SESSION_USER_KEY))


def clear_session_user(session_state):
    session_state.pop(SESSION_USER_KEY, None)
    session_state.pop("user_role", None)


def is_admin(user):
    return bool(user) and user.get("role") == ROLE_ADMIN
