import os
import pickle
import sqlite3
import argparse
import shutil
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app.backup import backup_sqlite_db
from app.database import write_audit_log
from src.embedding_store import save_embeddings_safely
from src.face_db import FACE_DB_METADATA_KEY

RAW_DIR = "data/raw"
PROCESSED_DIR = "data/processed"
EMBEDDING_DB = "data/embeddings/db.pkl"
SQL_DB = "app/attendance.db"

def rename_person(old_name, new_name):
    print(f"--- Renaming '{old_name}' to '{new_name}' ---")
    backup_sqlite_db(SQL_DB)

    # 1. Rename image directories
    for base_dir in [RAW_DIR, PROCESSED_DIR]:
        old_path = os.path.join(base_dir, old_name)
        new_path = os.path.join(base_dir, new_name)
        if os.path.exists(old_path):
            os.rename(old_path, new_path)
            print(f"[OK] Renamed directory: {old_path} -> {new_path}")
        else:
            print(f"[!] Directory not found: {old_path}")

    # 2. Update embeddings file (db.pkl)
    if os.path.exists(EMBEDDING_DB):
        with open(EMBEDDING_DB, "rb") as f:
            db = pickle.load(f)
        
        if old_name in db:
            db[new_name] = db.pop(old_name)
            metadata = db.get(FACE_DB_METADATA_KEY)
            if isinstance(metadata, dict):
                identity_models = metadata.get("identity_models")
                if isinstance(identity_models, dict) and old_name in identity_models:
                    identity_models[new_name] = identity_models.pop(old_name)
            result = save_embeddings_safely(
                db,
                face_db_path=EMBEDDING_DB,
                required_keys={new_name},
            )
            if result["ok"]:
                print(f"[OK] Updated recognition embedding in {EMBEDDING_DB}")
            else:
                print(f"[ERR] Safe embedding save failed: {result['errors']}")
                return
        else:
            print(f"[!] '{old_name}' not found in embeddings file.")

    # 3. Update SQL Database
    if os.path.exists(SQL_DB):
        try:
            conn = sqlite3.connect(SQL_DB)
            cursor = conn.cursor()
            
            # Convert new key into Full Name format (replace _ with space)
            new_full_name = new_name.replace("_", " ")

            # Update students table (both db_key and full_name)
            cursor.execute("UPDATE students SET db_key = ?, full_name = ? WHERE db_key = ?", (new_name, new_full_name, old_name))
            updated_students = cursor.rowcount
            
            # Update attendance table
            cursor.execute("UPDATE attendance SET student_db_key = ? WHERE student_db_key = ?", (new_name, old_name))
            updated_attendance = cursor.rowcount
            
            conn.commit()
            conn.close()
            print(f"[OK] Updated SQL database: {updated_students} students, {updated_attendance} attendance records.")
            print(f"     -> New full name: {new_full_name}")
        except Exception as e:
            print(f"[ERR] Failed to update database: {e}")

    print("\n--- Done! ---")
    write_audit_log(
        "person.renamed",
        entity_type="student",
        entity_id=new_name,
        details=f"old_key={old_name};new_key={new_name}",
    )

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rename a person in the face attendance system.")
    parser.add_argument("--old", required=True, help="Old key (existing db_key)")
    parser.add_argument("--new", required=True, help="New key (new db_key)")
    args = parser.parse_args()
    
    rename_person(args.old, args.new)
