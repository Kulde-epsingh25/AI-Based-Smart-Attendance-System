# Auth, Token Security & Audit Design

## Roles & Permission Matrix (`app/auth.py`)

Passwords are hashed with `bcrypt` before persistence in SQLite (`users` table).

| Role | Key Permissions |
| --- | --- |
| `admin` | `admin.users`, `admin.overview`, `class.delete`, `attendance.clear`, `attendance.run`, `attendance.manual`, `roster.import`, `face.register`, `report.export`, `subject.manage`, `calendar.manage`, `leave.review`, `system.monitor` |
| `teacher` | `attendance.run`, `attendance.manual`, `roster.import`, `face.register`, `report.export`, `subject.manage`, `calendar.manage`, `leave.review`, `system.monitor` |
| `student` | `student.self_view`, `leave.apply` |
| `viewer` | `system.monitor` |

## Authentication & Token Signing

- **Seeding (`app/database.py`)**: `init_db()` seeds default `admin` (`admin123`) and `teacher` (`teacher123`) accounts unless overridden via `ATTENDANCE_ADMIN_*` / `ATTENDANCE_TEACHER_*`.
- **Student Auto-Provisioning (`app/user_store.py`)**: On first sign-in with an existing student's Roll No. (`students.mssv`) as both username and password, `_provision_student_user_if_matched` creates an active `student` user linked via `users.student_id`. Students update passwords via `POST /api/student/change-password`; admins can reset forgotten passwords via `POST /api/admin/users/{id}/reset-password`.
- **HMAC-SHA256 Signed Session Tokens (`app/api.py`)**: `encode_token` emits `<payload_b64>.<hmac_hex>` signed using `ATTENDANCE_TOKEN_SECRET` (or `data/.token_secret`). Unsigned or tampered tokens return `401 Unauthorized`. `get_current_user` also checks `users.is_active == 1` so suspended accounts lose access immediately.
- **Role Isolation**:
  - `check_staff()` restricts class rosters, subjects, camera controls, recognition logs, cumulative reports, and leave queues to `admin`/`teacher` (`403` for students).
  - `/api/admin/*`, `/api/audit/logs`, and `/api/integrity/check` require `"admin.users"` / `"admin.overview"` (`403` for teachers and students).
  - `/api/student/me/*` resolves `student_id` strictly from the verified token payload, never from query parameters.

## Audit Trail (`audit_logs`)

Security-sensitive mutations (`attendance.logged`, `attendance.manual_override`, `attendance.cleared`, `admin.user_created`, `admin.user_status_changed`, `admin.password_reset`, `leave.submitted`, `leave.approved`, `leave.rejected`, `leave.withdrawn`, `subject.*`, `calendar.*`, `roster.*`) are written to `audit_logs` with `actor_username`, `entity_type`, `entity_id`, `details`, and ISO timestamps.

## Tests

Coverage lives in:
- `tests/test_auth.py`
- `tests/test_schema_audit.py`
- `tests/test_student_portal.py`
- `tests/test_roles_usecases.py`
