# AI-Based Smart Attendance System — Visual Technical & Architectural Guide

> **From Beginner Concepts to Production Internals (`Major2027`)**  
> Everything in this guide is mapped directly to verified source files, model binaries, configuration constants, and empirical CPU benchmark runs in this repository.

---

## 1. The 30-Second Visual Summary (Basic Level)

Imagine a smart classroom camera that does **not** just match faces blindly—it solves **four hard problems at once**:

```
  [1. Find Faces Fast] ──▶ [2. Verify Real Human Skin] ──▶ [3. Identify Student] ──▶ [4. Enforce College Rules]
   InsightFace det_10g       MiniFASNetV2 ONNX (PAD)        ArcFace w600k_r50        4-Role RBAC + Timetable
   (Scaled 0.4x Frame)       (2.7x Crop -> 80x80x3)          (512-D Unit Vector)      (Admin / HOD / Teacher / Student)
```

> [!IMPORTANT]
> **Why This Is NOT Just a "Hello World OpenCV Project":**  
> 1. **Zero Training-From-Scratch Overfitting:** Instead of training a CNN on 50 student photos, it pairs two industrial ONNX models (**ArcFace ResNet-50** for 512-D identity vectors + **MiniFASNetV2** for passive anti-spoofing).  
> 2. **Multi-Frame Noise Defense:** A centroid **FaceTracker (`150 px`)** smooths identity across **2 frames** (`VOTE_WINDOW`) and anti-spoofing across **3 frames** (`PAD_VOTING_WINDOW`).  
> 3. **Duplicate Identity Blocker:** During enrollment (`>= 8` frames), **`DuplicateFaceError`** blocks any student from registering the same face under a second roll number (`cosine similarity >= 0.60`).

---

## 2. Complete System Mind Map

```mermaid
flowchart LR
    ROOT(("Smart Attendance System\nMajor2027"))

    ROOT --> L1["1. Vision & AI Engine"]
    ROOT --> L2["2. Web Stack & Storage"]
    ROOT --> L3["3. 4-Role Academic Portal"]
    ROOT --> L4["4. Calibration & Benchmarks"]

    L1 --> V1["Detection: SCRFD/RetinaFace (det_10g.onnx)"]
    L1 --> V2["Recognition: ArcFace ResNet-50 (w600k_r50.onnx, 512-D)"]
    L1 --> V3["Anti-Spoof PAD: MiniFASNetV2 (minifasnet.onnx, 80x80)"]
    L1 --> V4["Secondary Checks: FFT/LBP Texture + POS rPPG Pulse"]
    L1 --> V5["Tracking & Fusion: FaceTracker + fuse_decision()"]

    L2 --> S1["Frontend: React 19 + TypeScript 6 + Vite 8 + Router 7"]
    L2 --> S2["Backend: FastAPI 0.136.3 + Pydantic v2 + Uvicorn"]
    L2 --> S3["Security: bcrypt 4.3.0 + HMAC-SHA256 Bearer Tokens"]
    L2 --> S4["Data: SQLite (22 Tables) + db.pkl Cache + Raw/Processed JPG"]

    L3 --> R1["Super Admin (/institution): Depts, Programs, HODs, Policies, Audits"]
    L3 --> R2["HOD (/hod): Dept Teachers, Classes, Timetable, Escalations, Locks"]
    L3 --> R3["Teacher (/live, /enroll): Camera/CCTV Attendance, Face Register, Leaves"]
    L3 --> R4["Student (/student): Self Face Enroll, Calendar, Leaves, Disputes"]

    L4 --> C1["Threshold Tuning: evaluate_recognition_threshold.py (FAR/FRR/EER)"]
    L4 --> C2["Spoof Audit: evaluate_pad.py (APCER/BPCER/ACER)"]
    L4 --> C3["Camera Tuning: tune_native_camera.py (FPS / Sharpness / MJPG)"]
    L4 --> C4["Measured Baseline: 167 Pytest + Load (1-20 users) + FPS (1-15 faces)"]
```

---

## 3. End-to-End Technology Stack Matrix

```mermaid
flowchart TB
    subgraph FE["BROWSER LAYER — React 19 + TypeScript 6 + Vite 8"]
        direction LR
        Pages["14 Protected Pages (Login, Dashboard, HodDashboard,\nInstitution, Classes, Enrollment, LiveAttendance,\nTimetable, Corrections, Leaves, Events, Reports, Settings, StudentPortal)"]
        Router["Role Guards in App.tsx:\nPrivateRoute | AdminOrHodRoute | TeacherOrHodRoute | StaffRoute | StudentRoute"]
    end

    subgraph API["API & AUTH LAYER — FastAPI 0.136.3 + Uvicorn 0.48.0"]
        direction LR
        Auth["bcrypt 4.3.0 Password Check\n+ HMAC-SHA256 Token Guard"]
        Endpoints["~75 REST Routes (/api/auth, /api/classes,\n/api/faces/enroll, /api/camera, /api/policies...)"]
        Subproc["Native Camera Subprocess\n(OpenCV CAP_DSHOW / MJPG 640x360@60 or 1280x720@30)"]
    end

    subgraph BIZ["SERVICES & REPOSITORIES — services/ + app/repositories/"]
        direction LR
        Svc["Scope Enforcement + Business Rules\n(Attendance Window, Locks, Leave Workflows, Escalations)"]
    end

    subgraph AI["AI INFERENCE ENGINE — ONNX Runtime 1.26.0 (CPUExecutionProvider)"]
        direction LR
        Buffalo["InsightFace 1.0.1 (buffalo_l)\ndet_10g.onnx + w600k_r50.onnx"]
        MiniFAS["MiniFASNetV2 ONNX\nmodels/pad/minifasnet.onnx (1.74 MB)"]
        Fusion["Temporal Voting + Score Fusion\n(src/recognize.py + src/fusion.py)"]
    end

    subgraph DB["PERSISTENCE LAYER"]
        direction LR
        SQLite[("SQLite app/attendance.db\n22 Relational Tables + PRAGMA FK")]
        Pkl[("data/embeddings/db.pkl\n512-D Unit Templates + Metadata")]
    end

    FE -->|"JSON + Base64 Frames / FormData"| API
    API --> BIZ --> DB
    API --> AI --> DB
```

| Stack Category | Package / Tool | Version | Exact Purpose in Project |
|---|---|---:|---|
| **Core Language** | Python | `3.11.9` (`.venv`) / `3.14` | AI inference, REST server, CLI tools, Pytest suite |
| **Web API** | `fastapi`, `uvicorn`, `pydantic`, `python-multipart` | `0.136.3`, `0.48.0`, `2.13.4`, `0.0.30` | HTTP server, request schemas, image/attachment uploads |
| **Auth & Crypto** | `bcrypt`, `hmac` + `hashlib` (stdlib) | `4.3.0` | Salted password hashing (`app/auth.py`) & stateless HMAC tokens (`app/api.py`) |
| **Frontend SPA** | `react`, `react-dom`, `react-router-dom`, `lucide-react` | `19.2.6`, `19.2.6`, `7.17.0`, `1.18.0` | Multi-role interactive dashboard, camera enrollment & live polling HUD |
| **Build & Lint** | `typescript`, `vite`, `@vitejs/plugin-react`, `eslint` | `~6.0.2`, `8.0.12`, `6.0.1`, `10.3.0` | Strict static type checking & production asset bundling |
| **Face Detection/ID** | `insightface`, `onnxruntime`, `onnx` | `1.0.1`, `1.26.0`, `1.21.0` | SCRFD/RetinaFace detection & ArcFace ResNet-50 512-D embeddings |
| **Image & Texture CV** | `opencv-python`, `Pillow`, `scikit-image` | `4.9.0.80`, `10.3.0`, `0.24.0` | Frame I/O, resizing, Laplacian focus check, uniform LBP texture features |
| **Data & Metrics** | `numpy`, `pandas`, `scikit-learn`, `matplotlib`, `openpyxl` | `1.26.4`, `2.3.3`, `1.4.2`, `3.8.4`, `3.1.5` | Cosine matrix math, ROC/AUC/EER curves, CSV/Excel report exports |
| **Legacy UI** | `streamlit` | `1.58.0` | Secondary standalone admin/monitor pages (`app/main.py`, `app/pages/`) |

---

## 4. Tensor & Data Transformation Pipeline (How Raw Pixels Become Attendance)

Visualizing **exact image dimensions, tensor shapes, and math operations** at every step:

```mermaid
flowchart LR
    A["Raw Camera Frame\n1280 x 720 x 3 (BGR uint8)"] --> B["Detection Downscale\nRECOGNITION_FRAME_SCALE = 0.4\n(~512 x 288)"]
    B --> C["SCRFD Detector\ndet_10g.onnx\ndet_size=(640,640), thresh>=0.5"]

    C -->|"Face BBox + 5 Landmarks"| D1["Branch A: Identity Alignment\n112 x 112 x 3 Normalized Crop"]
    C -->|"Face BBox"| D2["Branch B: Context Spoof Crop\nExpand 2.7x (PAD_MARGIN_RATIO)\nResize -> 80 x 80 x 3 NCHW float32"]

    D1 --> E1["ArcFace ResNet-50\nw600k_r50.onnx\n-> 512-D Float Vector -> L2 Norm"]
    D2 --> E2["MiniFASNetV2 ONNX\nmodels/pad/minifasnet.onnx\n-> 3 Logits -> Softmax Probs"]

    E1 --> F1["Cosine Distance vs db.pkl\nd = 1 - dot(probe, template)"]
    E2 --> F2["live_score, print_score, replay_score\n3-Frame Median Filter"]

    F1 --> G["fuse_decision()\nACCEPT / REJECT_SPOOF /\nREJECT_UNKNOWN / CHALLENGE_REQUIRED"]
    F2 --> G
```

---

## 5. Decision Math & Threshold Spectrum (Advanced View)

### 5.1 Dual-Check Face Matching Spectrum (`src/recognize.py:classify_match`)

Every detected face computes cosine distance $d = 1 - (\hat{p} \cdot \hat{t}_i)$ against all enrolled unit embeddings in `db.pkl`, plus margin $\text{gap} = d_{\text{2nd best}} - d_{\text{best}}$:

```
Cosine Distance d:   0.00 ──────────────────── 0.35 ────────── 0.45 ──────────────────── 1.00
                     │     STRONG MATCH        │  GRAY ZONE   │      REJECTED            │
                     │ (Requires gap > 0.05)   │ (No Auto-Log)│                          │
Decision:            └─────── ACCEPT ──────────┴─ NEED_REVIEW ┴───────── UNKNOWN ────────┘
                                ▲
                   Real local enrollment test range:
                   d = 0.0154 .. 0.0530  (gap = 0.8280 .. 0.8789)
```

### 5.2 Three-Zone Passive Anti-Spoofing Gate (`PAD`)

```
Live Score (MiniFASNetV2):
  0.00 ─────────── 0.35 ────────────────────── 0.70 ────────────── 0.90 ── 1.00
  │    SPOOF       │      UNCERTAIN ZONE        │       LIVE        │ CLEAR │
  │ (or spoof>=0.8)│  Triggers 3-Frame Median   │   (Normal Pass)   │ FAST  │
  └─ REJECT_SPOOF ─┴──── CHALLENGE_REQUIRED ────┴────── ACCEPT ─────┴─PASS──┘
     (Fail-closed)     (Active check / hold)        (Real local: 0.9859..1.0)
```

### 5.3 Real Worked Numerical Trace (Measured From Local Test Run)

Using real measured values from [recognition_local_smoke.csv](benchmark_results/datasets/recognition_local_smoke.csv):
1. **Input Image:** `Kuldeep_Singh_12311087_000.jpg` (`buffalo_l` detects `det_score >= 0.5`).
2. **Identity Cosine Check:** Nearest gallery template cosine distance = **`0.0154`** (`< 0.35` threshold ✔), second-nearest candidate = `0.8943` → separation **gap = `0.8789`** (`> 0.05` ✔) → `MatchDecision("ACCEPT", confidence=0.9846)`.
3. **PAD Anti-Spoof Check (`7.14 ms` mean):** `2.7×` crop resized to `80×80` → MiniFASNetV2 outputs **`live_score = 0.9999`** (`>= 0.90` clear-live threshold ✔) → `LIVENESS_LIVE`.
4. **Tracker State Machine:** `FaceTracker` confirms `VOTE_WINDOW = 2` identical votes + active class attendance window → inserts row into `attendance` & `recognition_events` (`1` record/day idempotent lock).

---

## 6. FaceTracker & Attendance Decision State Machine

```mermaid
stateDiagram-v2
    [*] --> TrackCreated : New face centroid (> 150px from active tracks)
    TrackCreated --> AccumulatingVotes : Append matched name to vote_buffer (max 6)
    AccumulatingVotes --> AccumulatingVotes : Frames < VOTE_WINDOW (2)
    AccumulatingVotes --> IdentityConfirmed : Same ID across 2 consecutive frames (Ratio 1.0)
    AccumulatingVotes --> UnknownHeld : Repeated "Unknown" or REVIEW zone

    IdentityConfirmed --> PADGate : Run MiniFASNetV2 (2.7x 80x80)
    PADGate --> RejectedSpoof : clear_spoof (spoof >= 0.80) OR median spoof >= 0.35
    PADGate --> ChallengeRequired : 0.35 < median_live < 0.70
    PADGate --> StaticRiskCheck : live_score >= 0.70 (clear >= 0.90)

    StaticRiskCheck --> LoggedPresent : movement >= 20px or age <= 8.0s + Not marked today
    StaticRiskCheck --> AlreadyMarked : Already in today attendance cache
    TrackCreated --> Expired : Missing > TRACKER_TIMEOUT (6.0s)
    RejectedSpoof --> [*]
    LoggedPresent --> [*]
    AlreadyMarked --> [*]
    Expired --> [*]
```

---

## 7. How the Models Are "Trained" (Enrolled) & Tuned

> [!NOTE]
> **No Backpropagation Training Needed Here:** Heavy neural training ran upstream on large public face/spoof datasets (`WebFace600K` for ArcFace; `CASIA-SURF`/`OULU-NPU` for MiniFASNetV2). Inside `Major2027`, **"training"** means **multi-frame student template synthesis**, and **"tuning"** means **calibrating similarity/PAD thresholds & webcam capture settings**.

### 7.1 Enrollment ("Template Training") + Duplicate Face Blocker

```mermaid
sequenceDiagram
    autonumber
    actor User as Teacher / Student Self-Enroll
    participant QG as Quality Gate (app/face_quality.py)
    participant AI as InsightFace buffalo_l
    participant DG as Duplicate Blocker (app/add_face.py)
    participant DB as data/embeddings/db.pkl + SQLite

    loop Collect 8 to 15 Clean Frames (MIN_CAPTURE_IMAGES = 8)
        User->>QG: Submit webcam/upload frame
        QG->>QG: Reject if NO_FACE / MULTIPLE_FACES / size<80px / brightness outside 50..220 / blur<80
        QG-->>User: Live UI feedback + valid counter
    end

    User->>AI: Finalize enrollment batch
    AI->>AI: Align 112x112 crops -> extract N x 512-D unit embeddings -> np.mean() -> L2 normalize centroid
    AI->>DG: check_duplicate_face(person_key, centroid, similarity_threshold=0.60)

    alt Cosine Similarity >= 0.60 against another student
        DG-->>User: HARD BLOCK (DuplicateFaceError) + write_audit_log("face.duplicate_rejected")
    else Unique Biometric Signature
        DG->>DB: Atomic save to db.pkl + SQLite face_identities + link student.face_key
        DB-->>User: Enrollment Active
    end
```

### 7.2 Systematic Tuning Toolkit (4 Verification Levers)

1. **Identity Threshold Calibration ([scripts/evaluate_recognition_threshold.py](scripts/evaluate_recognition_threshold.py)):**
   - Generates all genuine intra-person pairs and impostor cross-person pairs (`cosine_score()`).
   - Sweeps thresholds from `0.0` to `1.0`, plots `ROC` + `FAR/FRR` intersection curves, and outputs **Equal Error Rate (`EER`)** & optimal cutoff.
2. **Presentation Attack Calibration ([scripts/evaluate_pad.py](scripts/evaluate_pad.py)):**
   - Evaluates labeled samples in `datasets/pad/` (`genuine`, `print_attack`, `screen_attack`, `cutout_attack`) using ISO/IEC 30107-3 metrics:
     - **APCER** = Attack Presentation Classification Error Rate (spoofs falsely accepted as live)
     - **BPCER** = Bona Fide Presentation Classification Error Rate (real people falsely rejected)
     - **ACER** = $(\text{APCER} + \text{BPCER}) / 2$
3. **Webcam Hardware Profiling ([src/tune_native_camera.py](src/tune_native_camera.py) & [app/camera_profiles.py](app/camera_profiles.py)):**
   - Benchmarks Windows DirectShow (`CAP_DSHOW`) + `MJPG` compression (`640×360 @ 60 FPS` `"smooth"` profile vs `1280×720 @ 30 FPS`), measuring real frame-read latency (`ms`), Laplacian focus sharpness, and brightness.
4. **Runtime Frame Throttling ([app/config.py](app/config.py)):**
   - `SKIP_FRAMES = 4` + `NATIVE_CAMERA_RECOGNITION_INTERVAL = 0.20s` decouples smooth display FPS from heavy `buffalo_l` CPU inference (`~205 ms` per frame).

---

## 8. 4-Role Governance, Frontend Route Matrix & SQLite Schema

### 8.1 Hierarchical Access & UI Route Separation (`app/auth.py` + `frontend/src/App.tsx`)

```mermaid
flowchart TB
    L["/login — Auth Gate (bcrypt + HMAC-SHA256 Token)"]
    L -->|"role = admin"| A["Super Admin\n/dashboard, /institution, /classes,\n/events, /reports, /leaves, /corrections, /settings"]
    L -->|"role = hod"| H["HOD (Sub-Admin)\n/hod, /institution, /classes, /timetable,\n/enroll, /live, /events, /reports, /leaves, /corrections"]
    L -->|"role = teacher"| T["Teacher\n/dashboard, /classes, /enroll, /live,\n/timetable, /events, /reports, /leaves, /corrections, /settings"]
    L -->|"role = student"| S["Student\n/student (Self Face Enroll, Calendar,\nLeaves, Attendance Disputes, Defaulter Status)"]
```

> [!TIP]
> Notice the strict separation built directly into route guards (`App.tsx`): **Super Admin (`admin`)** manages institution structure, policies, and audit logs (`AdminOrHodRoute`) and is redirected away from operational camera pages (`TeacherOrHodRoute`), while **Teachers** and **HODs** run enrollment/live CCTV attendance and **Students** can only access their personal portal (`StudentRoute`).

### 8.2 Relational Database Map (`app/database.py` — 22 Tables)

```mermaid
erDiagram
    departments ||--o{ programs : "offers"
    departments ||--o{ user_departments : "grants_scope"
    users ||--o{ user_departments : "assigned_to"
    programs ||--o{ classes : "organizes"
    classes ||--o{ class_students : "rosters"
    students ||--o{ class_students : "enrolled_in"
    classes ||--o{ subjects : "defines"
    users ||--o{ faculty_assignments : "assigned_subjects"
    classes ||--o{ timetable_slots : "weekly_schedule"
    classes ||--o{ attendance_sessions : "opens_window"
    students ||--o{ attendance : "daily_marks"
    students ||--o| face_identities : "stores_512d_vec"
    students ||--o{ recognition_events : "audit_stream"
    students ||--o{ leave_applications : "requests"
    attendance ||--o{ attendance_corrections : "adjusts"
```

Plus standalone governance tables: `calendar_events`, `faculty_substitutions`, `notices`, `notifications`, `system_policies`, and `audit_logs`.

---

## 9. Empirical CPU Performance Visualizations & Measured Benchmarks

![Baseline AI & System Performance Graphs](benchmark_results/reports/performance_graphs.png)

*Generated directly from isolated benchmark runs at commit `b74126d` on AMD Ryzen 5 5600H (6C/12T), `7.34 GB` RAM, `CPUExecutionProvider` (see [PERFORMANCE_MATRIX.md](PERFORMANCE_MATRIX.md)).*

### 9.1 Multi-Face Scaling Chart (`1` to `15` Simultaneous Faces at `1280×720`)

```mermaid
xychart-beta
    title "Multi-Face CPU Processing Latency vs Simultaneous Faces"
    x-axis ["1 Face", "2 Faces", "5 Faces", "10 Faces", "15 Faces"]
    y-axis "Mean Frame Latency (ms)" 0 --> 900
    bar [205.07, 238.44, 352.82, 565.65, 799.88]
    line [205.07, 238.44, 352.82, 565.65, 799.88]
```

### 9.2 Key Measured Metrics Snapshot

| Domain | Verified Benchmark Result | Raw Evidence |
|---|---|---|
| **Test Suite & Frontend Build** | `167 passed` Pytest (`61.30s`), TypeScript `0` err (`6.17s`), ESLint `0` err (`10.21s`), Vite build (`5.68s`) | [backend_tests.txt](benchmark_results/logs/backend_tests.txt) |
| **Cold AI Load & Peak RAM** | `1,908.94 ms` model load; `305.65 MB` loaded → `471.8 MB` steady → `637.33 MB` worker peak | [ai_benchmark_summary.json](benchmark_results/reports/ai_benchmark_summary.json) |
| **Passive PAD Speed (CPU)** | Mean `7.14 ms` (`P50 = 2.62 ms`, `P95 = 24.02 ms`), `16/16` genuine smoke captures `LIVE` (`0.9969` mean score) | [recognition_local_smoke.csv](benchmark_results/datasets/recognition_local_smoke.csv) |
| **Multi-Face Scaling** | `4.88 FPS` (`1` face, `205 ms`) → `2.83 FPS` (`5` faces, `353 ms`) → `1.25 FPS` (`15` faces, `800 ms`, `18.75 faces/s`) | [multiface_benchmark.csv](benchmark_results/datasets/multiface_benchmark.csv) |
| **API Endpoints & Load** | Search `8.39 ms`, Attendance mark `32.55 ms`, `1–20` users `45.08 req/s` (`1,716` reqs, `0.0%` err) | [concurrent_load.csv](benchmark_results/datasets/concurrent_load.csv) |
| **Business Correctness (`AT-01..10`)** | `10/10` passed (`100.0%`), `0.0%` duplicate marks, `0.0%` false attendance | [app_benchmark_summary.json](benchmark_results/reports/app_benchmark_summary.json) |
| **Pending Evaluation (Phase 2)** | Multi-participant unseen `FAR/FRR/EER` & print/replay `APCER/BPCER/ACER` | [datasets/pad/metadata.csv](datasets/pad/metadata.csv) |

---

## 10. Quick Navigation to Source Code

- **Core Config & Auth:** [app/config.py](app/config.py) · [app/auth.py](app/auth.py) · [app/database.py](app/database.py) · [app/api.py](app/api.py)
- **Vision, Tracking & PAD:** [src/face_model.py](src/face_model.py) · [src/recognize.py](src/recognize.py) · [src/pad/minifasnet_onnx.py](src/pad/minifasnet_onnx.py) · [src/liveness.py](src/liveness.py) · [src/rppg.py](src/rppg.py) · [src/fusion.py](src/fusion.py)
- **Enrollment & Quality:** [src/preprocess.py](src/preprocess.py) · [src/build_db.py](src/build_db.py) · [app/add_face.py](app/add_face.py) · [app/face_quality.py](app/face_quality.py) · [app/capture_policy.py](app/capture_policy.py)
- **Tuning & Evaluation:** [scripts/evaluate_recognition_threshold.py](scripts/evaluate_recognition_threshold.py) · [scripts/evaluate_pad.py](scripts/evaluate_pad.py) · [src/tune_native_camera.py](src/tune_native_camera.py) · [PERFORMANCE_MATRIX.md](PERFORMANCE_MATRIX.md)
- **Frontend SPA:** [frontend/package.json](frontend/package.json) · [frontend/src/App.tsx](frontend/src/App.tsx) · [frontend/src/context/AppContext.tsx](frontend/src/context/AppContext.tsx)
