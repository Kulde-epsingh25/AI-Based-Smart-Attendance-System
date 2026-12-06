# Role-Based User Guide

A practical manual explaining how each of the four roles (**Super Admin**, **Sub-Admin / HOD**, **Teacher**, **Student**) uses the AI-Based Smart Attendance System at `http://localhost:5173`.

---

## Quick Login Summary

| Role | Landing Page | Who Creates It | Access Scope |
| :--- | :--- | :--- | :--- |
| **Super Admin (`admin`)** | `/dashboard` | Seeded (`admin` / `admin123`) | Entire institution across all departments |
| **Sub-Admin / HOD (`hod`)** | `/hod` | Created by Super Admin (`Settings -> Users & Roles`) | Assigned department(s) only |
| **Teacher (`teacher`)** | `/dashboard` | Created by Super Admin or HOD (if policy allows) | Assigned classes/subjects + active same-day substitutions |
| **Student (`student`)** | `/student` | Auto-provisioned on first login (`Roll No.` / `Roll No.`) | Strictly personal attendance, leaves, disputes, Face ID |

---

## 1. Super Admin Guide

**Purpose:** Set up academic structure, appoint HODs, enforce institutional attendance & security rules, and oversee escalations and audit logs.

### Daily & Setup Workflow
1. **Review Institution Health (`/dashboard`):**
   - Inspect top-level totals: Departments, Programs, HODs, Teachers, Classes, Subjects, Student Face Coverage %, Pending Leaves/Corrections, and Defaulters below the threshold.
   - Review the **Classes Breakdown** table and the **Low-Attendance Students** table (`View All` to expand, or jump to `/reports`).
2. **Create Departments, Programs, Classes & Set Policies (`/institution` -> Departments & Policy):**
   - **Departments:** Add department codes and names (e.g., `CSE`, `IT`, `ECE`) and see appointed HODs.
   - **Academic Programs:** Register degree programs under departments (`B.Tech`, `MCA`, `BCA`, duration in years).
   - **Create Class Section:** Create academic sections linked to a department, program, academic year, semester, and section letter.
   - **Institutional Attendance & Governance Policies:** Configure:
     - `Defaulter Threshold (%)` (default `75%`)
     - `Correction Window (Days)` (default `7`)
     - `HOD Can Create Teachers` / `HOD Can Create Classes` (`Allowed` / `Blocked`)
     - `Enforce Attendance Time Window` + `Start (HH:MM)` / `End (HH:MM)` (stops marking attendance outside scheduled college hours)
     - `Simultaneous Class Conflict Window (Mins)` (default `60` — prevents marking a student present in two different classes at the same time)
     - `Student Self Face Enrollment` (`Allowed` or `Teacher Only`)
   - Click **Save Global Policies** to enforce changes immediately.
3. **Create Users & Appoint HODs (`/settings` -> Users & Roles):**
   - Select Role (`HOD (Sub-Admin)`, `Teacher`, or `Super Admin`), choose the assigned Department, and create the account.
   - Search users by username or Roll No., filter by role, suspend/reactivate accounts, or reset forgotten passwords.
   - View institution-wide **Audit Logs** and run **Data Integrity Check** (`/api/integrity/check`).
4. **Handle Escalated Leaves, Corrections & CCTV Audit:**
   - Open **Leave Requests (`/leaves`)** and check **Escalated to Admin only** to approve/reject escalated requests.
   - Open **Corrections & Locks (`/corrections`)** to lock/unlock sessions or approve/reject pending attendance changes.
   - Open **CCTV & Recognition Logs (`/events`)** to audit detection confidence and PAD liveness scores.

> **Super Admin Boundaries:** Super Admin cannot manually enroll student faces or operate classroom attendance cameras directly (`403 Forbidden`), preserving separation between institutional governance and classroom execution.

---

## 2. Sub-Admin / HOD Guide

**Purpose:** Manage teachers, classes, timetables, defaulters, corrections, leaves, and notices inside the assigned department(s).

### HOD Workflow
1. **Monitor Department Command Center (`/hod`):**
   - See department totals (students, faculty, enrolled faces, pending leaves, pending corrections, defaulters `< 75%`), **Department Classes Performance**, **Faculty Workload & Completion**, and **Department Defaulter Watchlist**.
2. **Manage Department Setup & Assign Faculty (`/institution`):**
   - Add new departmental classes/sections (if allowed by policy).
   - Create departmental teacher accounts (`Create`).
   - Assign teachers to classes & subjects under **Faculty Subject Assignments** — teachers only see classes/subjects assigned here.
3. **Manage Class Roster, Subjects, Holidays & Student Transfers (`/classes`):**
   - Select a departmental class, fast-search students by Roll No. or Name, and click **Transfer** to move/promote a student to another section within your department.
   - Add/remove **Subjects** (`CS501`, etc.) and department/class **Holidays & Events**.
4. **Configure Timetable, Substitutions & Notices (`/timetable`):**
   - Add weekly lecture slots (`Day`, `Start/End Time`, `Class`, `Subject`, `Teacher`, `Room`).
   - Schedule same-day **Faculty Substitutions** so a covering teacher temporarily gains access to another teacher's class/subject for that day.
   - Publish department or student/teacher announcements (`NORMAL`, `IMPORTANT`, `URGENT`) — dispatches bell notifications automatically.
5. **Review Corrections, Student Disputes & Lock Finalized Sessions (`/corrections` & `/reports`):**
   - Lock finalized attendance sessions (`Lock Session`) so teachers cannot overwrite past records silently.
   - Approve/Reject teacher correction requests and student attendance disputes; approvals update attendance records automatically and record an audit trail.
   - Approve/reject departmental **Leave Requests (`/leaves`)** (viewing proof files inline) or click **Escalate** to forward special cases to Super Admin.
   - Inspect **Department Audit History (`/settings`)**.

> **HOD Boundaries:** HOD cannot create/delete departments or programs, cannot access unrelated departments (`403`), cannot edit global policies, and cannot access Admin user governance.

---

## 3. Teacher Guide

**Purpose:** Manage assigned class rosters, enroll student faces, conduct live attendance via Webcam or CCTV/RTSP stream, manually adjust open registers, and review assigned student leaves.

### Teacher Workflow
1. **Review Schedule & Dashboard (`/dashboard` & `/timetable`):**
   - Check assigned classes/subjects, pending leave count, personal weekly timetable, any same-day **Substitution Cover**, and announcements.
2. **Manage Roster & Enroll Student Faces (`/classes` & `/enrollment`):**
   - In `/classes`: switch to your assigned class, use **Fast Search by Roll No. or Name**, add single students (with `joining_date`) or bulk import `.csv`/`.xlsx` rosters, update joining dates inline, or click **Calendar** to inspect any student's attendance calendar.
   - In `/enrollment`: select a student using the search box (or enter manually), capture 8+ live webcam photos, and click **Complete Enrollment**.
   - **Note:** If a face closely matches another enrolled student (`>= 60%` similarity), the system **directly rejects** the enrollment (`409 Conflict`) to prevent proxy/duplicate enrollment.
3. **Take Live AI Attendance (`/live`):**
   - Check the green **Attendance Window** banner at the top (if policy closes the window outside hours, the Start button disables automatically).
   - Select your **Subject Session** and set **Late Cutoff (`Late Hour : Late Minute`)**.
   - Choose camera feed mode:
     - **Classroom Webcam:** Live browser webcam (`1280×720`) with simultaneous multi-face bounding boxes and MiniFASNet PAD anti-spoofing verdicts.
     - **CCTV / RTSP Camera:** Enter an RTSP/HTTP stream URL (or local camera index), choose latency profile (`Default`, `Smooth`, `Accurate`), and start/stop the dedicated stream runner.
4. **Daily Register, Manual Adjustments & Reports (`/reports`):**
   - In **Daily Session & Manual Correction**: fast-search by Roll No. or Name and click `P` / `L` / `A` to adjust open sessions.
   - If a student was already marked `PRESENT`/`LATE` in another class within the conflict window, manual marking is **directly rejected** (`403`).
   - If a past session is **Locked** by HOD/Admin, submit an audited request in **Correction Requests (`/corrections`)**.
   - In **Cumulative Date-Range & Defaulters**: filter date ranges, toggle **Defaulters Only**, search students, and export CSV reports.
5. **Review Student Leave Requests (`/leaves`):**
   - Filter by status or Roll No., click **View File** to preview PDF/image proof documents inline without downloading, add remarks, and click **Approve**, **Reject**, or **Escalate** to Admin.

> **Teacher Boundaries:** Teacher cannot access unassigned classes/subjects, cannot create institutional subjects or holidays, cannot modify locked sessions without HOD/Admin approval, and cannot access HOD/Admin governance pages.

---

## 4. Student Guide

**Purpose:** Track daily attendance since joining date, plan toward 75%, register Self Face ID, submit leave applications with proof documents, raise attendance disputes, and view timetables/notices.

### Student Workflow (`/student`)
1. **First-Time Login & Password Change:**
   - Sign in with your Roll No. (`mssv`) as both **Username** and **Initial Password** (for example `12311087` / `12311087`).
   - Click **Change Password** in the header anytime to set a personal password.
2. **My Attendance & Calendar:**
   - View overall percentage, subject-wise progress bars, and the **75% Planner** showing either *"Attend next N classes to reach 75%"* or *"Safe to miss up to M classes"*.
   - Filter by Subject or Date Range (`All Time`, `Last 30 Days`, `Last 7 Days`, `Today`), and inspect the **Daily Attendance Calendar** (`PRESENT`, `LATE`, `PARTIAL`, `ON_LEAVE`, `ABSENT`, `HOLIDAY`, `EVENT`).
   - Export attendance records as **CSV** or click **Print**.
3. **Self Face ID Enrollment (`Self Face ID` tab):**
   - When enabled by institutional policy, click **Start Self Camera**, look straight into the camera until **8 / 8** valid frames are captured, and click **Verify & Enroll Face ID**.
   - Your identity key is locked to your own Roll No. — attempting to enroll a face that matches another student is automatically rejected (`409 Conflict`).
4. **Leave Applications (`Leave Applications` tab):**
   - Select Leave Type (`MEDICAL`, `DUTY`, `ACADEMIC`, `PERSONAL`), optional Subject, Start/End dates, Title, Reason, and optional proof attachment (`.pdf`, `.png`, `.jpg`, `.txt`).
   - Preview your uploaded proof inline (`View File`) or click **Withdraw** on `PENDING` requests before they are reviewed.
5. **Attendance Disputes (`Attendance Disputes` tab):**
   - If you attended a class but were marked `ABSENT` (or missed by camera), select Class, Subject, Date, Claimed Status (`PRESENT` / `LATE`), write a clear reason, and submit for HOD/Teacher approval. Once approved, your attendance and calendar update automatically.
6. **My Timetable & Notices (`My Timetable` & `Notices & Holidays` tabs + Header Bell):**
   - Check your weekly class schedule, read institutional/departmental announcements, check upcoming holidays/events, and view real-time notifications in the top-right **Bell** icon.
