import base64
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
def role_env(tmp_path, monkeypatch):
    test_db = tmp_path / "test_roles_usecases.db"
    monkeypatch.setattr(db_mod, "DB_PATH", str(test_db))
    monkeypatch.setattr(leave_svc, "LEAVE_ATTACHMENT_DIR", tmp_path / "leave_attachments")
    db_mod.init_db()

    conn = db_mod.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO classes (class_name) VALUES (?)", ("CSE",))
    cse_id = cur.lastrowid

    join_date = (date.today() - timedelta(days=3)).isoformat()
    cur.execute(
        "INSERT INTO students (mssv, full_name, db_key, joining_date) VALUES (?, ?, ?, ?)",
        ("12311087", "Kuldeep Singh", "Kuldeep_Singh", join_date),
    )
    kuldeep_id = cur.lastrowid
    cur.execute("INSERT INTO class_students (class_id, student_id) VALUES (?, ?)", (cse_id, kuldeep_id))

    now_iso = date.today().isoformat() + "T09:00:00"
    cur.execute(
        "INSERT INTO subjects (class_id, subject_name, subject_code, teacher_name, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (cse_id, "Algorithms", "CS302", "Prof. Verma", "teacher", now_iso),
    )
    algo_id = cur.lastrowid

    # Grant seeded teacher explicit assignment on CSE / Algorithms
    t_row = cur.execute("SELECT id FROM users WHERE username = 'teacher'").fetchone()
    if t_row:
        cur.execute(
            """
            INSERT INTO faculty_assignments (teacher_user_id, class_id, subject_id, academic_year, is_active, assigned_by, created_at)
            VALUES (?, ?, ?, '2026-27', 1, 'admin', ?)
            """,
            (int(t_row[0]), cse_id, algo_id, now_iso),
        )
    conn.commit()
    conn.close()

    return {
        "client": TestClient(app),
        "cse_id": cse_id,
        "algo_id": algo_id,
        "kuldeep_id": kuldeep_id,
        "join_date": join_date,
    }


def _login(client: TestClient, username: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_hmac_rejects_forged_unsigned_tokens(role_env):
    client = role_env["client"]
    forged = base64.b64encode(json.dumps({"id": 1, "username": "admin", "role": "admin"}).encode()).decode()
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {forged}"}).status_code == 401

    real = _login(client, "admin", "admin123")["token"]
    tampered_payload = base64.urlsafe_b64encode(
        json.dumps({"id": 1, "username": "hacker", "role": "admin"}).encode()
    ).decode()
    sig = real.split(".", 1)[1]
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {tampered_payload}.{sig}"}).status_code == 401


def test_admin_governance_isolation_and_lifecycle(role_env):
    client = role_env["client"]
    admin_hdr = {"Authorization": f"Bearer {_login(client, 'admin', 'admin123')['token']}"}
    teacher_hdr = {"Authorization": f"Bearer {_login(client, 'teacher', 'teacher123')['token']}"}
    student_hdr = {"Authorization": f"Bearer {_login(client, '12311087', '12311087')['token']}"}

    # Admin-only endpoints reject teacher and student with 403
    for hdr in (teacher_hdr, student_hdr):
        assert client.get("/api/admin/overview", headers=hdr).status_code == 403
        assert client.get("/api/admin/users", headers=hdr).status_code == 403
        assert client.get("/api/audit/logs", headers=hdr).status_code == 403
        assert client.post("/api/integrity/check", headers=hdr).status_code == 403
        assert client.post(
            "/api/admin/users",
            json={"username": "bad", "password": "pass123", "role": "teacher"},
            headers=hdr,
        ).status_code == 403

    # Admin creates a new teacher
    created = client.post(
        "/api/admin/users",
        json={"username": "prof_rao", "password": "rao123", "role": "teacher"},
        headers=admin_hdr,
    )
    assert created.status_code == 200, created.text
    prof_id = created.json()["id"]

    # New teacher logs in and succeeds
    prof_token = _login(client, "prof_rao", "rao123")["token"]
    assert client.get("/api/classes", headers={"Authorization": f"Bearer {prof_token}"}).status_code == 200

    # Admin suspends prof_rao -> existing token is rejected immediately
    susp = client.patch(f"/api/admin/users/{prof_id}/status", json={"is_active": False}, headers=admin_hdr)
    assert susp.status_code == 200
    assert client.get("/api/classes", headers={"Authorization": f"Bearer {prof_token}"}).status_code == 401

    # Admin resets student's forgotten password -> student logs in with reset password
    users = client.get("/api/admin/users?role=student", headers=admin_hdr).json()["users"]
    st_uid = next(u["id"] for u in users if u["username"] == "12311087")
    rst = client.post(
        f"/api/admin/users/{st_uid}/reset-password",
        json={"new_password": "temp999"},
        headers=admin_hdr,
    )
    assert rst.status_code == 200
    assert client.post("/api/auth/login", json={"username": "12311087", "password": "temp999"}).status_code == 200

    # Admin institution overview returns totals cleanly
    ov = client.get("/api/admin/overview", headers=admin_hdr)
    assert ov.status_code == 200
    assert ov.json()["totals"]["classes"] >= 1
    assert ov.json()["totals"]["subjects"] >= 1


def test_teacher_single_student_manual_override_and_cumulative_report(role_env):
    client = role_env["client"]
    t_hdr = {"Authorization": f"Bearer {_login(client, 'teacher', 'teacher123')['token']}"}
    cse_id = role_env["cse_id"]
    algo_id = role_env["algo_id"]

    # Add a single student manually without CSV
    add_st = client.post(
        f"/api/classes/{cse_id}/roster/add-student",
        json={"mssv": "12311099", "full_name": "Aarav Mehta", "joining_date": role_env["join_date"]},
        headers=t_hdr,
    )
    assert add_st.status_code == 200, add_st.text

    # Teacher records manual attendance for Kuldeep (PRESENT day 1, ABSENT day 2) & Aarav (ABSENT both)
    d1 = role_env["join_date"]
    d2 = (date.fromisoformat(d1) + timedelta(days=1)).isoformat()

    assert client.post(
        f"/api/classes/{cse_id}/attendance/manual",
        json={"mssv": "12311087", "status": "PRESENT", "date": d1, "subject_id": algo_id},
        headers=t_hdr,
    ).status_code == 200
    assert client.post(
        f"/api/classes/{cse_id}/attendance/manual",
        json={"mssv": "12311087", "status": "ABSENT", "date": d2, "subject_id": algo_id},
        headers=t_hdr,
    ).status_code == 200

    # Daily query reflects Kuldeep PRESENT on d1 and Aarav UNKNOWN/ABSENT
    daily = client.get(
        f"/api/classes/{cse_id}/attendance/daily?date={d1}&subject_id={algo_id}",
        headers=t_hdr,
    )
    assert daily.status_code == 200
    by_mssv = {r["mssv"]: r for r in daily.json()["rows"]}
    assert by_mssv["12311087"]["status"] == "PRESENT"

    # Cumulative report calculates 50% (1/2) -> DEFAULTER (< 75%) for Kuldeep
    cum = client.get(
        f"/api/classes/{cse_id}/reports/summary?subject_id={algo_id}",
        headers=t_hdr,
    )
    assert cum.status_code == 200
    cum_map = {r["mssv"]: r for r in cum.json()["rows"]}
    assert cum_map["12311087"]["total_sessions"] == 2
    assert cum_map["12311087"]["attended"] == 1
    assert cum_map["12311087"]["percentage"] == 50.0
    assert cum_map["12311087"]["is_defaulter"] is True
    assert cum_map["12311099"]["percentage"] == 0.0

    # Cumulative CSV export
    csv_res = client.get(f"/api/classes/{cse_id}/reports/summary.csv?subject_id={algo_id}", headers=t_hdr)
    assert csv_res.status_code == 200
    assert "12311087" in csv_res.text

    # Remove single student from class roster
    del_st = client.delete(f"/api/classes/{cse_id}/roster/12311099", headers=t_hdr)
    assert del_st.status_code == 200


def test_student_withdraw_pending_leave_and_locked_approved_leave(role_env):
    client = role_env["client"]
    s_hdr = {"Authorization": f"Bearer {_login(client, '12311087', '12311087')['token']}"}
    t_hdr = {"Authorization": f"Bearer {_login(client, 'teacher', 'teacher123')['token']}"}
    today_iso = date.today().isoformat()

    sub = client.post(
        "/api/student/me/leaves",
        data={
            "leave_type": "PERSONAL",
            "title": "Family Trip",
            "reason": "Out of station",
            "start_date": today_iso,
            "end_date": today_iso,
        },
        files={"file": ("note.txt", b"family function note", "text/plain")},
        headers=s_hdr,
    )
    assert sub.status_code == 200
    lv_id = sub.json()["id"]

    # Student withdraws pending leave -> succeeds & removes attachment
    assert client.delete(f"/api/student/me/leaves/{lv_id}", headers=s_hdr).status_code == 200
    assert client.get("/api/student/me/leaves", headers=s_hdr).json()["leaves"] == []

    # Second leave gets approved -> student cannot withdraw approved leave
    sub2 = client.post(
        "/api/student/me/leaves",
        data={
            "leave_type": "MEDICAL",
            "title": "Clinic Visit",
            "reason": "Fever",
            "start_date": today_iso,
            "end_date": today_iso,
        },
        headers=s_hdr,
    )
    lv2_id = sub2.json()["id"]
    assert client.post(
        f"/api/leaves/{lv2_id}/review",
        json={"decision": "APPROVED"},
        headers=t_hdr,
    ).status_code == 200
    assert client.delete(f"/api/student/me/leaves/{lv2_id}", headers=s_hdr).status_code == 400


def test_multi_face_five_people_tracked_simultaneously(role_env, monkeypatch):
    import numpy as np
    import src.recognize as rec_mod
    from src.liveness import LivenessResult

    # Create 5 students with orthonormal face embeddings in db
    conn = db_mod.get_connection()
    cur = conn.cursor()
    names = ["Person_A", "Person_B", "Person_C", "Person_D", "Person_E"]
    face_db = {}
    for idx, key in enumerate(names):
        if key != "Person_A":
            cur.execute(
                "INSERT INTO students (mssv, full_name, db_key, joining_date) VALUES (?, ?, ?, ?)",
                (f"202610{idx}", key.replace("_", " "), key, role_env["join_date"]),
            )
            sid = cur.lastrowid
            cur.execute(
                "INSERT INTO class_students (class_id, student_id) VALUES (?, ?)",
                (role_env["cse_id"], sid),
            )
        else:
            cur.execute(
                "UPDATE students SET db_key = ? WHERE id = ?",
                (key, role_env["kuldeep_id"]),
            )
        vec = np.zeros(8, dtype=np.float32)
        vec[idx] = 1.0
        face_db[key] = vec
    conn.commit()
    conn.close()

    # Fake face model returning 5 faces standing close together in one frame
    class _MultiFaceModel:
        def get_faces(self, _img):
            faces = []
            for idx in range(5):
                # Closely spaced centers 80px apart (below MATCH_DISTANCE_PX=150)
                x1 = 20 + idx * 75
                faces.append({
                    "bbox": (x1, 40, x1 + 60, 120),
                    "embedding": face_db[names[idx]],
                    "landmarks": None,
                })
            return faces

    monkeypatch.setattr(rec_mod, "get_face_model", lambda: _MultiFaceModel())
    monkeypatch.setattr(
        rec_mod,
        "evaluate_liveness_gate",
        lambda *a, **kw: rec_mod.LivenessGateDecision(
            True,
            "ACCEPT",
            LivenessResult(0.95, "LIVE", ["ok"], {"pad": {"live_score": 0.95, "print_score": 0.02, "replay_score": 0.02, "spoof_score": 0.05}}),
            "ok",
        ),
    )

    rec_mod.reset_trackers()
    dummy_frame = np.zeros((360, 640, 3), dtype=np.uint8)

    # Frame 1 + Frame 2 satisfy VOTE_WINDOW=2 cleanly for ALL 5 simultaneous faces
    rec_mod.process_frame(
        dummy_frame, face_db, class_id=role_env["cse_id"], respect_skip=False, frame_scale=1.0, subject_id=role_env["algo_id"]
    )
    rec_mod.process_frame(
        dummy_frame, face_db, class_id=role_env["cse_id"], respect_skip=False, frame_scale=1.0, subject_id=role_env["algo_id"]
    )

    attended = db_mod.get_attended_today_for_class(role_env["cse_id"], subject_id=role_env["algo_id"])
    assert attended == set(names)
    assert len(rec_mod.face_trackers) == 5
