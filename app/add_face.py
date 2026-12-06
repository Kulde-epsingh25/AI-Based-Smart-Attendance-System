"""
In-app face registration module.
Provides functions to capture faces from webcam within Streamlit,
preprocess them, extract embeddings, and merge into db.pkl.
"""

import os
import cv2
import numpy as np
from dataclasses import dataclass
from app.config import FACE_DB_PATH
from src.face_db import EMBEDDING_MODEL_ID, set_identity_embedding
from src.embedding_store import load_embeddings, save_embeddings_safely
from src.face_model import get_face_model

RAW_DIR = "data/raw"
PROCESSED_DIR = "data/processed"
DB_PATH = FACE_DB_PATH
TARGET_SIZE = (112, 112)


@dataclass
class FaceRegistrationResult:
    ok: bool
    stage: str
    message: str
    valid_images: int = 0


def _capture_index(filename, person_key):
    stem, _ = os.path.splitext(filename)
    prefix = f"{person_key}_"
    if not stem.startswith(prefix):
        return None
    suffix = stem[len(prefix):]
    return int(suffix) if suffix.isdigit() else None


def _filter_capture_batch(img_names, person_key, min_index=None):
    if min_index is None:
        return sorted(img_names)
    selected = []
    for img_name in img_names:
        index = _capture_index(img_name, person_key)
        if index is not None and index >= int(min_index):
            selected.append(img_name)
    return sorted(selected)


def save_captured_frame(person_key, frame, index):
    """Save a single captured frame to raw data directory."""
    person_dir = os.path.join(RAW_DIR, person_key)
    os.makedirs(person_dir, exist_ok=True)
    img_path = os.path.join(person_dir, f"{person_key}_{index:03d}.jpg")
    cv2.imwrite(img_path, frame)
    return img_path


def preprocess_person(person_key, min_index=None):
    """Align + crop face images for a single person.
    Returns number of valid images processed.
    """
    person_raw_dir = os.path.join(RAW_DIR, person_key)
    person_proc_dir = os.path.join(PROCESSED_DIR, person_key)
    os.makedirs(person_proc_dir, exist_ok=True)

    img_names = [f for f in os.listdir(person_raw_dir)
                 if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
    img_names = _filter_capture_batch(img_names, person_key, min_index)
    if not img_names:
        return 0

    valid_count = 0
    for img_name in img_names:
        img_path = os.path.join(person_raw_dir, img_name)
        out_path = os.path.join(person_proc_dir, img_name)
        try:
            img_bgr = cv2.imread(img_path)
            face_objs = get_face_model().get_faces(img_bgr)
            if face_objs:
                face = max(face_objs, key=lambda item: item["det_score"])
                x1, y1, x2, y2 = face["bbox"]
                frame_h, frame_w = img_bgr.shape[:2]
                x1, y1 = max(0, x1), max(0, y1)
                x2, y2 = min(frame_w, x2), min(frame_h, y2)
                if x2 <= x1 or y2 <= y1:
                    continue
                face_bgr = cv2.resize(img_bgr[y1:y2, x1:x2], TARGET_SIZE)
                cv2.imwrite(out_path, face_bgr)
                valid_count += 1
        except Exception:
            pass

    return valid_count


class DuplicateFaceError(Exception):
    """Raised when an enrolled face matches a different existing student profile."""

    def __init__(self, duplicate: dict, message: str):
        super().__init__(message)
        self.duplicate = duplicate


def _extract_dir_embeddings(face_model, dir_path, person_key, min_index=None):
    if not os.path.exists(dir_path):
        return []
    img_names = _filter_capture_batch(
        [f for f in os.listdir(dir_path) if f.lower().endswith(('.png', '.jpg', '.jpeg'))],
        person_key,
        min_index,
    )
    embeddings = []
    for img_name in img_names:
        img_path = os.path.join(dir_path, img_name)
        try:
            img_bgr = cv2.imread(img_path)
            embedding = face_model.get_embedding(img_bgr)
            if embedding is not None:
                embeddings.append(embedding)
        except Exception:
            pass
    return embeddings


def _compute_batch_embedding(person_key, min_index=None):
    """Compute averaged embedding vector from processed images, falling back to raw captures."""
    face_model = get_face_model()
    embeddings = _extract_dir_embeddings(
        face_model, os.path.join(PROCESSED_DIR, person_key), person_key, min_index=min_index
    )
    if not embeddings:
        embeddings = _extract_dir_embeddings(
            face_model, os.path.join(RAW_DIR, person_key), person_key, min_index=min_index
        )
    if not embeddings:
        return None
    return np.mean(embeddings, axis=0)


def check_duplicate_face(person_key, avg_embedding, similarity_threshold=0.60):
    """Detect whether avg_embedding already belongs to a different enrolled face/student.

    Returns dict with duplicate match details, or None if unique.
    """
    from src.face_db import iter_identity_embeddings
    from app.database import get_connection, write_audit_log

    db = load_embeddings(face_db_path=DB_PATH, prefer_sqlite=False) or {}
    if not db or avg_embedding is None:
        return None

    probe = np.asarray(avg_embedding, dtype=np.float32)
    probe_norm = float(np.linalg.norm(probe))
    if probe_norm <= 1e-8:
        return None
    probe_unit = probe / probe_norm

    best_match = None
    best_sim = -1.0
    for existing_key, emb in iter_identity_embeddings(db):
        if existing_key == person_key:
            continue
        vec = np.asarray(emb, dtype=np.float32)
        v_norm = float(np.linalg.norm(vec))
        if v_norm <= 1e-8:
            continue
        sim = float(np.dot(probe_unit, vec / v_norm))
        if sim >= similarity_threshold and sim > best_sim:
            best_sim = sim
            best_match = existing_key

    if not best_match:
        return None

    # Resolve student details if linked in SQLite
    matched_student = None
    try:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT id, mssv, full_name FROM students WHERE db_key = ?",
                (best_match,),
            ).fetchone()
            target_row = conn.execute(
                "SELECT id, mssv, full_name FROM students WHERE db_key = ?",
                (person_key,),
            ).fetchone()
            if row and target_row and int(row[0]) == int(target_row[0]):
                return None
            if row:
                matched_student = {"id": int(row[0]), "mssv": row[1], "full_name": row[2]}
        finally:
            conn.close()
    except Exception:
        pass

    write_audit_log(
        "enrollment.duplicate_face_rejected",
        entity_type="face",
        entity_id=person_key,
        details=f"matched_key={best_match};similarity={best_sim:.3f}",
    )
    return {
        "matched_key": best_match,
        "similarity": round(best_sim, 3),
        "student": matched_student,
    }


def extract_and_merge_embedding(person_key, min_index=None):
    """Extract embedding for one person, check for duplicates, and merge into existing db.pkl.
    Returns True on success, raises DuplicateFaceError on duplicate biometric conflict.
    """
    avg_embedding = _compute_batch_embedding(person_key, min_index=min_index)
    if avg_embedding is None:
        return False

    duplicate = check_duplicate_face(person_key, avg_embedding)
    if duplicate is not None:
        st_info = duplicate.get("student")
        owner_desc = (
            f"{st_info['full_name']} (Roll No: {st_info['mssv']})"
            if st_info
            else f"key '{duplicate['matched_key']}'"
        )
        msg = (
            f"Direct rejection: this face already matches enrolled identity {owner_desc} "
            f"({round(duplicate['similarity'] * 100)}% similarity). A student cannot enroll in two places."
        )
        raise DuplicateFaceError(duplicate, msg)

    # Load existing database or create new
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    db = load_embeddings(face_db_path=DB_PATH, prefer_sqlite=False) or {}

    set_identity_embedding(db, person_key, avg_embedding)

    result = save_embeddings_safely(db, face_db_path=DB_PATH, required_keys={person_key})
    return bool(result["ok"])


def finalize_face_registration(person_key, start_index=None):
    """Preprocess captured images, enforce duplicate biometric rejection, and extract embeddings."""
    valid = preprocess_person(person_key, min_index=start_index)
    if valid <= 0:
        return FaceRegistrationResult(
            ok=False,
            stage="preprocess",
            valid_images=valid,
            message=(
                "No valid images remained after face cropping/alignment. "
                "Please retake photos under better lighting, facing the camera directly with only one person in frame."
            ),
        )

    try:
        extracted = extract_and_merge_embedding(person_key, min_index=start_index)
    except DuplicateFaceError as exc:
        clear_person_data(person_key)
        return FaceRegistrationResult(
            ok=False,
            stage="duplicate_face",
            valid_images=valid,
            message=str(exc),
        )

    if not extracted:
        return FaceRegistrationResult(
            ok=False,
            stage="embedding",
            valid_images=valid,
            message=(
                f"Processed {valid} images, but failed to extract face embeddings. "
                f"Please capture clearer photos or check model {EMBEDDING_MODEL_ID}."
            ),
        )

    return FaceRegistrationResult(
        ok=True,
        stage="complete",
        valid_images=valid,
        message=f"Face enrolled successfully with {valid} valid images.",
    )


def get_existing_count(person_key):
    """Get number of existing raw images for a person."""
    person_dir = os.path.join(RAW_DIR, person_key)
    if not os.path.exists(person_dir):
        return 0
    return len([f for f in os.listdir(person_dir)
                if f.lower().endswith(('.png', '.jpg', '.jpeg'))])


def clear_person_data(person_key):
    """Clear all raw and processed data for a person."""
    import shutil
    raw_dir = os.path.join(RAW_DIR, person_key)
    proc_dir = os.path.join(PROCESSED_DIR, person_key)
    if os.path.exists(raw_dir):
        shutil.rmtree(raw_dir)
    if os.path.exists(proc_dir):
        shutil.rmtree(proc_dir)
