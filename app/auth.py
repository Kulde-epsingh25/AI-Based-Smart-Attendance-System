ROLE_ADMIN = "admin"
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
        "attendance.run",
        "attendance.clear",
        "attendance.manual",
        "class.delete",
        "roster.import",
        "face.register",
        "report.export",
        "system.monitor",
        "subject.manage",
        "calendar.manage",
        "leave.review",
        "admin.users",
        "admin.overview",
    },
    ROLE_TEACHER: {
        "attendance.run",
        "attendance.manual",
        "roster.import",
        "face.register",
        "report.export",
        "system.monitor",
        "subject.manage",
        "calendar.manage",
        "leave.review",
    },
    ROLE_STUDENT: {
        "student.self_view",
        "leave.apply",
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
