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
def hierarchy_env(tmp_path, monkeypatch):
    test_db = tmp_path / "test_four_role.db"
    monkeypatch.setattr(db_mod, "DB_PATH", str(test_db))
    monkeypatch.setattr(leave_svc, "LEAVE_ATTACHMENT_DIR", tmp_path / "leave_attachments")
    db_mod.init_db()

    client = TestClient(app)
    admin_tok = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
    return {"client": client, "admin_hdr": admin_hdr}


def _login_hdr(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_four_role_hierarchy_scope_policies_and_workflows(hierarchy_env):
    client = hierarchy_env["client"]
    admin_hdr = hierarchy_env["admin_hdr"]

    # 1. Super Admin creates two departments & programs
    cs_dept = client.post(
        "/api/departments",
        json={"code": "CSE", "name": "Computer Science"},
        headers=admin_hdr,
    )
    assert cs_dept.status_code == 200, cs_dept.text
    cs_id = cs_dept.json()["id"]

    ec_dept = client.post(
        "/api/departments",
        json={"code": "ECE", "name": "Electronics"},
        headers=admin_hdr,
    )
    assert ec_dept.status_code == 200, ec_dept.text
    ec_id = ec_dept.json()["id"]

    prog_res = client.post(
        "/api/programs",
        json={"department_id": cs_id, "code": "BTECH-CS", "name": "B.Tech CSE", "duration_years": 4},
        headers=admin_hdr,
    )
    assert prog_res.status_code == 200, prog_res.text
    cs_prog_id = prog_res.json()["id"]

    # 2. Super Admin appoints HOD for CSE only, and HOD for both CSE + ECE
    hod_cs_res = client.post(
        "/api/admin/users",
        json={"username": "hod_cse", "password": "Password123!", "role": "hod", "department_ids": [cs_id]},
        headers=admin_hdr,
    )
    assert hod_cs_res.status_code == 200, hod_cs_res.text

    hod_multi_res = client.post(
        "/api/admin/users",
        json={"username": "hod_both", "password": "Password123!", "role": "hod", "department_ids": [cs_id, ec_id]},
        headers=admin_hdr,
    )
    assert hod_multi_res.status_code == 200, hod_multi_res.text

    hod_cs_hdr = _login_hdr(client, "hod_cse", "Password123!")
    hod_both_hdr = _login_hdr(client, "hod_both", "Password123!")

    # 3. Super Admin creates classes & subjects in both departments
    cs_cls_a = client.post(
        "/api/classes",
        json={"class_name": "CSE-A", "department_id": cs_id, "program_id": cs_prog_id, "semester": 5, "section": "A"},
        headers=hod_cs_hdr,  # HOD allowed within CS
    )
    assert cs_cls_a.status_code == 200, cs_cls_a.text
    cs_a_id = cs_cls_a.json()["id"]

    cs_cls_b = client.post(
        "/api/classes",
        json={"class_name": "CSE-B", "department_id": cs_id, "program_id": cs_prog_id, "semester": 5, "section": "B"},
        headers=hod_cs_hdr,
    )
    assert cs_cls_b.status_code == 200, cs_cls_b.text
    cs_b_id = cs_cls_b.json()["id"]

    # HOD CS CANNOT create class inside ECE -> 403
    assert client.post(
        "/api/classes",
        json={"class_name": "ECE-A", "department_id": ec_id},
        headers=hod_cs_hdr,
    ).status_code == 403

    ec_cls = client.post(
        "/api/classes",
        json={"class_name": "ECE-A", "department_id": ec_id, "semester": 3, "section": "A"},
        headers=admin_hdr,
    )
    assert ec_cls.status_code == 200
    ec_a_id = ec_cls.json()["id"]

    # HOD restrictions: cannot create departments, programs, users, or edit global policies
    assert client.post("/api/departments", json={"code": "ME", "name": "Mechanical"}, headers=hod_cs_hdr).status_code == 403
    assert client.post("/api/programs", json={"department_id": cs_id, "code": "X", "name": "X"}, headers=hod_cs_hdr).status_code == 403
    assert client.get("/api/admin/users", headers=hod_cs_hdr).status_code == 403
    assert client.put("/api/policies", json={"attendance_threshold_pct": "80"}, headers=hod_cs_hdr).status_code == 403

    # Super Admin toggles allow_hod_create_teacher=false -> HOD blocked (403) -> re-enabled -> succeeds
    assert client.put("/api/policies", json={"allow_hod_create_teacher": "false"}, headers=admin_hdr).status_code == 200
    assert client.post(
        "/api/teachers",
        json={"username": "prof_blocked", "password": "Password123!", "department_id": cs_id},
        headers=hod_cs_hdr,
    ).status_code == 403
    assert client.put("/api/policies", json={"allow_hod_create_teacher": "true"}, headers=admin_hdr).status_code == 200

    t_create = client.post(
        "/api/teachers",
        json={"username": "prof_cs", "password": "Password123!", "department_id": cs_id},
        headers=hod_cs_hdr,
    )
    assert t_create.status_code == 200, t_create.text
    prof_cs_id = t_create.json()["id"]
    prof_cs_hdr = _login_hdr(client, "prof_cs", "Password123!")

    # Subjects in CSE-A and CSE-B
    algo = client.post(
        f"/api/classes/{cs_a_id}/subjects",
        json={"subject_name": "Algorithms", "subject_code": "CS501"},
        headers=hod_cs_hdr,
    ).json()
    netw = client.post(
        f"/api/classes/{cs_b_id}/subjects",
        json={"subject_name": "Networks", "subject_code": "CS502"},
        headers=hod_cs_hdr,
    ).json()

    # Teacher restriction: cannot create subjects, classes, or view HOD dashboard
    assert client.post(f"/api/classes/{cs_a_id}/subjects", json={"subject_name": "Illegal"}, headers=prof_cs_hdr).status_code == 403
    assert client.get("/api/hod/dashboard", headers=prof_cs_hdr).status_code == 403
    assert client.get("/api/audit/logs", headers=prof_cs_hdr).status_code == 403

    # Assign prof_cs ONLY to CSE-A + Algorithms
    asg = client.post(
        "/api/assignments",
        json={"teacher_user_id": prof_cs_id, "class_id": cs_a_id, "subject_id": algo["id"], "academic_year": "2026-27"},
        headers=hod_cs_hdr,
    )
    assert asg.status_code == 200, asg.text

    # prof_cs sees only CSE-A and Algorithms, blocked from CSE-B and ECE-A (403)
    prof_classes = [c["id"] for c in client.get("/api/classes", headers=prof_cs_hdr).json()["classes"]]
    assert prof_classes == [cs_a_id]
    assert client.get(f"/api/classes/{cs_b_id}/roster", headers=prof_cs_hdr).status_code == 403
    assert client.get(f"/api/classes/{ec_a_id}/roster", headers=prof_cs_hdr).status_code == 403

    # Multi-dept HOD sees CSE & ECE, single-dept HOD sees CSE only
    assert set(d["id"] for d in client.get("/api/departments", headers=hod_cs_hdr).json()["departments"]) == {cs_id}
    assert set(d["id"] for d in client.get("/api/departments", headers=hod_both_hdr).json()["departments"]) == {cs_id, ec_id}
    assert client.get(f"/api/classes/{ec_a_id}/roster", headers=hod_cs_hdr).status_code == 403

    # Same-day Faculty Substitution temporarily grants prof_cs access to CSE-B / Networks
    today_iso = date.today().isoformat()
    sub_res = client.post(
        "/api/substitutions",
        json={"class_id": cs_b_id, "subject_id": netw["id"], "substitute_teacher_id": prof_cs_id, "sub_date": today_iso, "reason": "Medical cover"},
        headers=hod_cs_hdr,
    )
    assert sub_res.status_code == 200, sub_res.text
    assert client.get(f"/api/classes/{cs_b_id}/roster", headers=prof_cs_hdr).status_code == 200

    # Enroll student in CSE-A
    join_dt = (date.today() - timedelta(days=2)).isoformat()
    st_res = client.post(
        f"/api/classes/{cs_a_id}/roster/add-student",
        json={"mssv": "CS202601", "full_name": "Riya Sharma", "joining_date": join_dt},
        headers=prof_cs_hdr,
    )
    assert st_res.status_code == 200, st_res.text
    riya_id = st_res.json()["id"]
    riya_hdr = _login_hdr(client, "CS202601", "CS202601")

    # Timetable & Notice flow
    assert client.post(
        "/api/timetable",
        json={"class_id": cs_a_id, "subject_id": algo["id"], "day_of_week": 0, "start_time": "09:00", "end_time": "10:00", "teacher_user_id": prof_cs_id, "room": "C-101"},
        headers=hod_cs_hdr,
    ).status_code == 200
    assert len(client.get("/api/timetable", headers=riya_hdr).json()["slots"]) == 1

    assert client.post(
        "/api/notices",
        json={"title": "Midterm Briefing", "body": "Lab 2 at 11 AM", "target_role": "STUDENT", "department_id": cs_id, "priority": "IMPORTANT"},
        headers=hod_cs_hdr,
    ).status_code == 200
    assert len(client.get("/api/notices", headers=riya_hdr).json()["notices"]) == 1

    # Session Lock prevents teacher direct manual override -> Correction workflow updates record
    session_date = (date.today() - timedelta(days=1)).isoformat()
    assert client.post(
        f"/api/classes/{cs_a_id}/attendance/manual",
        json={"mssv": "CS202601", "status": "ABSENT", "date": session_date, "subject_id": algo["id"], "reason": "Initial mark"},
        headers=prof_cs_hdr,
    ).status_code == 200
    assert client.post(
        f"/api/classes/{cs_a_id}/attendance/lock",
        json={"date": session_date, "subject_id": algo["id"], "locked": True},
        headers=hod_cs_hdr,
    ).status_code == 200
    assert client.post(
        f"/api/classes/{cs_a_id}/attendance/manual",
        json={"mssv": "CS202601", "status": "PRESENT", "date": session_date, "subject_id": algo["id"], "reason": "Overwrite"},
        headers=prof_cs_hdr,
    ).status_code == 403

    # Student submits Attendance Dispute -> HOD approves -> Student becomes PRESENT!
    disp = client.post(
        "/api/student/me/disputes",
        json={"class_id": cs_a_id, "subject_id": algo["id"], "date": session_date, "requested_status": "PRESENT", "reason": "Attended class on time"},
        headers=riya_hdr,
    )
    assert disp.status_code == 200, disp.text
    disp_id = disp.json()["id"]

    rev_disp = client.post(
        f"/api/corrections/{disp_id}/review",
        json={"decision": "APPROVED", "review_note": "Verified by faculty"},
        headers=hod_cs_hdr,
    )
    assert rev_disp.status_code == 200, rev_disp.text
    assert rev_disp.json()["status"] == "APPROVED"

    att_after = client.get(f"/api/student/me/attendance?subject_id={algo['id']}", headers=riya_hdr).json()
    assert att_after["overall"]["present"] == 1
    assert att_after["overall"]["percentage"] == 100.0

    # Leave Escalation workflow (Student submits -> Teacher escalates -> Admin filters escalated_only & approves)
    lv = client.post(
        "/api/student/me/leaves",
        data={
            "leave_type": "OD",
            "title": "National Hackathon",
            "reason": "Representing college",
            "start_date": today_iso,
            "end_date": today_iso,
            "class_id": str(cs_a_id),
            "subject_id": str(algo["id"]),
        },
        headers=riya_hdr,
    )
    assert lv.status_code == 200, lv.text
    lv_id = lv.json()["id"]

    assert client.post(
        f"/api/leaves/{lv_id}/escalate",
        json={"escalation_note": "Outstation competition needs Dean/Admin sign-off"},
        headers=prof_cs_hdr,
    ).status_code == 200
    esc_list = client.get("/api/leaves?escalated_only=true", headers=admin_hdr).json()["leaves"]
    assert len(esc_list) == 1 and esc_list[0]["id"] == lv_id

    # HOD Dashboard + Scoped Audit History + Section Transfer
    hod_dash = client.get("/api/hod/dashboard", headers=hod_cs_hdr).json()
    assert hod_dash["totals"]["classes"] == 2
    assert len(client.get("/api/audit/logs", headers=hod_cs_hdr).json()["rows"]) >= 1

    # HOD blocked transferring student into EC-A (403), allowed into CSE-B (200)
    assert client.post(
        f"/api/students/{riya_id}/transfer",
        json={"from_class_id": cs_a_id, "to_class_id": ec_a_id, "remove_from_old": True},
        headers=hod_cs_hdr,
    ).status_code == 403
    assert client.post(
        f"/api/students/{riya_id}/transfer",
        json={"from_class_id": cs_a_id, "to_class_id": cs_b_id, "remove_from_old": True},
        headers=hod_cs_hdr,
    ).status_code == 200


def test_operational_restrictions_time_window_search_and_two_place_rejection(hierarchy_env):
    client = hierarchy_env["client"]
    admin_hdr = hierarchy_env["admin_hdr"]
    teacher_hdr = _login_hdr(client, "teacher", "teacher123")

    # Setup CS department, two classes (CSE-A & CSE-B), subject, and assign teacher
    dept_id = client.post("/api/departments", json={"code": "CS2", "name": "CS Two"}, headers=admin_hdr).json()["id"]
    c1 = client.post("/api/classes", json={"class_name": "CS2-A", "department_id": dept_id}, headers=admin_hdr).json()["id"]
    c2 = client.post("/api/classes", json={"class_name": "CS2-B", "department_id": dept_id}, headers=admin_hdr).json()["id"]
    c3 = client.post("/api/classes", json={"class_name": "OTHER-C", "department_id": dept_id}, headers=admin_hdr).json()["id"]

    s1 = client.post(f"/api/classes/{c1}/subjects", json={"subject_name": "ML"}, headers=admin_hdr).json()["id"]
    s2 = client.post(f"/api/classes/{c2}/subjects", json={"subject_name": "AI"}, headers=admin_hdr).json()["id"]

    t_uid = next(u["id"] for u in client.get("/api/admin/users?role=teacher", headers=admin_hdr).json()["users"] if u["username"] == "teacher")
    assert client.post("/api/assignments", json={"teacher_user_id": t_uid, "class_id": c1, "subject_id": s1}, headers=admin_hdr).status_code == 200
    assert client.post("/api/assignments", json={"teacher_user_id": t_uid, "class_id": c2, "subject_id": s2}, headers=admin_hdr).status_code == 200

    # Enroll same student roll in two classes (dual enrollment), plus another in unassigned OTHER-C
    today_iso = date.today().isoformat()
    st_res = client.post(
        f"/api/classes/{c1}/roster/add-student",
        json={"mssv": "99001122", "full_name": "Dual Enrolled Student", "joining_date": today_iso},
        headers=teacher_hdr,
    )
    assert st_res.status_code == 200
    assert client.post(
        f"/api/classes/{c2}/roster/add-student",
        json={"mssv": "99001122", "full_name": "Dual Enrolled Student", "joining_date": today_iso},
        headers=teacher_hdr,
    ).status_code == 200
    assert client.post(
        f"/api/classes/{c3}/roster/add-student",
        json={"mssv": "99009999", "full_name": "Unassigned Class Student", "joining_date": today_iso},
        headers=admin_hdr,
    ).status_code == 200

    # Admin blocked from classroom face enrollment & running live camera (403)
    assert client.post("/api/faces/enroll/finalize", json={"person_key": "X"}, headers=admin_hdr).status_code == 403
    assert client.post(f"/api/classes/{c1}/camera/start", json={}, headers=admin_hdr).status_code == 403
    assert client.post(f"/api/classes/{c1}/camera/frame", json={"image_base64": ""}, headers=admin_hdr).status_code == 403

    # Fast Roll No. search finds assigned student & excludes unassigned class student
    found = client.get("/api/students/search?q=9900", headers=teacher_hdr).json()["students"]
    found_mssvs = {f["mssv"] for f in found}
    assert "99001122" in found_mssvs
    assert "99009999" not in found_mssvs

    # Simultaneous two-place attendance conflict -> direct rejection!
    assert client.post(
        f"/api/classes/{c1}/attendance/manual",
        json={"mssv": "99001122", "status": "PRESENT", "date": today_iso, "subject_id": s1},
        headers=teacher_hdr,
    ).status_code == 200
    conflict_mark = client.post(
        f"/api/classes/{c2}/attendance/manual",
        json={"mssv": "99001122", "status": "PRESENT", "date": today_iso, "subject_id": s2},
        headers=teacher_hdr,
    )
    assert conflict_mark.status_code == 403
    assert "two places simultaneously" in conflict_mark.json()["detail"].lower()

    # Low-level log_attendance also directly rejects cross-class within conflict window
    ok_log, log_status = db_mod.log_attendance("99001122", c2, 0.91, subject_id=s2)
    assert ok_log is False
    assert log_status == "REJECT_DUPLICATE_LOCATION"

    # Closed attendance time window rejects live camera & today's manual attendance
    from datetime import datetime as _dt
    closed_time = "02:00" if _dt.now().hour != 2 else "03:00"
    assert client.put(
        "/api/policies",
        json={
            "enforce_attendance_window": "true",
            "attendance_window_start": closed_time,
            "attendance_window_end": closed_time,
        },
        headers=admin_hdr,
    ).status_code == 200

    win = client.get(f"/api/classes/{c1}/attendance/window-status", headers=teacher_hdr).json()
    assert win["open"] is False
    assert client.post(
        f"/api/classes/{c1}/attendance/manual",
        json={"mssv": "99001122", "status": "PRESENT", "date": today_iso, "subject_id": s1},
        headers=teacher_hdr,
    ).status_code == 403
    assert client.post(
        f"/api/classes/{c1}/camera/frame",
        json={"image_base64": "invalid"},
        headers=teacher_hdr,
    ).status_code == 403


def test_duplicate_face_biometric_direct_rejection_and_student_self_enroll(tmp_path, monkeypatch):
    import numpy as np
    import app.add_face as add_face_mod
    import app.api as api_mod
    from types import SimpleNamespace

    test_db = tmp_path / "test_dup_face.db"
    monkeypatch.setattr(db_mod, "DB_PATH", str(test_db))
    monkeypatch.setattr(leave_svc, "LEAVE_ATTACHMENT_DIR", tmp_path / "leave_attachments")
    db_mod.init_db()

    conn = db_mod.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO classes (class_name) VALUES ('CSE')")
    cid = cur.lastrowid
    today_iso = date.today().isoformat()
    cur.execute(
        "INSERT INTO students (mssv, full_name, db_key, joining_date) VALUES (?, ?, ?, ?)",
        ("ST001", "Existing Student", "ST001_Existing", today_iso),
    )
    st1 = cur.lastrowid
    cur.execute(
        "INSERT INTO students (mssv, full_name, db_key, joining_date) VALUES (?, ?, ?, ?)",
        ("ST002", "Self Enroller", None, today_iso),
    )
    st2 = cur.lastrowid
    cur.execute("INSERT INTO class_students (class_id, student_id) VALUES (?, ?)", (cid, st1))
    cur.execute("INSERT INTO class_students (class_id, student_id) VALUES (?, ?)", (cid, st2))
    conn.commit()
    conn.close()

    # Stage fake embeddings DB containing ST001_Existing with unit vector e0
    vec1 = np.zeros(512, dtype=np.float32)
    vec1[0] = 1.0
    vec2 = np.zeros(512, dtype=np.float32)
    vec2[1] = 1.0

    fake_db = {"ST001_Existing": vec1}
    monkeypatch.setattr(add_face_mod, "DB_PATH", str(tmp_path / "db.pkl"))
    monkeypatch.setattr(add_face_mod, "load_embeddings", lambda **kwargs: dict(fake_db))
    monkeypatch.setattr(add_face_mod, "save_embeddings_safely", lambda db_obj, **kwargs: (fake_db.update(db_obj) or {"ok": True}))
    monkeypatch.setattr(api_mod, "get_existing_count", lambda key: 8)
    monkeypatch.setattr(api_mod, "clear_person_data", lambda key: None)

    # Mock pipeline output: first return duplicate vec1 -> REJECT 409, then distinct vec2 -> ACCEPT 200
    monkeypatch.setattr(add_face_mod, "preprocess_person", lambda pk, min_index=None: 8)
    state = {"vec": vec1}
    monkeypatch.setattr(add_face_mod, "_compute_batch_embedding", lambda pk, min_index=None: state["vec"])
    import src.recognize as rec_mod
    monkeypatch.setattr(rec_mod, "reload_db", lambda: None)
    monkeypatch.setattr(rec_mod, "reset_trackers", lambda: None)

    client = TestClient(app)
    s2_hdr = _login_hdr(client, "ST002", "ST002")

    st_info = client.get("/api/student/me/face-enroll/status", headers=s2_hdr)
    assert st_info.status_code == 200
    assert st_info.json()["person_key"] == "ST002_Self_Enroller"

    # Attempt 1: ST002 presents face matching ST001 -> Direct 409 rejection!
    dup_resp = client.post("/api/student/me/face-enroll/finalize", headers=s2_hdr)
    assert dup_resp.status_code == 409
    assert "direct rejection" in dup_resp.json()["detail"].lower()

    # Attempt 2: ST002 presents unique face vec2 -> Enrolls successfully and updates db_key
    state["vec"] = vec2
    ok_resp = client.post("/api/student/me/face-enroll/finalize", headers=s2_hdr)
    assert ok_resp.status_code == 200, ok_resp.text
    assert ok_resp.json()["ok"] is True

    after_st = client.get("/api/student/me/face-enroll/status", headers=s2_hdr).json()
    assert after_st["face_enrolled"] is True

