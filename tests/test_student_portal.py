import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database as db_mod
import services.leave_service as leave_svc
from app.api import app


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    test_db = tmp_path / "test_student_portal.db"
    monkeypatch.setattr(db_mod, "DB_PATH", str(test_db))
    monkeypatch.setattr(leave_svc, "LEAVE_ATTACHMENT_DIR", tmp_path / "leave_attachments")
    db_mod.init_db()

    today_dt = date.today()
    join_dt = today_dt - timedelta(days=5)
    d_pre_join = (join_dt - timedelta(days=2)).isoformat()
    d_present = join_dt.isoformat()
    d_late = (join_dt + timedelta(days=1)).isoformat()
    d_holiday = (join_dt + timedelta(days=2)).isoformat()
    d_absent = (join_dt + timedelta(days=3)).isoformat()
    d_event = (join_dt + timedelta(days=4)).isoformat()
    today_iso = today_dt.isoformat()

    conn = db_mod.get_connection()
    cur = conn.cursor()

    # Classes (Branches/Sections, NOT subjects)
    cur.execute("INSERT INTO classes (class_name) VALUES (?)", ("CSE",))
    cse_id = cur.lastrowid
    cur.execute("INSERT INTO classes (class_name) VALUES (?)", ("IT",))
    it_id = cur.lastrowid
    cur.execute("INSERT INTO classes (class_name) VALUES (?)", ("ECE",))
    ece_id = cur.lastrowid

    # Students with joining_date
    cur.execute(
        "INSERT INTO students (mssv, full_name, db_key, joining_date) VALUES (?, ?, ?, ?)",
        ("12311087", "Kuldeep Singh", "Kuldeep_Singh", join_dt.isoformat()),
    )
    kuldeep_id = cur.lastrowid
    cur.execute(
        "INSERT INTO students (mssv, full_name, db_key, joining_date) VALUES (?, ?, ?, ?)",
        ("12311088", "Other Student", "Other_Student", join_dt.isoformat()),
    )
    other_id = cur.lastrowid

    # Enrollments
    cur.execute("INSERT INTO class_students (class_id, student_id) VALUES (?, ?)", (cse_id, kuldeep_id))
    cur.execute("INSERT INTO class_students (class_id, student_id) VALUES (?, ?)", (it_id, other_id))

    # Teacher-defined subjects inside CSE and IT
    now_iso = today_dt.isoformat() + "T09:00:00"
    cur.execute(
        "INSERT INTO subjects (class_id, subject_name, subject_code, teacher_name, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (cse_id, "Data Structures", "CS201", "Prof. Verma", "teacher", now_iso),
    )
    dsa_id = cur.lastrowid
    cur.execute(
        "INSERT INTO subjects (class_id, subject_name, subject_code, teacher_name, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (cse_id, "Database Systems", "CS204", "Prof. Rao", "teacher", now_iso),
    )
    dbms_id = cur.lastrowid
    cur.execute(
        "INSERT INTO subjects (class_id, subject_name, subject_code, teacher_name, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (it_id, "Cloud Computing", "IT301", "Prof. Nair", "teacher", now_iso),
    )
    cloud_id = cur.lastrowid

    # Assign seeded 'teacher' account explicitly to CSE subjects (DSA & DBMS)
    t_row = cur.execute("SELECT id FROM users WHERE username = 'teacher'").fetchone()
    if t_row:
        t_uid = int(t_row[0])
        for sid_assign in (dsa_id, dbms_id):
            cur.execute(
                """
                INSERT INTO faculty_assignments (teacher_user_id, class_id, subject_id, academic_year, is_active, assigned_by, created_at)
                VALUES (?, ?, ?, '2026-27', 1, 'admin', ?)
                """,
                (t_uid, cse_id, sid_assign, now_iso),
            )

    # Held sessions in Data Structures:
    # - 1 session BEFORE joining_date (must NOT count against Kuldeep!)
    # - d_present (PRESENT), d_late (LATE), d_holiday (HOLIDAY -> excused!), d_absent (ABSENT)
    for d in [d_pre_join, d_present, d_late, d_holiday, d_absent]:
        cur.execute(
            "INSERT INTO attendance_sessions (class_id, subject_id, session_date, session_name) VALUES (?, ?, ?, ?)",
            (cse_id, dsa_id, d, "Default"),
        )

    # Multi-subject on same day: Database Systems ALSO held on d_present (Kuldeep PRESENT)
    cur.execute(
        "INSERT INTO attendance_sessions (class_id, subject_id, session_date, session_name) VALUES (?, ?, ?, ?)",
        (cse_id, dbms_id, d_present, "Default"),
    )

    # Attendance marks for Kuldeep
    cur.execute(
        """
        INSERT INTO attendance (student_db_key, class_id, subject_id, date, timestamp, confidence, status, student_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("Kuldeep_Singh", cse_id, dsa_id, d_present, f"{d_present}T08:02:11", 0.91, "PRESENT", kuldeep_id),
    )
    cur.execute(
        """
        INSERT INTO attendance (student_db_key, class_id, subject_id, date, timestamp, confidence, status, student_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("Kuldeep_Singh", cse_id, dbms_id, d_present, f"{d_present}T10:05:00", 0.92, "PRESENT", kuldeep_id),
    )
    cur.execute(
        """
        INSERT INTO attendance (student_db_key, class_id, subject_id, date, timestamp, confidence, status, student_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("Kuldeep_Singh", cse_id, dsa_id, d_late, f"{d_late}T08:19:45", 0.87, "LATE", kuldeep_id),
    )

    # Other student attendance (must never leak to Kuldeep)
    cur.execute(
        """
        INSERT INTO attendance (student_db_key, class_id, subject_id, date, timestamp, confidence, status, student_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("Other_Student", it_id, cloud_id, d_present, f"{d_present}T09:05:00", 0.93, "PRESENT", other_id),
    )

    # Holiday & Event created by teacher/admin
    cur.execute(
        "INSERT INTO calendar_events (event_date, title, event_type, class_id, description, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (d_holiday, "Institute Foundation Holiday", "HOLIDAY", None, "Closed campus-wide", "teacher", now_iso),
    )
    cur.execute(
        "INSERT INTO calendar_events (event_date, title, event_type, class_id, description, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (d_event, "Annual Tech Fest", "EVENT", cse_id, "CSE symposium", "teacher", now_iso),
    )

    conn.commit()
    conn.close()

    return {
        "client": TestClient(app),
        "cse_id": cse_id,
        "it_id": it_id,
        "ece_id": ece_id,
        "dsa_id": dsa_id,
        "dbms_id": dbms_id,
        "cloud_id": cloud_id,
        "kuldeep_id": kuldeep_id,
        "dates": {
            "pre_join": d_pre_join,
            "joining": join_dt.isoformat(),
            "present": d_present,
            "late": d_late,
            "holiday": d_holiday,
            "absent": d_absent,
            "event": d_event,
            "today": today_iso,
        },
    }


def _login_student(client: TestClient, username: str = "12311087", password: str = "12311087") -> dict:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _login_teacher(client: TestClient) -> dict:
    resp = client.post("/api/auth/login", json={"username": "teacher", "password": "teacher123"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_student_auto_provision_and_login(isolated_env):
    client = isolated_env["client"]

    bad = client.post("/api/auth/login", json={"username": "12311087", "password": "wrong"})
    assert bad.status_code == 401

    data = _login_student(client)
    assert data["user"]["role"] == "student"
    assert data["user"]["mssv"] == "12311087"
    assert data["user"]["full_name"] == "Kuldeep Singh"
    assert data["user"]["student_id"] == isolated_env["kuldeep_id"]
    assert set(data["permissions"]) == {"student.self_view", "leave.apply", "dispute.submit", "face.self_enroll"}


def test_subjects_joining_date_holidays_and_calendar(isolated_env):
    client = isolated_env["client"]
    auth = _login_student(client)
    headers = {"Authorization": f"Bearer {auth['token']}"}
    dates = isolated_env["dates"]

    resp = client.get("/api/student/me/attendance", headers=headers)
    assert resp.status_code == 200, resp.text
    payload = resp.json()

    # Privacy guarantee: another student's identity must never appear
    serialized = json.dumps(payload)
    assert "Other Student" not in serialized
    assert "Other_Student" not in serialized
    assert "12311088" not in serialized
    assert "Cloud Computing" not in serialized

    # Class (CSE) is NOT treated as a subject — subjects are only teacher-defined ones
    subject_names = {s["subject_name"] for s in payload["subjects"]}
    assert subject_names == {"Data Structures", "Database Systems"}
    assert "CSE" not in subject_names

    by_subject = {s["subject_name"]: s for s in payload["subjects"]}
    # Data Structures: pre_join ignored + holiday ignored => 3 counted sessions (PRESENT, LATE, ABSENT)
    assert by_subject["Data Structures"]["total_sessions"] == 3
    assert by_subject["Data Structures"]["present"] == 1
    assert by_subject["Data Structures"]["late"] == 1
    assert by_subject["Data Structures"]["absent"] == 1
    assert by_subject["Data Structures"]["percentage"] == 66.7

    # Database Systems: same-day second subject (d_present -> PRESENT) works cleanly!
    assert by_subject["Database Systems"]["total_sessions"] == 1
    assert by_subject["Database Systems"]["present"] == 1
    assert by_subject["Database Systems"]["percentage"] == 100.0

    # Overall: 4 counted sessions, 3 attended (2 PRESENT + 1 LATE), 1 ABSENT => 75.0%
    assert payload["overall"] == {
        "total_sessions": 4,
        "present": 2,
        "late": 1,
        "absent": 1,
        "attended": 3,
        "percentage": 75.0,
    }

    # Calendar must run continuously from joining_date till today (6 days inclusive)
    cal = payload["calendar"]
    assert cal["start_date"] == dates["joining"]
    assert cal["end_date"] == dates["today"]
    day_map = {d["date"]: d for d in cal["days"]}
    assert dates["pre_join"] not in day_map
    assert len(cal["days"]) == 6
    assert day_map[dates["present"]]["day_status"] == "PRESENT"
    assert len(day_map[dates["present"]]["entries"]) == 2
    assert day_map[dates["late"]]["day_status"] == "LATE"
    assert day_map[dates["holiday"]]["day_status"] == "HOLIDAY"
    assert day_map[dates["holiday"]]["events"][0]["title"] == "Institute Foundation Holiday"
    assert day_map[dates["absent"]]["day_status"] == "ABSENT"
    assert day_map[dates["event"]]["day_status"] == "EVENT"
    assert day_map[dates["today"]]["day_status"] in {"WEEKEND", "NO_SESSION"}

    # Subject filter & invalid filters
    sub_resp = client.get(
        f"/api/student/me/attendance?subject_id={isolated_env['dsa_id']}",
        headers=headers,
    )
    assert sub_resp.status_code == 200
    assert [s["subject_name"] for s in sub_resp.json()["subjects"]] == ["Data Structures"]
    assert len(sub_resp.json()["enrolled_subjects"]) == 2

    # Unenrolled subject or class must return 403
    assert client.get(f"/api/student/me/attendance?subject_id={isolated_env['cloud_id']}", headers=headers).status_code == 403
    assert client.get(f"/api/student/me/attendance?class_id={isolated_env['it_id']}", headers=headers).status_code == 403
    assert client.get("/api/student/me/attendance?start_date=2026-12-10&end_date=2026-12-01", headers=headers).status_code == 400


def test_admin_manages_subjects_holidays_and_teacher_joining_date(isolated_env):
    client = isolated_env["client"]
    teacher_auth = _login_teacher(client)
    t_headers = {"Authorization": f"Bearer {teacher_auth['token']}"}
    admin_auth = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()
    a_headers = {"Authorization": f"Bearer {admin_auth['token']}"}

    # Teacher cannot independently create institutional subjects or calendar holidays (403)
    assert client.post(
        f"/api/classes/{isolated_env['cse_id']}/subjects",
        json={"subject_name": "Operating Systems", "subject_code": "CS301", "teacher_name": "Prof. Mehta"},
        headers=t_headers,
    ).status_code == 403
    assert client.post(
        "/api/calendar/events",
        json={"event_date": isolated_env["dates"]["today"], "title": "Study Holiday", "event_type": "HOLIDAY", "class_id": isolated_env["cse_id"]},
        headers=t_headers,
    ).status_code == 403

    # Admin creates a new subject in CSE and a holiday
    create_sub = client.post(
        f"/api/classes/{isolated_env['cse_id']}/subjects",
        json={"subject_name": "Operating Systems", "subject_code": "CS301", "teacher_name": "Prof. Mehta"},
        headers=a_headers,
    )
    assert create_sub.status_code == 200, create_sub.text
    os_id = create_sub.json()["id"]

    holiday_date = isolated_env["dates"]["today"]
    create_ev = client.post(
        "/api/calendar/events",
        json={"event_date": holiday_date, "title": "Study Holiday", "event_type": "HOLIDAY", "class_id": isolated_env["cse_id"]},
        headers=a_headers,
    )
    assert create_ev.status_code == 200, create_ev.text
    ev_id = create_ev.json()["id"]

    # Teacher updates assigned student joining_date and views calendar
    new_join = (date.today() - timedelta(days=3)).isoformat()
    patch_join = client.patch(
        f"/api/students/{isolated_env['kuldeep_id']}/joining-date",
        json={"joining_date": new_join},
        headers=t_headers,
    )
    assert patch_join.status_code == 200
    assert patch_join.json()["joining_date"] == new_join

    # Staff inspects student calendar after updating joining_date
    cal_resp = client.get(
        f"/api/staff/students/{isolated_env['kuldeep_id']}/calendar?class_id={isolated_env['cse_id']}",
        headers=t_headers,
    )
    assert cal_resp.status_code == 200
    assert cal_resp.json()["student"]["joining_date"] == new_join
    assert len(cal_resp.json()["calendar"]["days"]) == 4  # new_join through today inclusive

    # Clean up event and subject via Admin
    assert client.delete(f"/api/calendar/events/{ev_id}", headers=a_headers).status_code == 200
    assert client.delete(f"/api/subjects/{os_id}", headers=a_headers).status_code == 200


def test_student_cannot_access_staff_endpoints(isolated_env):
    client = isolated_env["client"]
    auth = _login_student(client)
    headers = {"Authorization": f"Bearer {auth['token']}"}

    staff_routes = [
        ("GET", "/api/classes"),
        ("GET", f"/api/classes/{isolated_env['cse_id']}/summary"),
        ("GET", f"/api/classes/{isolated_env['cse_id']}/roster"),
        ("GET", f"/api/classes/{isolated_env['cse_id']}/subjects"),
        ("GET", "/api/subjects"),
        ("GET", "/api/calendar/events"),
        ("GET", "/api/leaves"),
        ("GET", f"/api/staff/students/{isolated_env['kuldeep_id']}/calendar"),
        ("GET", "/api/roster/template.csv"),
        ("GET", "/api/students"),
        ("GET", f"/api/classes/{isolated_env['cse_id']}/camera/preflight"),
        ("GET", f"/api/classes/{isolated_env['cse_id']}/attendance/today"),
        ("GET", "/api/recognition/stats"),
        ("GET", "/api/recognition/events"),
        ("GET", "/api/audit/logs"),
        ("POST", "/api/classes"),
        ("POST", f"/api/classes/{isolated_env['cse_id']}/subjects"),
        ("POST", "/api/calendar/events"),
        ("POST", "/api/leaves/1/review"),
        ("POST", "/api/integrity/check"),
        ("PATCH", f"/api/students/{isolated_env['kuldeep_id']}/joining-date"),
    ]
    for method, path in staff_routes:
        if method == "GET":
            res = client.get(path, headers=headers)
        elif method == "PATCH":
            res = client.patch(path, json={"joining_date": "2026-12-01"}, headers=headers)
        elif path.endswith("/review"):
            res = client.post(path, json={"decision": "APPROVED"}, headers=headers)
        else:
            res = client.post(path, json={"class_name": "HACK"}, headers=headers)
        assert res.status_code == 403, f"Expected 403 for {method} {path}, got {res.status_code}"

    # Staff/teacher cannot hit student self-view endpoint
    teacher_auth = _login_teacher(client)
    t_headers = {"Authorization": f"Bearer {teacher_auth['token']}"}
    assert client.get("/api/student/me/attendance", headers=t_headers).status_code == 403


def test_student_change_password(isolated_env):
    client = isolated_env["client"]
    auth = _login_student(client)
    headers = {"Authorization": f"Bearer {auth['token']}"}

    bad_change = client.post(
        "/api/student/change-password",
        json={"current_password": "wrong", "new_password": "newpass123"},
        headers=headers,
    )
    assert bad_change.status_code == 400

    ok_change = client.post(
        "/api/student/change-password",
        json={"current_password": "12311087", "new_password": "newpass123"},
        headers=headers,
    )
    assert ok_change.status_code == 200

    assert client.post("/api/auth/login", json={"username": "12311087", "password": "12311087"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "12311087", "password": "newpass123"}).status_code == 200


def test_student_leave_application_inline_view_and_approval(isolated_env):
    client = isolated_env["client"]
    dates = isolated_env["dates"]

    s_auth = _login_student(client)
    s_headers = {"Authorization": f"Bearer {s_auth['token']}"}

    other_auth = _login_student(client, username="12311088", password="12311088")
    other_headers = {"Authorization": f"Bearer {other_auth['token']}"}

    t_auth = _login_teacher(client)
    t_headers = {"Authorization": f"Bearer {t_auth['token']}"}

    # Student submits leave covering the missed session date (d_absent) with attached proof PDF
    proof_bytes = b"%PDF-1.4\n%Mock Medical Proof\n%%EOF"
    submit_resp = client.post(
        "/api/student/me/leaves",
        data={
            "leave_type": "MEDICAL",
            "title": "Medical Rest",
            "reason": "High fever advised 1 day bed rest",
            "start_date": dates["absent"],
            "end_date": dates["absent"],
            "subject_id": str(isolated_env["dsa_id"]),
        },
        files={"file": ("medical_note.pdf", proof_bytes, "application/pdf")},
        headers=s_headers,
    )
    assert submit_resp.status_code == 200, submit_resp.text
    leave_id = submit_resp.json()["id"]
    assert submit_resp.json()["status"] == "PENDING"
    assert submit_resp.json()["has_attachment"] is True

    # Student sees their own leave only
    my_leaves = client.get("/api/student/me/leaves", headers=s_headers).json()["leaves"]
    assert len(my_leaves) == 1
    assert client.get("/api/student/me/leaves", headers=other_headers).json()["leaves"] == []

    # Other student cannot inspect Kuldeep's attachment (403)
    assert client.get(f"/api/leaves/{leave_id}/attachment", headers=other_headers).status_code == 403

    # Teacher lists pending leave requests and views attachment inline (Content-Disposition: inline)
    staff_list = client.get("/api/leaves?status=PENDING", headers=t_headers).json()
    assert staff_list["counts"]["PENDING"] == 1
    assert staff_list["leaves"][0]["mssv"] == "12311087"

    att_preview = client.get(f"/api/leaves/{leave_id}/attachment", headers=t_headers)
    assert att_preview.status_code == 200
    assert att_preview.headers.get("content-disposition", "").startswith("inline")
    assert att_preview.headers.get("content-type", "").startswith("application/pdf")
    assert att_preview.content == proof_bytes

    # Teacher approves the leave
    approve_resp = client.post(
        f"/api/leaves/{leave_id}/review",
        json={"decision": "APPROVED", "reviewer_note": "Approved based on medical certificate"},
        headers=t_headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "APPROVED"

    # Calendar and subject summary reflect ON_LEAVE (absent cleared for excused day)
    after_att = client.get("/api/student/me/attendance", headers=s_headers).json()
    dsa_sub = next(s for s in after_att["subjects"] if s["subject_name"] == "Data Structures")
    assert dsa_sub["absent"] == 0
    assert dsa_sub["on_leave"] == 1
    assert dsa_sub["percentage"] == 100.0
    day_map = {d["date"]: d for d in after_att["calendar"]["days"]}
    assert day_map[dates["absent"]]["day_status"] == "ON_LEAVE"
