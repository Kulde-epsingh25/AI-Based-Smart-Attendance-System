import sys
import os
from fastapi.testclient import TestClient

# Ensure proper repository root imports
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app.api import app

client = TestClient(app)

def test_login_invalid():
    """Verify login fails with invalid credentials."""
    response = client.post("/api/auth/login", json={"username": "wrong", "password": "wrong"})
    assert response.status_code == 401
    assert "detail" in response.json()

def test_camera_status():
    """Verify default camera status endpoint."""
    response = client.get("/api/camera/status")
    assert response.status_code == 200
    data = response.json()
    assert "running" in data
    assert data["running"] is False

def test_classes_unauthorized():
    """Verify classes endpoint rejects unauthenticated requests."""
    response = client.get("/api/classes")
    assert response.status_code == 401


def test_browser_enroll_frame_and_camera_reset(tmp_path, monkeypatch):
    """Verify Super Admin is blocked from classroom enrollment/camera while assigned Teacher works."""
    import base64
    from datetime import date
    import cv2
    import numpy as np
    import app.database as db_mod

    monkeypatch.setattr(db_mod, "DB_PATH", str(tmp_path / "api_adapter.db"))
    db_mod.init_db()
    conn = db_mod.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO classes (class_name) VALUES ('CSE')")
    cid = cur.lastrowid
    cur.execute(
        "INSERT INTO subjects (class_id, subject_name, created_at) VALUES (?, 'DSA', ?)",
        (cid, date.today().isoformat()),
    )
    sid = cur.lastrowid
    t_uid = cur.execute("SELECT id FROM users WHERE username = 'teacher'").fetchone()[0]
    cur.execute(
        "INSERT INTO faculty_assignments (teacher_user_id, class_id, subject_id, is_active, created_at) VALUES (?, ?, ?, 1, ?)",
        (t_uid, cid, sid, date.today().isoformat()),
    )
    conn.commit()
    conn.close()

    admin_login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert admin_login.status_code == 200
    admin_hdr = {"Authorization": f"Bearer {admin_login.json()['token']}"}

    teacher_login = client.post("/api/auth/login", json={"username": "teacher", "password": "teacher123"})
    assert teacher_login.status_code == 200
    teacher_hdr = {"Authorization": f"Bearer {teacher_login.json()['token']}"}

    img = np.zeros((240, 320, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    b64 = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()

    # Super Admin does not enroll faces or operate classroom cameras directly (403)
    assert client.post(
        "/api/faces/enroll/frame",
        headers=admin_hdr,
        json={"person_key": "Unit_Test_Person", "image_base64": b64, "save_if_valid": False},
    ).status_code == 403
    assert client.post(f"/api/classes/{cid}/camera/reset", headers=admin_hdr).status_code == 403

    # Assigned Teacher enrolls and runs classroom camera endpoints (200)
    frame_res = client.post(
        "/api/faces/enroll/frame",
        headers=teacher_hdr,
        json={"person_key": "Unit_Test_Person", "image_base64": b64, "save_if_valid": False},
    )
    assert frame_res.status_code == 200
    data = frame_res.json()
    assert data["ok"] is False
    assert data["reason"] == "NO_FACE"
    assert data["message"] == "No face detected"

    reset_res = client.post(f"/api/classes/{cid}/camera/reset", headers=teacher_hdr)
    assert reset_res.status_code == 200
    assert reset_res.json()["ok"] is True
