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


def test_browser_enroll_frame_and_camera_reset():
    """Verify browser frame enrollment check and camera reset endpoints."""
    import base64
    import cv2
    import numpy as np

    login_res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login_res.status_code == 200
    token = login_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    img = np.zeros((240, 320, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    b64 = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()

    frame_res = client.post(
        "/api/faces/enroll/frame",
        headers=headers,
        json={"person_key": "Unit_Test_Person", "image_base64": b64, "save_if_valid": False},
    )
    assert frame_res.status_code == 200
    data = frame_res.json()
    assert data["ok"] is False
    assert data["reason"] == "NO_FACE"
    assert data["message"] == "No face detected"

    reset_res = client.post("/api/classes/1/camera/reset", headers=headers)
    assert reset_res.status_code == 200
    assert reset_res.json()["ok"] is True
