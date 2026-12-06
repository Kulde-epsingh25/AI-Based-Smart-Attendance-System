# AI-Based Smart Attendance System

**Four-role hierarchical AI attendance platform (`Super Admin`, `Sub-Admin / HOD`, `Teacher`, `Student`) combining InsightFace multi-face recognition, MiniFASNet passive anti-spoofing, CCTV/RTSP & webcam support, department-scoped governance, interactive student calendars, self Face ID enrollment, and audited leave/correction workflows.**

> Looking for step-by-step usage instructions per role? See **[ROLE_GUIDE.md](ROLE_GUIDE.md)**.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-TypeScript-61DAFB?style=for-the-badge&logo=react&logoColor=0B1220)
![ONNX Runtime](https://img.shields.io/badge/ONNX_Runtime-Inference-005CED?style=for-the-badge&logo=onnx&logoColor=white)
![Liveness](https://img.shields.io/badge/Liveness-MiniFASNetV2_PAD-ce1628?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)

---

## System Overview

| Layer | Responsibility | Key Files |
| --- | --- | --- |
| Recognition & Multi-Face Engine | InsightFace `buffalo_l` embeddings, per-face spatial tracking (supports 5+ simultaneous faces), temporal voting, simultaneous two-place conflict rejection | `src/recognize.py`, `src/face_model.py`, `app/add_face.py` |
| Anti-Spoofing (PAD) | Passive liveness detection via MiniFASNetV2 ONNX (`2.7×` crop margin), median temporal voting, replay/print scoring | `src/liveness.py`, `src/pad/minifasnet_onnx.py` |
| Native / CCTV Stream Runner | Local camera index and RTSP/HTTP CCTV stream runner with live OpenCV HUD and latency profiles | `app/native_camera.py`, `app/native_camera_runner.py` |
| Backend API & Security | FastAPI REST adapter, HMAC-SHA256 tokens, RBAC + department/subject/student Scope-Based Access Control (`SBAC`), fast Roll No. search, time window gate | `app/api.py`, `app/auth.py`, `app/user_store.py` |
| Domain Services | Institution/HOD setup, timetable & substitutions, session locks & corrections, calendars, leaves & escalations, cumulative reports, notifications & policies | `services/scope_service.py`, `services/institution_service.py`, `services/academics_service.py`, `services/calendar_service.py`, `services/leave_service.py`, `services/admin_service.py`, `services/report_service.py` |
| Persistence Layer | SQLite schema (`departments`, `programs`, `faculty_assignments`, `timetable_slots`, `attendance_corrections`, `system_policies`, `notices`, `notifications`, etc.), automated migrations & audit logs | `app/database.py`, `repositories/` |
| Web Frontend | React + TypeScript + Vite role-specific portals (`Super Admin`, `HOD`, `Teacher`, `Student`) with Error Boundary & live notifications bell | `frontend/src/` |

---

## Four-Role Architecture & Security Model

### 1. Super Admin (`admin`) — Institution-Wide Governance
- **Routes:** `/dashboard`, `/institution`, `/classes`, `/timetable`, `/corrections`, `/reports`, `/leaves`, `/events`, `/settings`
- **Capabilities:**
  - Create & manage academic **Departments**, **Programs** (`B.Tech`, `MCA`, `BCA`), **Classes/Sections**, **Subjects**, and **Faculty Assignments**.
  - Create/appoint **HOD** accounts (single or multi-department) and manage institutional users, statuses, and password resets.
  - Configure global **System Policies** (`attendance_threshold_pct`, `correction_window_days`, `enforce_attendance_window`, `attendance_window_start`, `attendance_window_end`, `duplicate_conflict_minutes`, `allow_hod_create_teacher`, `allow_hod_create_class`, `allow_student_self_enroll`).
  - Handle **Leave Escalations** escalated from HOD/Teacher, review **Corrections**, lock/unlock finalized sessions, inspect **CCTV & Recognition Logs**, and run system-wide reports & integrity checks.
- **Role Boundary:** Strictly separated from classroom biometric capture and camera operation (`403 Forbidden` on face enrollment & live camera endpoints).

### 2. Sub-Admin / HOD (`hod`) — Department-Scoped Administration
- **Routes:** `/hod`, `/institution`, `/classes`, `/timetable`, `/corrections`, `/enrollment`, `/live`, `/events`, `/reports`, `/leaves`, `/settings`
- **Capabilities:**
  - View department KPIs, class performance, faculty workload, and `< 75%` defaulters strictly within assigned department(s).
  - Create departmental teacher accounts (when policy-permitted), assign teachers to subjects/classes, transfer/promote students across departmental sections, manage department timetable slots & **same-day faculty substitutions**, publish department notices & calendar events, lock/unlock sessions, approve/reject corrections & student disputes, and inspect department-scoped audit logs.
- **Role Boundary:** Blocked (`403 Forbidden`) from creating departments/programs, modifying global policies, accessing System Settings/other departments, or managing institutional Admin accounts.

### 3. Teacher (`teacher`) — Assigned Classes & Subjects
- **Routes:** `/dashboard`, `/classes`, `/enrollment`, `/live`, `/events`, `/reports`, `/leaves`, `/timetable`, `/corrections`
- **Capabilities:**
  - View **My Classes & Subjects** (plus active same-day substitute covers) and personal **Timetable & Notices**.
  - Manage class rosters (single add, CSV/Excel import, joining dates), fast search students by Roll No. or Name, and enroll student faces from browser webcam.
  - Run **Live Attendance** in **Classroom Webcam** mode or **CCTV / RTSP Camera** mode (gated by attendance time window), perform manual attendance on unlocked sessions, submit audited **Correction Requests** for locked sessions, review student leave applications (with inline file viewer & Admin escalation), and export daily/cumulative reports.
- **Role Boundary:** Blocked (`403 Forbidden`) from unassigned classes/subjects, creating departments/programs/institutional subjects/holidays, or changing system policies.

### 4. Student (`student`) — Self-Only Portal
- **Route:** `/student`
- **Capabilities:**
  - Sign in using Roll No. (`mssv`) and manage password; all staff/admin endpoints return `403 Forbidden`.
  - **My Attendance & Calendar:** Color-coded daily calendar from `Joining Date -> Today`, subject analytics, and interactive `75%` Recovery / Safe-Skip Planner with CSV export & print support.
  - **Self Face ID:** Enroll own face via browser webcam (locked to canonical student key, gated by `allow_student_self_enroll`) with automatic duplicate biometric check.
  - **Leave Applications & Attendance Disputes:** Submit leave applications with proof attachments (`PDF`, image, `.txt`), withdraw `PENDING` leaves, submit **Attendance Disputes** for missed/incorrect sessions, and view personal weekly timetable, campus holidays, notices, and notifications.

---

## Key Anti-Fraud & Operational Safeguards

1. **Duplicate Face Biometric Direct Rejection (`409 Conflict`):** During face enrollment finalization (Teacher or Student Self Face ID), the extracted embedding is compared via cosine similarity (`>= 0.60`) against all enrolled identities; matching a different student profile triggers immediate rejection, deletes temporary captures, and writes `enrollment.duplicate_face_rejected` to audit logs.
2. **Simultaneous Two-Place Attendance Rejection (`REJECT_DUPLICATE_LOCATION` / `403`):** Marking a student `PRESENT`/`LATE` in one class while already marked `PRESENT`/`LATE` in another class within `duplicate_conflict_minutes` (default `60`) is directly rejected and logged under `attendance.duplicate_location_rejected`.
3. **Attendance Marking Time Window:** When `enforce_attendance_window=true`, live camera and same-day manual attendance operate only inside `attendance_window_start`–`attendance_window_end` or a matching same-day `timetable_slots` window (±15 min grace).
4. **Locked Session Protection:** Once HOD/Admin locks an attendance date/session, direct manual overrides are rejected (`403`) until unlocked or updated via an approved **Correction / Student Dispute**.

---

## Project Structure

```text
AI-Based-Smart-Attendance-System/
|-- app/
|   |-- api.py                      # FastAPI REST endpoints, RBAC/SBAC checks & student self-enrollment
|   |-- auth.py                     # 4-role permission matrix & bcrypt helpers
|   |-- config.py                   # Recognition, camera & PAD thresholds
|   |-- database.py                 # SQLite schema, migrations, conflict rejection & audit logging
|   |-- user_store.py               # User auth, scope attachment & student auto-provisioning
|   |-- add_face.py                 # Face capture preprocessing, duplicate check & embedding extraction
|   |-- native_camera.py            # Native & RTSP CCTV camera session controller
|   |-- native_camera_runner.py     # OpenCV webcam / RTSP attendance stream runner
|   `-- face_quality.py             # Quality assessment for enrollment frames
|-- frontend/
|   |-- src/
|   |   |-- components/             # AppShell (4-role nav + notifications), AttendanceCalendar, AttachmentPreviewModal
|   |   |-- context/                # Auth & scoped state providers
|   |   `-- pages/                  # Login, Dashboard, HodDashboard, Institution, Classes, Timetable, Corrections, Enrollment, LiveAttendance, Events, Reports, Leaves, Settings, StudentPortal
|   `-- package.json
|-- services/                       # Domain services (scope, institution, academics, calendar, leave, admin, report, attendance, class, student, recognition, audit)
|-- repositories/                   # SQLite repository layer
|-- src/
|   |-- recognize.py                # Realtime multi-face tracker, voting & liveness gate
|   |-- liveness.py                 # Passive PAD & optional rPPG decision fusion
|   `-- pad/minifasnet_onnx.py      # 2.7x crop MiniFASNetV2 ONNX wrapper
|-- tests/                          # Automated pytest suite (167 tests covering RBAC, HOD scope, duplicate rejection, time windows, leaves, PAD, multi-face)
|-- README.md
|-- ROLE_GUIDE.md                   # Role-by-role user handbook
|-- models/                         # Place local PAD/InsightFace models here (gitignored)
`-- data/                           # Runtime raw/processed faces, db.pkl, leave attachments (gitignored)
```

---

## Installation & Running

### 1. Python Backend (`http://127.0.0.1:8000`)

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Place the passive anti-spoofing ONNX model (`2.7_80x80_MiniFASNetV2.onnx`) at `models/pad/minifasnet.onnx` (or set `$env:PAD_MODEL_PATH`). Then launch FastAPI:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

### 2. React Frontend (`http://localhost:5173`)

```powershell
cd frontend
npm install
npm run dev -- --port 5173 --strictPort
```

---

## Default & Seeded Credentials

| Role | Username | Password | Notes |
| --- | --- | --- | --- |
| **Super Admin** | `admin` | `admin123` | Override via `ATTENDANCE_ADMIN_USERNAME` / `ATTENDANCE_ADMIN_PASSWORD` |
| **Teacher** | `teacher` | `teacher123` | Override via `ATTENDANCE_TEACHER_USERNAME` / `ATTENDANCE_TEACHER_PASSWORD` |
| **HOD** | Created by Admin | Set by Admin | Appoint via `Users & Roles` -> assign department(s) |
| **Student** | Roll No. (e.g. `12311087`) | Roll No. (`12311087`) | Auto-provisioned on first login; student can change password anytime |

---

## Testing & Verification

Run the full automated backend test suite (`167 passed` in isolated temporary SQLite DBs):

```powershell
$env:MPLCONFIGDIR = "$env:TEMP\mplconfig_test"
.\.venv\Scripts\python.exe -m pytest -v
```

Run frontend type-check, ESLint (`--max-warnings=0`), and production Vite build:

```powershell
cd frontend
npx tsc -b --noEmit
npx eslint . --max-warnings=0
npm run build
```
