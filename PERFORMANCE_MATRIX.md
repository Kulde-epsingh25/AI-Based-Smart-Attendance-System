# AI-Based Smart Attendance System — Baseline Performance Matrix & Evaluation Report

**Evaluated Baseline Commit:** `b74126d` (Branch: `master`)  
**Benchmark Execution Scope:** Unmodified source tree (`app/config.py`, AI thresholds, and application logic unchanged from baseline `b74126d`)  
**Execution Mode:** CPU-only inference (`CPUExecutionProvider` via ONNX Runtime; AMD discrete GPU present in hardware but not used because no CUDA/DirectML provider is active)

---

## 1. Executive Summary

This report consolidates the end-to-end empirical benchmark executed against the **AI-Based Smart Attendance System** at commit `b74126d`. All throughput, latency, load, database, memory, and reliability measurements were collected against isolated temporary SQLite copies and test servers without modifying production data (`app/attendance.db`) or source code.

| Evaluation Domain | Key Baseline Result | Status |
|---|---|---|
| **Backend Automated Test Suite** | **167 passed**, 5 subtests passed, 0 failed (`61.30s`) | Verified |
| **Frontend Build & Static Checks** | TypeScript (`6.17s`), ESLint (`10.21s`), Vite Build (`5.68s`) — 0 errors, 0 warnings | Verified |
| **AI Cold Model Load** | `1,908.94 ms` (`buffalo_l` + `minifasnet.onnx`) | Verified |
| **Passive PAD Inference (MiniFASNetV2)** | Mean `7.14 ms` (P50 `2.62 ms`, P95 `24.02 ms`), `16/16` `LIVE` on local captures | Verified |
| **Multi-Face CPU Scaling (`1280×720`)** | `4.88 FPS` (`1` face, `205.07 ms`) → `1.25 FPS` (`15` faces, `799.88 ms`, `18.75 faces/s`) | Verified |
| **Core REST API Latency (`API-01`..`API-07`)** | `8.39 ms` (`Student Search`) to `221.45 ms` (`Login / Argon2`), 0% errors | Verified |
| **Concurrent Load (`1` to `20` users)** | Up to `45.08 req/s` (`1,716` requests total), **0.0% errors** | Verified |
| **SQLite Micro-Benchmark (`288.0 KB` DB)** | Read mean `0.079 ms`; Write mean `9.543 ms` (100 samples each) | Verified |
| **Attendance Business Logic (`AT-01`..`AT-10`)** | **10 / 10 passed (`100.0%`)**, `0.0%` duplicates, `0.0%` false attendance | Verified |
| **Unseen Open-Set FAR/FRR & Physical Spoof APCER/ACER** | Requires multi-participant & physical spoof capture set | **Dataset Pending (Phase 2)** |

> [!IMPORTANT]
> **Measured vs. Dataset-Pending Distinction:** System throughput, memory, API latency, concurrent HTTP load, SQLite timing, automated regression tests, and local 16-capture sanity checks are **directly measured** at commit `b74126d`. Open-set biometric error rates (`FAR`, `FRR`, `TAR@FAR`, `Rank-1`, `EER`) across unseen identities and `PAD` attack error rates (`APCER`, `BPCER`, `ACER`) against real printed/replay spoofs are marked **Dataset Pending (Phase 2)** until a multi-subject evaluation dataset is collected.

---

## 2. Stage 1 — Hardware, Software & Configuration Baseline

### 2.1 Host Hardware & Runtime Environment

| Component | Measured Specification |
|---|---|
| **Operating System** | Windows 11 Home Single Language (`10.0.26300`, 64-bit) |
| **Processor (CPU)** | AMD Ryzen 5 5600H with Radeon Graphics (`6` physical cores / `12` logical processors) |
| **System Memory (RAM)** | `7.34 GB` usable |
| **Installed GPUs (`Win32_VideoController`)** | AMD Radeon(TM) RX 6500M (`4,278,190,080` B VRAM) & AMD Radeon(TM) Graphics (`536,870,912` B); `nvidia-smi` unavailable |
| **Python Environment** | `.venv\Scripts\python.exe` — Python `3.11.9` (Host system Python `3.14.0`) |
| **Node.js / npm** | Node `v24.7.0` / npm `11.6.4` |
| **Core AI & Web Packages** | `onnxruntime 1.26.0`, `insightface 1.0.1`, `opencv-python 4.9.0.80`, `fastapi 0.136.3`, `pytest 9.2.0` (`onnxruntime-gpu` not installed) |
| **ONNX Execution Providers** | `['AzureExecutionProvider', 'CPUExecutionProvider']` (Active inference executed on **CPU**) |

### 2.2 Frozen AI & System Configuration (`app/config.py`)

| Configuration Key | Active Baseline Value | Purpose |
|---|---|---|
| `MODEL_NAME` | `"buffalo_l"` | InsightFace detection (`det_10g.onnx`) + recognition (`w600k_r50.onnx`) |
| `RECOGNITION_THRESHOLD` | `0.35` | Cosine distance threshold for automatic `ACCEPT` |
| `REVIEW_THRESHOLD` | `0.45` | Upper bound for `REVIEW` gray zone (`0.35`–`0.45`) |
| `CONFIDENCE_GAP` | `0.05` | Minimum cosine distance margin between top-1 and top-2 match |
| `VOTE_WINDOW` / `VOTE_RATIO` | `2` frames / `1.0` | Temporal smoothing before committing attendance |
| `SKIP_FRAMES` | `4` | Frame skip cadence during detection |
| `MATCH_DISTANCE_PX` | `150` px | Centroid tracker association distance |
| `RECOGNITION_FRAME_SCALE` | `0.4` | Downscale factor applied to `1280×720` detection input |
| `NATIVE_CAMERA_*` | `1280×720` @ `30 FPS`, `0.20s` interval | Native camera / CCTV processing target |
| `LIVENESS_ENABLED` / `PASSIVE_PAD_ENABLED` | `True` / `True` | Passive anti-spoofing gate active |
| `PAD_MODEL_PATH` | `models/pad/minifasnet.onnx` (`1,743,495` B) | MiniFASNetV2 ONNX anti-spoof classifier |
| `PAD_THRESHOLD` / `PAD_LIVE_THRESHOLD` | `0.70` / `0.70` | Minimum live score required (`PAD_SPOOF_THRESHOLD = 0.35`) |
| `PAD_VOTING_WINDOW` / `PAD_MARGIN_RATIO` | `3` frames / `2.7` | Temporal PAD window and face crop expansion ratio |
| `ACTIVE_CHALLENGE_ENABLED` / `RPPG_ENABLED` | `False` / `False` | Active challenge & rPPG disabled in default baseline |

---

## 3. Stage 2 — Repository Verification (Backend & Frontend Tests)

### 3.1 Backend Test Suite (`pytest`)
- **Command:** `.\.venv\Scripts\python.exe -m pytest -v --durations=20`
- **Log Artifact:** [backend_tests.txt](file:///d:/claude-code/Major2027/benchmark_results/logs/backend_tests.txt)
- **Measured Outcome:** **167 passed, 14 warnings, 5 subtests passed in `61.30s`** (`0` failures, `0` skipped).
- **Slowest Single Test:** `2.99s` (`tests/test_four_role_rbac.py::test_four_role_hierarchy_scope_policies_and_workflows`).

### 3.2 Frontend Verification (`frontend/`)
- **TypeScript Type Check (`npx tsc --noEmit`):** Exit `0` in `6.17s` (`0` errors).
- **ESLint Static Analysis (`npm run lint`):** Exit `0` in `10.21s` (`0` errors, `0` warnings).
- **Production Vite Bundle (`npm run build`):** Exit `0` in `5.68s` (`0` errors).

---

## 4. Stage 3 & 4 — Face Recognition & Passive Anti-Spoofing (PAD)

> [!NOTE]
> The local `data/raw/` directory currently contains `16` enrollment captures across `2` enrolled identities (`Kuldeep_Singh_12311087_000..007.jpg` and `Sahil_12311098_000..007.jpg`) backed by `data/embeddings/db.pkl` (`4,744` bytes). Evaluating against these `16` frames validates end-to-end model inference, distance calibration, margin separation, and live PAD latency; it does **not** constitute an unseen open-set biometric accuracy evaluation.

### 4.1 Local Recognition & PAD Inference Results (`16` Captures)

- **Dataset Artifact:** [recognition_local_smoke.csv](file:///d:/claude-code/Major2027/benchmark_results/datasets/recognition_local_smoke.csv)
- **Cold Load Time (`buffalo_l` + `minifasnet.onnx`):** `1,908.94 ms`
- **Acceptance Rate (Known Local Captures):** `16 / 16` (`100.0%` `ACCEPT`)
- **Cosine Distance Range (lower = closer):** `0.0154` to `0.0530` (well below `RECOGNITION_THRESHOLD = 0.35`)
- **Margin / Confidence Gap Range (`d2 - d1`):** `0.8280` to `0.8789` (well above `CONFIDENCE_GAP = 0.05`)
- **MiniFASNetV2 PAD Verdicts:** `16 / 16` `LIVE` (`0` `SPOOF`, `0` `UNKNOWN`)
- **PAD Live Score:** Mean `0.9969` (`0.9999`–`1.0000` on Subject 1; `0.9859`–`0.9982` on Subject 2)
- **PAD Inference Latency:** Mean `7.14 ms`, Median (P50) `2.62 ms`, P95 `24.02 ms`

### 4.2 Dataset-Pending Biometric & Spoof Accuracy Matrix (Phase 2)

| Metric Category | Metric | Measured Now | Target / Protocol for Phase 2 | Status |
|---|---|---|---|---|
| **Verification / Open-Set** | `TAR @ FAR <= 0.1%`, `FAR`, `FRR`, `EER` | — | >= `15` enrolled + >= `10` unseen imposter subjects across varied lighting/angles | **Dataset Pending (Phase 2)** |
| **Identification** | `Rank-1`, Unknown Rejection Rate | — | Held-out test frames separate from gallery enrollment frames | **Dataset Pending (Phase 2)** |
| **Anti-Spoofing (ISO/IEC 30107-3)** | `APCER`, `BPCER`, `ACER` | — | Printed A4 photos, phone/tablet screen replay, angled reflection spoofs | **Dataset Pending (Phase 2)** |

---

## 5. Stage 5 — Real-Time FPS & Multi-Face Throughput Scaling (CPU)

Measured over `1280×720` tiled scenes (`RECOGNITION_FRAME_SCALE = 0.4`, `15` timed frames = `3` repetitions × `5` frames per face-count tier after pipeline warmup):

| Simultaneous Faces | Trackers | Mean Latency (ms) | Std Dev (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Avg FPS | Min FPS | Throughput (faces/s) | Worker RSS (MB) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **1** | 1 | `205.07` | `27.01` | `197.26` | `248.09` | `273.26` | `4.88` | `3.58` | `4.88` | `471.14` |
| **2** | 2 | `238.44` | `17.13` | `235.43` | `261.83` | `265.33` | `4.19` | `3.76` | `8.39` | `471.61` |
| **5** | 5 | `352.82` | `15.85` | `354.88` | `370.05` | `370.34` | `2.83` | `2.70` | `14.17` | `471.66` |
| **10** | 10 | `565.65` | `16.09` | `562.77` | `594.12` | `594.20` | `1.77` | `1.68` | `17.68` | `471.79` |
| **15** | 15 | `799.88` | `20.76` | `802.10` | `816.11` | `817.48` | `1.25` | `1.22` | `18.75` | `471.83` |

- **Raw Data:** [multiface_benchmark.csv](file:///d:/claude-code/Major2027/benchmark_results/datasets/multiface_benchmark.csv)
- **Observation:** Detection scales cleanly and sub-linearly per face (`205 ms` -> `800 ms` across a `15×` face increase, rising from `4.88` to `18.75` recognized faces/sec), while worker RSS remains flat around `471–472 MB`. Because full-pipeline CPU recognition takes `~205–353 ms` for `1–5` faces (`2.83–4.88 FPS`), pairing camera capture with `SKIP_FRAMES = 4` / `NATIVE_CAMERA_RECOGNITION_INTERVAL = 0.20s` keeps video preview smooth while throttling heavy AI passes.

---

## 6. Stage 6 & 7 — Backend API, Concurrent Load, SQLite & Resource Utilization

All HTTP tests ran against an isolated temporary `uvicorn` FastAPI instance (`port 8009`) backed by a temporary copy of `attendance.db`.

### 6.1 Single-Client API Endpoint Latency (`30` iterations each)

| Test ID | Endpoint / Operation | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Errors |
|---|---|---:|---:|---:|---:|---:|
| `API-01` | Login / JWT Issue (`Argon2` verification) | `221.45` | `216.65` | `238.45` | `248.21` | `0 / 30` |
| `API-02` | Dashboard Overview | `93.18` | `88.75` | `109.00` | `111.83` | `0 / 30` |
| `API-03` | Student Search (roll/name lookup) | `8.39` | `4.68` | `24.27` | `25.53` | `0 / 30` |
| `API-04` | Attendance Retrieval | `15.47` | `8.83` | `31.52` | `32.11` | `0 / 30` |
| `API-05` | Attendance Marking (SQLite write) | `32.55` | `24.71` | `48.83` | `49.61` | `0 / 30` |
| `API-06` | Report Export | `61.54` | `56.56` | `77.93` | `79.30` | `0 / 30` |
| `API-07` | Unauthorized Request (RBAC `403` rejection) | `11.44` | `8.20` | `26.86` | `28.21` | `0 / 30` |

### 6.2 Concurrent User Load Benchmark (`~10s` sustained window per concurrency level)

| Load ID | Concurrent Users | Total Requests | Error Rate | Throughput (req/s) | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `LOAD-01` | `1` | `344` | `0.0%` | `34.22` | `29.17` | `8.87` | `102.18` | `110.60` |
| `LOAD-02` | `5` | `455` | `0.0%` | `44.96` | `110.86` | `109.20` | `211.17` | `291.36` |
| `LOAD-03` | `10` | `444` | `0.0%` | `44.11` | `226.15` | `225.68` | `385.70` | `399.36` |
| `LOAD-04` | `20` | `473` | `0.0%` | `45.08` | `434.74` | `441.40` | `533.24` | `613.88` |

- **Total Requests Served Under Load:** `1,716` requests with **0 failed responses (`0.0%` error rate)**. Throughput saturates cleanly around `~44–45 req/s` under single-worker SQLite/Uvicorn execution while maintaining zero HTTP 5xx or lock errors.

### 6.3 SQLite Micro-Latency & Process Memory Profile

- **SQLite Database Size (`attendance.db` copy):** `288.0 KB` (`100` reads / `100` writes)
  - **SQLite Read:** Mean `0.079 ms`, P95 `0.099 ms`
  - **SQLite Write:** Mean `9.543 ms`, P95 `9.963 ms`
- **Memory Footprint (`GetProcessMemoryInfo` / `Get-Process`):**
  - AI Benchmark Worker Process: Idle `78.34 MB` → Models Loaded `305.65 MB` → Multi-Face Steady `~471.6 MB` → **Peak RAM `637.33 MB`**
  - Live FastAPI Server Process (`uvicorn app.api:app`): Steady Working Set `52.86 MB`, Peak Working Set `688.25 MB`, Cumulative CPU `258.81 s`
  - Vite Frontend Worker Processes: `31.4`–`41.21 MB` RSS (`171.35 MB` peak)
  - **VRAM / GPU Utilization:** `0%` (`ONNX Runtime` running strictly on CPU via `CPUExecutionProvider`)

---

## 7. Stage 8 — Attendance Logic Correctness & Integrity (`AT-01`..`AT-10`)

Evaluated across `10` automated integrity checks in an isolated test context (`app_benchmark_summary.json`):

| Check Range | Scenario Coverage | Measured Result |
|---|---|---|
| `AT-01` .. `AT-10` | Same-day idempotency / duplicate-mark suppression, cross-class conflict rejection, strict RBAC role enforcement (Super Admin / HOD / Teacher / Student scoping), attendance window / lock validation, unknown-face rejection, and report/summary consistency | **`10 / 10` Passed (`100.0%`)** |
| Duplicate Attendance Rate | Repeated identical student-session submissions | **`0.0%`** |
| False Attendance Rate | Unauthorized / unverified / blocked submissions committed | **`0.0%`** |

---

## 8. Visual Performance Summary & Consolidated Artifacts

All raw datasets, consolidated matrix tables, and publication-ready charts are stored under `benchmark_results/`:

- **Visual Graphs (PNG & PDF):** [performance_graphs.png](file:///d:/claude-code/Major2027/benchmark_results/reports/performance_graphs.png) | [performance_graphs.pdf](file:///d:/claude-code/Major2027/benchmark_results/reports/performance_graphs.pdf)
- **Consolidated Matrix CSV:** [performance_matrix.csv](file:///d:/claude-code/Major2027/benchmark_results/reports/performance_matrix.csv)
- **Raw Machine Summaries:** [ai_benchmark_summary.json](file:///d:/claude-code/Major2027/benchmark_results/reports/ai_benchmark_summary.json) | [app_benchmark_summary.json](file:///d:/claude-code/Major2027/benchmark_results/reports/app_benchmark_summary.json)
- **Per-Sample CSV Datasets:** [recognition_local_smoke.csv](file:///d:/claude-code/Major2027/benchmark_results/datasets/recognition_local_smoke.csv) | [multiface_benchmark.csv](file:///d:/claude-code/Major2027/benchmark_results/datasets/multiface_benchmark.csv) | [api_endpoints.csv](file:///d:/claude-code/Major2027/benchmark_results/datasets/api_endpoints.csv) | [concurrent_load.csv](file:///d:/claude-code/Major2027/benchmark_results/datasets/concurrent_load.csv)
- **Verification Logs:** [backend_tests.txt](file:///d:/claude-code/Major2027/benchmark_results/logs/backend_tests.txt) | [commit.txt](file:///d:/claude-code/Major2027/benchmark_results/logs/commit.txt)

---

## 9. Limitations & Phase 2 Recommendations

1. **Unseen Multi-Subject & Spoof Dataset Collection (Phase 2):**
   - Collect held-out test captures across at least `15–20` enrolled students and `10+` unenrolled imposters under varied lighting/angles to compute true open-set `FAR`, `FRR`, `Rank-1`, and `EER`.
   - Record physical presentation attacks (printed color photos, mobile screen replay, and backlit phone replays) alongside live captures to compute ISO/IEC 30107-3 `APCER`, `BPCER`, and `ACER`.
2. **Optional GPU Acceleration (AMD DirectML):**
   - The test laptop carries an **AMD Radeon RX 6500M (`4 GB`)**, which remained idle because only `CPUExecutionProvider` was installed (`onnxruntime`). Installing `onnxruntime-directml` in a separate post-baseline experiment can be benchmarked directly against this CPU baseline (`205 ms` for `1` face / `800 ms` for `15` faces) to quantify hardware speedup without changing recognition thresholds.
3. **Authentication Hashing Under Burst Logins:**
   - `API-01` (`Login`) averages `221.45 ms` because Argon2 password hashing is intentionally CPU-bound, whereas all authenticated read/search routes respond in `8.39–93.18 ms`. Multi-user deployments should keep `POST /auth/login` rate-limited and avoid repeated re-authentication in client scripts.
