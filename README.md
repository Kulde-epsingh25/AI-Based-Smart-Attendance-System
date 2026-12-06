# AI-Based Smart Attendance System

**Realtime face-recognition attendance with class- and subject-scoped identity matching, MiniFASNet passive anti-spoofing, interactive student calendars, leave workflow, and role-based Admin / Teacher / Student portals.**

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
| Recognition & Multi-Face Engine | InsightFace `buffalo_l` embeddings, per-face spatial tracking (supports 5+ simultaneous people), temporal voting, attendance logging | `src/recognize.py`, `src/face_model.py` |
| Anti-Spoofing (PAD) | Passive liveness detection via MiniFASNetV2 ONNX (`2.7×` crop margin), median temporal voting, replay/print scoring | `src/liveness.py`, `src/pad/minifasnet_onnx.py` |
| Backend API & Security | FastAPI REST adapter, HMAC-SHA256 signed session tokens, role guards, browser webcam frame processing, file streaming | `app/api.py`, `app/auth.py`, `app/user_store.py` |
| Business Services | Subjects, holidays/events, student calendars, leave attachments & approvals, admin user governance, cumulative reports | `services/calendar_service.py`, `services/leave_service.py`, `services/admin_service.py`, `services/report_service.py` |
| Persistence Layer | SQLite schema, automated migrations, repository CRUD, audit logs, and backup utilities | `app/database.py`, `repositories/` |
| Web Frontend | React + TypeScript + Vite portals for Admin, Teacher, and Student with browser webcam live attendance & inline document viewer | `frontend/src/` |

---

## Role-Based Use Cases

### Admin Portal (`/dashboard`, `/classes`, `/enrollment`, `/live`, `/events`, `/reports`, `/leaves`, `/settings`)
- **User & Role Governance (`Settings → Users & Roles`)**: Create `Teacher` or `Admin` accounts, search/filter all users (`admin`, `teacher`, `student`), suspend/reactivate accounts, and reset forgotten passwords for teachers or students.
- **Institution Overview (`Dashboard`)**: Cross-class KPIs (classes, subjects, active teachers, face enrollment coverage %, pending leave requests, and `< 75%` defaulters across branches).
- **Class Lifecycle & System Hygiene**: Create/delete classes, clear same-day attendance, inspect system audit logs (`/api/audit/logs`), and run database/face-embedding integrity checks (`/api/integrity/check`).

### Teacher Portal (`/dashboard`, `/classes`, `/enrollment`, `/live`, `/events`, `/reports`, `/leaves`)
- **Classes vs. Teacher-Defined Subjects**: Organize classes (student groups such as `CSE`, `IT`) separately from academic **Subjects** (`subject_name`, `subject_code`, `teacher_name`). Multiple subjects in the same class can record attendance on the same day.
- **Roster & Joining Dates**: Bulk import `.csv`/`.xlsx` rosters, add individual students with `joining_date`, edit joining dates inline, remove students, enroll face photos directly from the browser webcam, and inspect any student's calendar.
- **Holidays & Campus Events**: Publish institution-wide or class-specific `HOLIDAY` (automatically excluded from `ABSENT` counts) and `EVENT` entries.
- **Live Attendance Console (Browser Webcam)**: Streams `1280×720` browser webcam frames, overlays live bounding boxes and PAD liveness verdicts, and marks multiple students simultaneously in a single frame.
- **Daily Manual Override & Cumulative Reports (`Reports`)**: Switch between **Daily Session** (adjust `PRESENT`/`LATE`/`ABSENT` for any date and subject with audit trail) and **Cumulative Date-Range & Defaulters (`< 75%`)** reports with CSV export.
- **Leave Approvals with Inline Preview (`Leave Requests`)**: Preview student proof attachments (`PDF`, images, `.txt`) inside an inline modal without downloading, then `APPROVE` (converting missed dates to `ON_LEAVE`) or `REJECT` with remarks.

### Student Portal (`/student` — Self-Only Isolation)
- **Roll No. Login & Password Management**: Students sign in using their Roll No. (`mssv`) as both username and initial password (auto-provisioned cleanly on first login with bcrypt), and can update their password anytime. All staff/admin endpoints reject student tokens (`403 Forbidden`).
- **Interactive Attendance Calendar (`Joining Date → Today`)**: Color-coded monthly calendar showing `PRESENT`, `LATE`, `PARTIAL`, `ON_LEAVE`, `ABSENT`, `HOLIDAY`, `EVENT`, `WEEKEND`, and `NO_SESSION` for every day since joining, with day-level click inspection.
- **Subject Analytics & 75% Planner**: Anytime subject and date-range filters, **Recovery / Safe-Margin Planner** (`Attend next N sessions to reach 75%` / `Can miss up to M sessions`), printable view, and CSV export.
- **Leave Applications & Holiday Noticeboard**: Apply for leave (`MEDICAL`, `DUTY`, `ACADEMIC`, `PERSONAL`) with proof file attachments (up to 5 MB), preview uploaded files, withdraw `PENDING` leaves, and check upcoming holidays & campus events.

---

## Project Structure

```text
AI-Based-Smart-Attendance-System/
|-- app/
|   |-- api.py                      # FastAPI REST endpoints & HMAC token verification
|   |-- auth.py                     # Role permission matrix & bcrypt helpers
|   |-- config.py                   # Recognition, camera & PAD thresholds
|   |-- database.py                 # SQLite schema, safe migrations, legacy helpers
|   |-- user_store.py               # User auth, student Roll No. provisioning & password changes
|   |-- add_face.py                 # Capture preprocessing & InsightFace embedding extraction
|   `-- face_quality.py             # Quality checks for browser/native enrollment frames
|-- frontend/
|   |-- src/
|   |   |-- components/
|   |   |   |-- AppShell.tsx        # Role-aware navigation sidebar & header
|   |   |   |-- AttendanceCalendar.tsx
|   |   |   `-- AttachmentPreviewModal.tsx
|   |   |-- context/                # Auth & app state providers
|   |   `-- pages/                  # Login, Dashboard, Classes, Enrollment, LiveAttendance, Events, Reports, Leaves, Settings, StudentPortal
|   `-- package.json
|-- services/                       # Domain services (admin, calendar, leave, report, attendance, class, student, recognition, audit)
|-- repositories/                   # SQLite repository layer
|-- src/
|   |-- recognize.py                # Realtime multi-face tracker, voting & liveness gate
|   |-- liveness.py                 # Passive PAD & optional rPPG decision fusion
|   `-- pad/minifasnet_onnx.py      # 2.7x crop MiniFASNetV2 ONNX wrapper
|-- scripts/                        # Maintenance, migration, calibration & evaluation utilities
|-- tests/                          # Automated pytest suite (API, roles, calendar, leaves, PAD, multi-face)
|-- docs/                           # Technical design notes
|-- models/                         # Place local PAD/InsightFace models here (gitignored)
`-- data/                           # SQLite runtime artifacts, raw/processed faces, db.pkl, leave attachments (gitignored)
```

---

## Installation & Setup

### 1. Python Backend

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Download/place the passive anti-spoofing ONNX model (`2.7_80x80_MiniFASNetV2.onnx`) at:

```text
models/pad/minifasnet.onnx
```

Or override with `PAD_MODEL_PATH`:

```powershell
$env:PAD_MODEL_PATH = "C:\path\to\minifasnet.onnx"
```

### 2. React Frontend

```powershell
cd frontend
npm install
```

---

## Running the System

### Start API Backend (`http://127.0.0.1:8000`)

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

(Or `python run_api.py`.)

### Start React Frontend (`http://localhost:5173`)

```powershell
cd frontend
npm run dev -- --port 5173 --strictPort
```

---

## Default Accounts

| Role | Username | Initial Password | Access Scope |
| --- | --- | --- | --- |
| Admin | `admin` | `admin123` | User/role governance, classes, system settings, audit logs & all teacher controls |
| Teacher | `teacher` | `teacher123` | Subjects, rosters, holidays, live attendance, manual overrides, reports & leave review |
| Student | Roll No. (e.g. `12311087`) | Roll No. (auto-provisioned on first login) | Self-only attendance calendar, subject analytics, leave submission & notices |

Override seeded staff credentials and token signing secret via environment variables:

```powershell
$env:ATTENDANCE_ADMIN_USERNAME = "admin"
$env:ATTENDANCE_ADMIN_PASSWORD = "admin123"
$env:ATTENDANCE_TEACHER_USERNAME = "teacher"
$env:ATTENDANCE_TEACHER_PASSWORD = "teacher123"
$env:ATTENDANCE_TOKEN_SECRET = "change-this-in-production"
```

---

## Configuration Reference (`app/config.py`)

| Variable | Default | Purpose |
| --- | ---: | --- |
| `RECOGNITION_THRESHOLD` | `0.35` | Strong cosine distance match threshold |
| `REVIEW_THRESHOLD` | `0.45` | Ambiguous identity review zone |
| `CONFIDENCE_GAP` | `0.05` | Minimum distance gap between top-1 and top-2 match |
| `VOTE_WINDOW` | `2` | Consistent frames required before marking attendance |
| `MATCH_DISTANCE_PX` | `150` | Maximum tracker association distance for multi-face frames |
| `LIVENESS_ENABLED` | `true` | Enables fail-closed anti-spoofing gate |
| `PASSIVE_PAD_ENABLED` | `true` | Enables MiniFASNetV2 ONNX passive PAD |
| `PAD_MARGIN_RATIO` | `2.7` | Face crop expansion ratio calibrated for MiniFASNetV2 |
| `PAD_THRESHOLD` | `0.70` | Minimum fused PAD live score |
| `PAD_VOTING_WINDOW` | `3` | Median PAD smoothing window |
| `RPPG_ENABLED` | `false` | Optional pulse liveness (disabled by default for latency) |

---

## Testing & Verification

Run the full Python test suite (isolated temporary SQLite databases & attachments):

```powershell
$env:MPLCONFIGDIR = "$env:TEMP\mplconfig_test"
.\.venv\Scripts\python.exe -m pytest -v
```

Run frontend type-check, ESLint (zero warnings allowed), and production Vite build:

```powershell
cd frontend
npx tsc -b --noEmit
npx eslint . --max-warnings=0
npm run build
```

---

## Operational Notes

- `NEED_REVIEW` indicates a low-confidence recognition match; it is logged as a telemetry event and does not mark attendance or imply a spoof attack.
- Attendance is marked only when recognition is `ACCEPT`, passive PAD passes (`liveness_gate.allowed`), and temporal voting confirms identity.
- Holidays marked as `HOLIDAY` and teacher-approved leaves (`APPROVED`) exclude missed dates from unexcused `ABSENT` penalties.
