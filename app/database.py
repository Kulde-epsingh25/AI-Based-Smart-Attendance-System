import sqlite3
import pandas as pd
from datetime import datetime, time
import os
import json
from app.backup import backup_sqlite_db

DB_PATH = "app/attendance.db"
DEFAULT_CLASS_NAME = "Default Demo Class"
DEFAULT_ROSTER = [
    ("DEMO002", "Nguyen Khanh Toan"),
    ("DEMO003", "Tony Blair"),
    ("DEMO004", "Donald Rumsfeld"),
    ("DEMO005", "Gerhard Schroeder"),
    ("DEMO006", "Ariel Sharon"),
    ("DEMO007", "Hugo Chavez"),
    ("DEMO008", "Junichiro Koizumi"),
    ("DEMO009", "Jean Chretien"),
    ("DEMO010", "John Ashcroft"),
    ("DEMO011", "Bill Clinton"),
    ("DEMO012", "Bill Gates"),
    ("DEMO013", "Tom Cruise"),
    ("DEMO014", "Tom Hanks"),
    ("DEMO015", "Brad Pitt"),
    ("DEMO016", "Angelina Jolie"),
    ("DEMO017", "Jennifer Aniston"),
    ("DEMO018", "Serena Williams"),
    ("DEMO019", "Roger Federer"),
    ("DEMO020", "Tiger Woods"),
    ("DEMO021", "David Beckham"),
    ("DEMO022", "Michael Jordan"),
    ("DEMO023", "Barack Obama"),
    ("DEMO024", "Hillary Clinton"),
    ("DEMO025", "Donald Trump"),
    ("DEMO026", "Vladimir Putin"),
    ("DEMO027", "Angela Merkel"),
    ("DEMO028", "Elon Musk"),
    ("DEMO029", "Mark Zuckerberg"),
    ("DEMO030", "Taylor Swift"),
]


def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_connection()
    c = conn.cursor()

    c.execute('''
        CREATE TABLE IF NOT EXISTS classes (
            id INTEGER PRIMARY KEY,
            class_name TEXT UNIQUE,
            created_at TEXT
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY,
            mssv TEXT UNIQUE,
            full_name TEXT,
            db_key TEXT DEFAULT NULL
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            is_active INTEGER DEFAULT 1
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS class_students (
            class_id INTEGER,
            student_id INTEGER,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
            PRIMARY KEY (class_id, student_id)
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY,
            student_db_key TEXT,
            class_id INTEGER,
            date TEXT,
            timestamp TEXT,
            confidence REAL,
            status TEXT
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS face_identities (
            id INTEGER PRIMARY KEY,
            student_id INTEGER,
            person_key TEXT UNIQUE,
            embedding_store TEXT DEFAULT 'db.pkl',
            active INTEGER DEFAULT 1,
            created_at TEXT,
            updated_at TEXT,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS attendance_sessions (
            id INTEGER PRIMARY KEY,
            class_id INTEGER,
            session_date TEXT,
            session_name TEXT,
            start_time TEXT,
            end_time TEXT,
            deadline_hour INTEGER,
            deadline_minute INTEGER,
            created_at TEXT,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY,
            action TEXT,
            entity_type TEXT,
            entity_id TEXT,
            actor TEXT,
            details TEXT,
            created_at TEXT
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS recognition_events (
            id INTEGER PRIMARY KEY,
            class_id INTEGER,
            session_id INTEGER,
            student_db_key TEXT,
            decision TEXT,
            confidence REAL,
            distance REAL,
            gap REAL,
            created_at TEXT,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES attendance_sessions(id) ON DELETE SET NULL
        )
    ''')

    _ensure_column(c, "users", "student_id", "INTEGER")
    _ensure_column(c, "students", "joining_date", "TEXT")
    _ensure_column(c, "attendance_sessions", "subject_id", "INTEGER")
    _ensure_column(c, "attendance", "session_id", "INTEGER")
    _ensure_column(c, "attendance", "student_id", "INTEGER")
    _ensure_column(c, "attendance", "review_reason", "TEXT")
    _ensure_column(c, "attendance", "subject_id", "INTEGER")

    c.execute('''
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY,
            class_id INTEGER NOT NULL,
            subject_name TEXT NOT NULL,
            subject_code TEXT,
            teacher_name TEXT,
            created_by TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(class_id, subject_name),
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS calendar_events (
            id INTEGER PRIMARY KEY,
            event_date TEXT NOT NULL,
            title TEXT NOT NULL,
            event_type TEXT NOT NULL,
            class_id INTEGER DEFAULT NULL,
            description TEXT,
            created_by TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS leave_applications (
            id INTEGER PRIMARY KEY,
            student_id INTEGER NOT NULL,
            class_id INTEGER DEFAULT NULL,
            subject_id INTEGER DEFAULT NULL,
            leave_type TEXT NOT NULL,
            title TEXT NOT NULL,
            reason TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            attachment_path TEXT,
            attachment_name TEXT,
            attachment_mime TEXT,
            status TEXT NOT NULL DEFAULT 'PENDING',
            reviewer_username TEXT,
            reviewer_note TEXT,
            reviewed_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE SET NULL,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY,
            code TEXT UNIQUE NOT NULL,
            name TEXT UNIQUE NOT NULL,
            description TEXT,
            created_at TEXT NOT NULL
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS programs (
            id INTEGER PRIMARY KEY,
            department_id INTEGER NOT NULL,
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            duration_years INTEGER DEFAULT 4,
            created_at TEXT NOT NULL,
            UNIQUE(department_id, code),
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS user_departments (
            user_id INTEGER NOT NULL,
            department_id INTEGER NOT NULL,
            is_primary INTEGER DEFAULT 0,
            assigned_at TEXT NOT NULL,
            PRIMARY KEY (user_id, department_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS faculty_assignments (
            id INTEGER PRIMARY KEY,
            teacher_user_id INTEGER NOT NULL,
            class_id INTEGER NOT NULL,
            subject_id INTEGER NOT NULL,
            department_id INTEGER,
            academic_year TEXT,
            is_active INTEGER DEFAULT 1,
            assigned_by TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(teacher_user_id, class_id, subject_id),
            FOREIGN KEY (teacher_user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS timetable_slots (
            id INTEGER PRIMARY KEY,
            class_id INTEGER NOT NULL,
            subject_id INTEGER NOT NULL,
            teacher_user_id INTEGER,
            department_id INTEGER,
            day_of_week INTEGER NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            room TEXT,
            created_by TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS faculty_substitutions (
            id INTEGER PRIMARY KEY,
            timetable_slot_id INTEGER,
            class_id INTEGER NOT NULL,
            subject_id INTEGER NOT NULL,
            original_teacher_id INTEGER,
            substitute_teacher_id INTEGER NOT NULL,
            sub_date TEXT NOT NULL,
            reason TEXT,
            status TEXT DEFAULT 'ACTIVE',
            created_by TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS attendance_corrections (
            id INTEGER PRIMARY KEY,
            student_id INTEGER NOT NULL,
            class_id INTEGER NOT NULL,
            subject_id INTEGER,
            department_id INTEGER,
            target_date TEXT NOT NULL,
            requested_status TEXT NOT NULL,
            current_status TEXT,
            reason TEXT NOT NULL,
            request_type TEXT NOT NULL DEFAULT 'CORRECTION',
            requested_by_user_id INTEGER NOT NULL,
            requested_by_role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            reviewed_by TEXT,
            review_note TEXT,
            reviewed_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            target_role TEXT DEFAULT 'ALL',
            department_id INTEGER DEFAULT NULL,
            class_id INTEGER DEFAULT NULL,
            priority TEXT DEFAULT 'NORMAL',
            created_by TEXT,
            created_at TEXT NOT NULL
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            category TEXT DEFAULT 'INFO',
            link_path TEXT,
            is_read INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS system_policies (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_by TEXT,
            updated_at TEXT NOT NULL
        )
    ''')

    # Rebuild legacy attendance table if it enforces class+date uniqueness without subject_id
    att_sql_row = c.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='attendance'"
    ).fetchone()
    if att_sql_row and att_sql_row[0] and "UNIQUE(student_db_key, class_id, date)" in att_sql_row[0]:
        c.execute("PRAGMA legacy_alter_table = ON")
        c.execute("ALTER TABLE attendance RENAME TO attendance_legacy_mig")
        c.execute('''
            CREATE TABLE attendance (
                id INTEGER PRIMARY KEY,
                student_db_key TEXT,
                class_id INTEGER,
                date TEXT,
                timestamp TEXT,
                confidence REAL,
                status TEXT,
                session_id INTEGER,
                student_id INTEGER,
                review_reason TEXT,
                subject_id INTEGER
            )
        ''')
        c.execute('''
            INSERT INTO attendance (
                id, student_db_key, class_id, date, timestamp,
                confidence, status, session_id, student_id, review_reason, subject_id
            )
            SELECT
                id, student_db_key, class_id, date, timestamp,
                confidence, status, session_id, student_id, review_reason, subject_id
            FROM attendance_legacy_mig
        ''')
        c.execute("DROP TABLE attendance_legacy_mig")
        c.execute("PRAGMA legacy_alter_table = OFF")

    c.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_attendance_unique_subject
        ON attendance(student_db_key, class_id, COALESCE(subject_id, 0), date)
    ''')

    # Rebuild legacy attendance_sessions table if it blocks multiple subjects on the same date
    sess_sql_row = c.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='attendance_sessions'"
    ).fetchone()
    if sess_sql_row and sess_sql_row[0] and "UNIQUE(class_id, session_date, session_name)" in sess_sql_row[0]:
        c.execute("PRAGMA legacy_alter_table = ON")
        c.execute("ALTER TABLE attendance_sessions RENAME TO attendance_sessions_legacy_mig")
        c.execute('''
            CREATE TABLE attendance_sessions (
                id INTEGER PRIMARY KEY,
                class_id INTEGER,
                session_date TEXT,
                session_name TEXT,
                start_time TEXT,
                end_time TEXT,
                deadline_hour INTEGER,
                deadline_minute INTEGER,
                created_at TEXT,
                subject_id INTEGER,
                FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
            )
        ''')
        c.execute('''
            INSERT INTO attendance_sessions (
                id, class_id, session_date, session_name, start_time,
                end_time, deadline_hour, deadline_minute, created_at, subject_id
            )
            SELECT
                id, class_id, session_date, session_name, start_time,
                end_time, deadline_hour, deadline_minute, created_at, subject_id
            FROM attendance_sessions_legacy_mig
        ''')
        c.execute("DROP TABLE attendance_sessions_legacy_mig")
        c.execute("PRAGMA legacy_alter_table = OFF")

    c.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_attendance_sessions_unique_subject
        ON attendance_sessions(class_id, COALESCE(subject_id, 0), session_date, session_name)
    ''')

    # Self-heal recognition_events FK reference if an earlier migration renamed attendance_sessions without legacy_alter_table
    rec_sql_row = c.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='recognition_events'"
    ).fetchone()
    if rec_sql_row and rec_sql_row[0] and "attendance_sessions_legacy_mig" in rec_sql_row[0]:
        c.execute("PRAGMA legacy_alter_table = ON")
        c.execute("ALTER TABLE recognition_events RENAME TO recognition_events_repair")
        c.execute('''
            CREATE TABLE recognition_events (
                id INTEGER PRIMARY KEY,
                class_id INTEGER,
                session_id INTEGER,
                student_db_key TEXT,
                decision TEXT,
                confidence REAL,
                distance REAL,
                gap REAL,
                created_at TEXT,
                liveness_score REAL,
                liveness_label TEXT,
                attack_type TEXT,
                liveness_reasons TEXT,
                recognition_score REAL,
                live_score REAL,
                print_score REAL,
                replay_score REAL,
                spoof_score REAL,
                attendance_logged INTEGER DEFAULT 0,
                FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
                FOREIGN KEY (session_id) REFERENCES attendance_sessions(id) ON DELETE SET NULL
            )
        ''')
        c.execute('''
            INSERT INTO recognition_events (
                id, class_id, session_id, student_db_key, decision,
                confidence, distance, gap, created_at,
                liveness_score, liveness_label, attack_type, liveness_reasons,
                recognition_score, live_score, print_score, replay_score, spoof_score, attendance_logged
            )
            SELECT
                id, class_id, session_id, student_db_key, decision,
                confidence, distance, gap, created_at,
                liveness_score, liveness_label, attack_type, liveness_reasons,
                recognition_score, live_score, print_score, replay_score, spoof_score, attendance_logged
            FROM recognition_events_repair
        ''')
        c.execute("DROP TABLE recognition_events_repair")
        c.execute("PRAGMA legacy_alter_table = OFF")

    # Backfill joining_date for any student without one
    today_iso = datetime.now().strftime("%Y-%m-%d")
    c.execute(
        """
        UPDATE students
        SET joining_date = COALESCE(
            (
                SELECT MIN(date) FROM attendance
                WHERE student_id = students.id
                   OR (students.db_key IS NOT NULL AND TRIM(students.db_key) != '' AND student_db_key = students.db_key)
            ),
            ?
        )
        WHERE joining_date IS NULL OR TRIM(joining_date) = ''
        """,
        (today_iso,),
    )
    _ensure_column(c, "classes", "department_id", "INTEGER")
    _ensure_column(c, "classes", "program_id", "INTEGER")
    _ensure_column(c, "classes", "academic_year", "TEXT")
    _ensure_column(c, "classes", "semester", "INTEGER")
    _ensure_column(c, "classes", "section", "TEXT")
    _ensure_column(c, "subjects", "department_id", "INTEGER")
    _ensure_column(c, "subjects", "semester", "INTEGER")
    _ensure_column(c, "subjects", "teacher_user_id", "INTEGER")
    _ensure_column(c, "calendar_events", "department_id", "INTEGER")
    _ensure_column(c, "attendance_sessions", "is_locked", "INTEGER DEFAULT 0")
    _ensure_column(c, "attendance_sessions", "locked_by", "TEXT")
    _ensure_column(c, "attendance_sessions", "locked_at", "TEXT")
    _ensure_column(c, "attendance_sessions", "teacher_user_id", "INTEGER")
    _ensure_column(c, "leave_applications", "escalated_to_admin", "INTEGER DEFAULT 0")
    _ensure_column(c, "leave_applications", "escalation_note", "TEXT")
    _ensure_column(c, "audit_logs", "actor_user_id", "INTEGER")
    _ensure_column(c, "audit_logs", "actor_username", "TEXT")
    _ensure_column(c, "audit_logs", "target", "TEXT")
    _ensure_column(c, "audit_logs", "timestamp", "TEXT")
    _ensure_column(c, "audit_logs", "status", "TEXT DEFAULT 'SUCCESS'")
    _ensure_column(c, "audit_logs", "department_id", "INTEGER")
    _ensure_column(c, "recognition_events", "liveness_score", "REAL")
    _ensure_column(c, "recognition_events", "liveness_label", "TEXT")
    _ensure_column(c, "recognition_events", "attack_type", "TEXT")
    _ensure_column(c, "recognition_events", "liveness_reasons", "TEXT")
    _ensure_column(c, "recognition_events", "recognition_score", "REAL")
    _ensure_column(c, "recognition_events", "live_score", "REAL")
    _ensure_column(c, "recognition_events", "print_score", "REAL")
    _ensure_column(c, "recognition_events", "replay_score", "REAL")
    _ensure_column(c, "recognition_events", "spoof_score", "REAL")
    _ensure_column(c, "recognition_events", "attendance_logged", "INTEGER DEFAULT 0")

    _seed_default_users(conn)

    # Seed default institutional policies if absent
    now_pol = datetime.now().isoformat()
    for p_key, p_val in [
        ("attendance_threshold_pct", "75"),
        ("correction_window_days", "7"),
        ("session_auto_lock_days", "30"),
        ("allow_hod_create_teacher", "true"),
        ("allow_hod_create_class", "true"),
        ("enforce_attendance_window", "false"),
        ("attendance_window_start", "08:00"),
        ("attendance_window_end", "18:00"),
        ("duplicate_conflict_minutes", "60"),
        ("allow_student_self_enroll", "true"),
    ]:
        c.execute(
            "INSERT OR IGNORE INTO system_policies (key, value, updated_by, updated_at) VALUES (?, ?, 'system', ?)",
            (p_key, p_val, now_pol),
        )

    # Auto-create matching departments only for existing unlinked CSE/IT classes in upgraded DBs
    existing_cls = c.execute(
        "SELECT id, class_name FROM classes WHERE department_id IS NULL"
    ).fetchall()
    for cid, cname in existing_cls:
        upper = str(cname or "").strip().upper()
        if upper in {"CSE", "IT"}:
            dept_name = "Computer Science & Engineering" if upper == "CSE" else "Information Technology"
            c.execute(
                "INSERT OR IGNORE INTO departments (code, name, description, created_at) VALUES (?, ?, ?, ?)",
                (upper, dept_name, f"Department of {dept_name}", now_pol),
            )
            dept_row = c.execute("SELECT id FROM departments WHERE code = ?", (upper,)).fetchone()
            if dept_row:
                did = int(dept_row[0])
                c.execute("UPDATE classes SET department_id = ? WHERE id = ?", (did, cid))
                c.execute(
                    "UPDATE subjects SET department_id = COALESCE(department_id, ?) WHERE class_id = ?",
                    (did, cid),
                )
                c.execute(
                    "INSERT OR IGNORE INTO programs (department_id, code, name, duration_years, created_at) VALUES (?, 'BTECH', 'B.Tech', 4, ?)",
                    (did, now_pol),
                )

    conn.commit()
    _sync_face_identities(conn)
    has_classes = conn.execute("SELECT COUNT(*) FROM classes").fetchone()[0] > 0
    conn.close()

    if not has_classes:
        try:
            class_id = ensure_default_class()
            ensure_default_roster(class_id)
        except Exception as e:
            print(f"Error seeding default demo data: {e}")


def _ensure_column(cursor, table_name, column_name, column_type):
    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = {row[1] for row in cursor.fetchall()}
    if column_name not in columns:
        cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")


def _upsert_default_user(cursor, username, password, role):
    cursor.execute("SELECT id FROM users WHERE username=?", (username,))
    if cursor.fetchone():
        return
    from app.auth import hash_password

    cursor.execute(
        """
        INSERT INTO users (username, password_hash, role, created_at, is_active)
        VALUES (?, ?, ?, ?, 1)
        """,
        (username, hash_password(password), role, datetime.now().isoformat()),
    )


def _seed_default_users(conn):
    cursor = conn.cursor()

    from app.auth import ROLE_ADMIN, ROLE_TEACHER

    admin_username = os.environ.get("ATTENDANCE_ADMIN_USERNAME", "admin").strip() or "admin"
    admin_password = os.environ.get("ATTENDANCE_ADMIN_PASSWORD", "admin123").strip()
    if not admin_password:
        admin_password = "admin123"

    teacher_username = os.environ.get("ATTENDANCE_TEACHER_USERNAME", "teacher").strip() or "teacher"
    teacher_password = os.environ.get("ATTENDANCE_TEACHER_PASSWORD", "teacher123").strip()
    if not teacher_password:
        teacher_password = "teacher123"

    _upsert_default_user(cursor, admin_username, admin_password, ROLE_ADMIN)
    _upsert_default_user(cursor, teacher_username, teacher_password, ROLE_TEACHER)


def _sync_face_identities(conn):
    now = datetime.now().isoformat()
    conn.execute(
        """
        INSERT INTO face_identities (student_id, person_key, created_at, updated_at)
        SELECT id, db_key, ?, ?
        FROM students
        WHERE db_key IS NOT NULL AND TRIM(db_key) != ''
        ON CONFLICT(person_key) DO UPDATE SET
            student_id = excluded.student_id,
            active = 1,
            updated_at = excluded.updated_at
        """,
        (now, now),
    )
    conn.commit()


def _audit_target(entity_type=None, entity_id=None, target=None):
    if target:
        return str(target)
    if entity_type and entity_id is not None:
        return f"{entity_type}:{entity_id}"
    if entity_type:
        return str(entity_type)
    if entity_id is not None:
        return str(entity_id)
    return None


def _resolve_audit_actor(actor, actor_user_id, actor_username):
    if actor_user_id is None and actor_username is None and actor in (None, "system"):
        from app.audit_context import get_current_actor

        actor_user_id, actor_username = get_current_actor()
    if actor_username is None:
        actor_username = actor or "system"
    return actor_user_id, actor_username, actor_username


def write_audit_log(
    action,
    entity_type=None,
    entity_id=None,
    actor="system",
    details=None,
    actor_user_id=None,
    actor_username=None,
    target=None,
    status="SUCCESS",
):
    conn = get_connection()
    c = conn.cursor()
    timestamp = datetime.now().isoformat()
    actor_user_id, actor_username, legacy_actor = _resolve_audit_actor(
        actor, actor_user_id, actor_username
    )
    target = _audit_target(entity_type, entity_id, target)
    c.execute(
        """
        INSERT INTO audit_logs (
            action, entity_type, entity_id, actor, details, created_at,
            actor_user_id, actor_username, target, timestamp, status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            action,
            entity_type,
            entity_id,
            legacy_actor,
            details,
            timestamp,
            actor_user_id,
            actor_username,
            target,
            timestamp,
            status,
        ),
    )
    conn.commit()
    conn.close()


def get_or_create_attendance_session(
    class_id,
    deadline_hour=8,
    deadline_minute=0,
    session_name="Default",
    subject_id=None,
):
    conn = get_connection()
    c = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute(
        """
        SELECT id FROM attendance_sessions
        WHERE class_id=? AND COALESCE(subject_id, 0)=COALESCE(?, 0)
          AND session_date=? AND session_name=?
        """,
        (class_id, subject_id, today, session_name),
    )
    row = c.fetchone()
    if row:
        conn.close()
        return row[0]

    c.execute(
        """
        INSERT INTO attendance_sessions (
            class_id, subject_id, session_date, session_name, start_time,
            deadline_hour, deadline_minute, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            class_id,
            subject_id,
            today,
            session_name,
            datetime.now().isoformat(),
            deadline_hour,
            deadline_minute,
            datetime.now().isoformat(),
        ),
    )
    conn.commit()
    session_id = c.lastrowid
    conn.close()
    return session_id


# --------------- Class CRUD ---------------

def create_class(class_name):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO classes (class_name, created_at) VALUES (?, ?)",
                  (class_name, datetime.now().isoformat()))
        conn.commit()
        class_id = c.lastrowid
    except sqlite3.IntegrityError:
        class_id = None
    conn.close()
    return class_id


def get_classes():
    conn = get_connection()
    df = pd.read_sql_query("SELECT id, class_name, created_at FROM classes ORDER BY class_name", conn)
    conn.close()
    return df


def ensure_default_class(class_name=DEFAULT_CLASS_NAME):
    """Create the demo class if needed and return its id."""
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id FROM classes WHERE class_name=?", (class_name,))
    row = c.fetchone()
    if row:
        conn.close()
        return row[0]

    c.execute(
        "INSERT INTO classes (class_name, created_at) VALUES (?, ?)",
        (class_name, datetime.now().isoformat()),
    )
    conn.commit()
    class_id = c.lastrowid
    conn.close()
    return class_id


def class_has_roster(class_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT 1 FROM class_students WHERE class_id=? LIMIT 1", (class_id,))
    has_roster = c.fetchone() is not None
    conn.close()
    return has_roster


def ensure_default_roster(class_id, existing_faces=None):
    """Populate a class with 30 demo students. Returns (added_count, skipped_count)."""
    if existing_faces is None:
        existing_faces = set()

    backup_sqlite_db(DB_PATH)
    conn = get_connection()
    c = conn.cursor()
    added = 0
    skipped = 0

    for mssv, full_name in DEFAULT_ROSTER:
        if not mssv or not full_name:
            skipped += 1
            continue

        assumed_db_key = full_name.replace(" ", "_")
        db_key_to_set = assumed_db_key if assumed_db_key in existing_faces else None

        c.execute("SELECT id, db_key FROM students WHERE mssv=?", (mssv,))
        row = c.fetchone()
        if row:
            student_id, current_db_key = row
            c.execute("UPDATE students SET full_name=? WHERE id=?", (full_name, student_id))
            if db_key_to_set and current_db_key != db_key_to_set:
                c.execute("UPDATE students SET db_key=? WHERE id=?", (db_key_to_set, student_id))
        else:
            c.execute(
                "INSERT INTO students (mssv, full_name, db_key) VALUES (?, ?, ?)",
                (mssv, full_name, db_key_to_set),
            )
            student_id = c.lastrowid

        c.execute(
            "INSERT OR IGNORE INTO class_students (class_id, student_id) VALUES (?, ?)",
            (class_id, student_id),
        )
        added += 1

    conn.commit()
    _sync_face_identities(conn)
    conn.close()
    write_audit_log(
        "roster.default_applied",
        entity_type="class",
        entity_id=str(class_id),
        details=f"added={added};skipped={skipped}",
    )
    return added, skipped


def _next_demo_mssv(cursor):
    cursor.execute("SELECT mssv FROM students WHERE mssv LIKE 'DEMO%'")
    used = {row[0] for row in cursor.fetchall()}
    idx = len(used) + 1
    while True:
        candidate = f"DEMO{idx:03d}"
        if candidate not in used:
            return candidate
        idx += 1


def ensure_student_in_class(class_id, full_name, db_key, mssv=None, joining_date=None):
    """Create/link a student and attach it to the selected class."""
    full_name = str(full_name).strip()
    db_key = str(db_key).strip()
    if not full_name or not db_key:
        return None

    backup_sqlite_db(DB_PATH)
    conn = get_connection()
    c = conn.cursor()
    effective_joining_date = (
        str(joining_date).strip() if joining_date and str(joining_date).strip() else datetime.now().strftime("%Y-%m-%d")
    )

    c.execute("SELECT id, mssv, joining_date FROM students WHERE db_key=?", (db_key,))
    row = c.fetchone()
    if row:
        student_id = row[0]
        c.execute("UPDATE students SET full_name=? WHERE id=?", (full_name, student_id))
        if joining_date and str(joining_date).strip():
            c.execute("UPDATE students SET joining_date=? WHERE id=?", (effective_joining_date, student_id))
        elif not row[2]:
            c.execute("UPDATE students SET joining_date=? WHERE id=?", (effective_joining_date, student_id))
    else:
        if not mssv:
            mssv = _next_demo_mssv(c)
        c.execute(
            """
            INSERT INTO students (mssv, full_name, db_key, joining_date)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(mssv) DO UPDATE SET
                full_name = EXCLUDED.full_name,
                db_key = EXCLUDED.db_key,
                joining_date = COALESCE(students.joining_date, EXCLUDED.joining_date)
            """,
            (mssv, full_name, db_key, effective_joining_date),
        )
        c.execute("SELECT id FROM students WHERE mssv=?", (mssv,))
        student_id = c.fetchone()[0]

    c.execute(
        "INSERT OR IGNORE INTO class_students (class_id, student_id) VALUES (?, ?)",
        (class_id, student_id),
    )
    conn.commit()
    _sync_face_identities(conn)
    conn.close()
    return student_id


def delete_class(class_id):
    backup_sqlite_db(DB_PATH)
    conn = get_connection()
    c = conn.cursor()
    c.execute("DELETE FROM class_students WHERE class_id=?", (class_id,))
    c.execute("DELETE FROM subjects WHERE class_id=?", (class_id,))
    c.execute("DELETE FROM calendar_events WHERE class_id=?", (class_id,))
    c.execute("DELETE FROM attendance WHERE class_id=?", (class_id,))
    c.execute("DELETE FROM classes WHERE id=?", (class_id,))
    conn.commit()
    conn.close()
    write_audit_log("class.deleted", entity_type="class", entity_id=str(class_id))


# --------------- Student / Roster ---------------

def upload_roster(class_id, df, existing_faces=None):
    """Import roster from DataFrame with columns 'MSSV' and 'FullName'.
    Returns (added_count, skipped_count).
    """
    valid, message = validate_roster_dataframe(df)
    if not valid:
        raise ValueError(message)

    if existing_faces is None:
        existing_faces = set()

    backup_sqlite_db(DB_PATH)
        
    conn = get_connection()
    c = conn.cursor()
    added = 0
    skipped = 0

    today_str = datetime.now().strftime("%Y-%m-%d")
    for _, row in df.iterrows():
        mssv = str(row.get("MSSV", "")).strip()
        # Fallback to 'Full Name' in case an older template is used
        full_name = str(row.get("FullName", row.get("Full Name", ""))).strip()
        raw_join = str(row.get("JoiningDate", row.get("joining_date", "")) or "").strip()
        join_val = raw_join if raw_join and raw_join.lower() != "nan" else today_str

        if not mssv or not full_name:
            skipped += 1
            continue

        assumed_db_key = full_name.replace(" ", "_")
        db_key_to_set = assumed_db_key if assumed_db_key in existing_faces else None

        # Insert or update student (to allow correcting names in roster)
        c.execute("""
            INSERT INTO students (mssv, full_name, db_key, joining_date)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(mssv) DO UPDATE SET
                full_name = EXCLUDED.full_name,
                joining_date = COALESCE(students.joining_date, EXCLUDED.joining_date)
        """, (mssv, full_name, db_key_to_set, join_val))
        
        # If we successfully found a key (e.g. from existing face data), 
        # ensure it's linked
        if db_key_to_set:
            c.execute("UPDATE students SET db_key=? WHERE mssv=?", (db_key_to_set, mssv))

        # Get student_id
        c.execute("SELECT id FROM students WHERE mssv=?", (mssv,))
        student_id = c.fetchone()[0]

        # Link to class
        c.execute("INSERT OR IGNORE INTO class_students (class_id, student_id) VALUES (?, ?)",
                  (class_id, student_id))
        added += 1

    conn.commit()
    _sync_face_identities(conn)
    conn.close()
    write_audit_log(
        "roster.imported",
        entity_type="class",
        entity_id=str(class_id),
        details=f"added={added};skipped={skipped}",
    )
    return added, skipped


def validate_roster_dataframe(df):
    required_id = "MSSV"
    name_options = {"FullName", "Full Name"}
    columns = set(df.columns)
    if required_id not in columns:
        return False, "Roster is missing required 'MSSV' column."
    if not columns.intersection(name_options):
        return False, "Roster is missing required 'FullName' or 'Full Name' column."
    if df.empty:
        return False, "Roster contains no students."
    return True, "OK"


def get_class_roster(class_id):
    """Get all students in a class."""
    conn = get_connection()
    query = '''
        SELECT s.id, s.mssv, s.full_name, s.db_key, s.joining_date
        FROM students s
        JOIN class_students cs ON s.id = cs.student_id
        WHERE cs.class_id = ?
        ORDER BY s.full_name
    '''
    df = pd.read_sql_query(query, conn, params=(class_id,))
    conn.close()
    return df


def get_class_db_keys(class_id):
    """Get linked face database keys for students in a class."""
    conn = get_connection()
    c = conn.cursor()
    c.execute(
        """
        SELECT s.db_key
        FROM students s
        JOIN class_students cs ON s.id = cs.student_id
        WHERE cs.class_id = ?
          AND s.db_key IS NOT NULL
          AND TRIM(s.db_key) != ''
        """,
        (class_id,),
    )
    keys = {row[0] for row in c.fetchall()}
    conn.close()
    return keys


def get_all_students():
    """Get all students."""
    conn = get_connection()
    df = pd.read_sql_query("SELECT id, mssv, full_name, db_key FROM students ORDER BY full_name", conn)
    conn.close()
    return df


def link_student_face(mssv, db_key):
    """Link a student MSSV to a face database key."""
    backup_sqlite_db(DB_PATH)
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE students SET db_key=? WHERE mssv=?", (db_key, mssv))
    conn.commit()
    _sync_face_identities(conn)
    conn.close()
    write_audit_log(
        "student.face_linked",
        entity_type="student",
        entity_id=mssv,
        details=f"db_key={db_key}",
    )


def get_student_by_db_key(db_key):
    """Get student info from face db key."""
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT mssv, full_name FROM students WHERE db_key=?", (db_key,))
    row = c.fetchone()
    conn.close()
    if row:
        return {"mssv": row[0], "full_name": row[1]}
    return None


# --------------- Attendance ---------------

def log_attendance(db_key, class_id, confidence, deadline_hour=8, deadline_minute=0, subject_id=None):
    """Log attendance for a student. Only once per class/subject per day.
    Returns (logged: bool, status: str).
    """
    conn = get_connection()
    c = conn.cursor()

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")

    session_id = get_or_create_attendance_session(
        class_id, deadline_hour, deadline_minute, subject_id=subject_id
    )

    c.execute("SELECT id FROM students WHERE db_key=?", (db_key,))
    student_row = c.fetchone()
    student_id = student_row[0] if student_row else None

    c.execute(
        """
        SELECT id FROM attendance
        WHERE student_db_key=? AND class_id=? AND COALESCE(subject_id, 0)=COALESCE(?, 0) AND date=?
        """,
        (db_key, class_id, subject_id, today),
    )
    if c.fetchone() is not None:
        conn.close()
        return False, None  # Already attended

    # Direct rejection if the same student was recently marked PRESENT/LATE at another class/location
    conflict_row = c.execute(
        "SELECT value FROM system_policies WHERE key = 'duplicate_conflict_minutes'"
    ).fetchone()
    try:
        conflict_mins = int(conflict_row[0]) if conflict_row else 60
    except (TypeError, ValueError):
        conflict_mins = 60
    if conflict_mins > 0:
        other_rows = c.execute(
            """
            SELECT a.class_id, COALESCE(cl.class_name, ''), a.timestamp, a.status
            FROM attendance a
            LEFT JOIN classes cl ON cl.id = a.class_id
            WHERE (a.student_db_key = ? OR (? IS NOT NULL AND a.student_id = ?))
              AND a.class_id != ?
              AND a.date = ?
              AND a.status IN ('PRESENT', 'LATE')
            ORDER BY a.timestamp DESC
            """,
            (db_key, student_id, student_id, class_id, today),
        ).fetchall()
        for other_cid, other_cname, other_ts, other_st in other_rows:
            try:
                other_dt = datetime.fromisoformat(str(other_ts))
                diff_mins = abs((now - other_dt).total_seconds()) / 60.0
            except Exception:
                diff_mins = 0.0
            if diff_mins <= conflict_mins:
                conn.close()
                write_audit_log(
                    "attendance.duplicate_location_rejected",
                    entity_type="attendance",
                    entity_id=db_key,
                    details=(
                        f"rejected_class_id={class_id};existing_class_id={other_cid}({other_cname});"
                        f"existing_status={other_st};diff_mins={diff_mins:.1f}"
                    ),
                )
                return False, "REJECT_DUPLICATE_LOCATION"

    # Determine status based on deadline
    deadline = time(hour=deadline_hour, minute=deadline_minute).isoformat()
    current_time = now.time().isoformat()
    status = "PRESENT" if current_time <= deadline else "LATE"

    c.execute(
        """
        INSERT INTO attendance (
            student_db_key, class_id, subject_id, date, timestamp, confidence,
            status, session_id, student_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            db_key,
            class_id,
            subject_id,
            today,
            now.isoformat(),
            confidence,
            status,
            session_id,
            student_id,
        ),
    )
    conn.commit()
    conn.close()
    write_audit_log(
        "attendance.logged",
        entity_type="attendance",
        entity_id=db_key,
        details=f"class_id={class_id};subject_id={subject_id};session_id={session_id};confidence={confidence}",
    )
    return True, status


def record_recognition_event(
    class_id,
    student_db_key,
    decision,
    confidence,
    distance=None,
    gap=None,
    session_id=None,
    liveness_score=None,
    liveness_label=None,
    attack_type=None,
    liveness_reasons=None,
    recognition_score=None,
    live_score=None,
    print_score=None,
    replay_score=None,
    spoof_score=None,
    attendance_logged=0,
):
    if session_id is None and class_id is not None:
        session_id = get_or_create_attendance_session(class_id)
    if isinstance(liveness_reasons, (list, tuple)):
        liveness_reasons = json.dumps(list(liveness_reasons), ensure_ascii=True)
    if recognition_score is None:
        recognition_score = confidence
    conn = get_connection()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO recognition_events (
            class_id, session_id, student_db_key, decision,
            confidence, distance, gap, created_at,
            liveness_score, liveness_label, attack_type,
            liveness_reasons, recognition_score,
            live_score, print_score, replay_score, spoof_score,
            attendance_logged
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            class_id,
            session_id,
            student_db_key,
            decision,
            confidence,
            distance,
            gap,
            datetime.now().isoformat(),
            liveness_score,
            liveness_label,
            attack_type,
            liveness_reasons,
            recognition_score,
            live_score,
            print_score,
            replay_score,
            spoof_score,
            attendance_logged,
        ),
    )
    conn.commit()
    conn.close()


def get_recognition_stats(class_id=None, limit=50):
    conn = get_connection()
    if class_id is None:
        query = """
            SELECT decision, COUNT(*) AS count, AVG(confidence) AS avg_confidence
            FROM recognition_events
            GROUP BY decision
            ORDER BY count DESC
            LIMIT ?
        """
        df = pd.read_sql_query(query, conn, params=(limit,))
    else:
        query = """
            SELECT decision, COUNT(*) AS count, AVG(confidence) AS avg_confidence
            FROM recognition_events
            WHERE class_id=?
            GROUP BY decision
            ORDER BY count DESC
            LIMIT ?
        """
        df = pd.read_sql_query(query, conn, params=(class_id, limit))
    conn.close()
    return df


def get_recent_audit_logs(limit=20):
    conn = get_connection()
    df = pd.read_sql_query(
        """
        SELECT
            COALESCE(timestamp, created_at) AS timestamp,
            created_at,
            action,
            target,
            entity_type,
            entity_id,
            actor_user_id,
            actor_username,
            actor,
            status,
            details
        FROM audit_logs
        ORDER BY id DESC
        LIMIT ?
        """,
        conn,
        params=(limit,),
    )
    conn.close()
    return df


def get_attended_today_for_class(class_id, subject_id=None):
    """Get set of db_keys that already attended today for a class/subject."""
    conn = get_connection()
    c = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute(
        """
        SELECT student_db_key FROM attendance
        WHERE class_id=? AND COALESCE(subject_id, 0)=COALESCE(?, 0) AND date=?
        """,
        (class_id, subject_id, today),
    )
    attended = {row[0] for row in c.fetchall()}
    conn.close()
    return attended


def get_full_attendance(class_id, deadline_hour=8, deadline_minute=0, subject_id=None):
    """Get full class roster with attendance status for a class/subject.
    Returns DataFrame with: MSSV, Full Name, Time, Status
    """
    conn = get_connection()
    today = datetime.now().strftime("%Y-%m-%d")

    query = '''
        SELECT
            s.mssv AS "MSSV",
            s.full_name AS "Full Name",
            s.db_key,
            a.timestamp,
            a.status
        FROM students s
        JOIN class_students cs ON s.id = cs.student_id
        LEFT JOIN attendance a ON a.student_db_key = s.db_key
                                AND a.class_id = ?
                                AND COALESCE(a.subject_id, 0) = COALESCE(?, 0)
                                AND a.date = ?
        WHERE cs.class_id = ?
        ORDER BY s.full_name
    '''
    df = pd.read_sql_query(query, conn, params=(class_id, subject_id, today, class_id))
    conn.close()

    # Build display columns
    rows = []
    from datetime import time
    deadline_time = time(hour=deadline_hour, minute=deadline_minute)
    
    for _, row in df.iterrows():
        mssv = row["MSSV"]
        name = row["Full Name"]
        db_key = row["db_key"]

        if db_key is None or db_key == "":
            status = "UNKNOWN"
            time_str = "--:--:--"
        elif row["timestamp"] is None:
            status = "ABSENT"
            time_str = "--:--:--"
        else:
            try:
                ts = datetime.fromisoformat(row["timestamp"])
                time_str = ts.strftime("%H:%M:%S")
                # Dynamically calculate status instead of relying purely on DB
                if ts.time() <= deadline_time:
                    status = "PRESENT"
                else:
                    status = "LATE"
            except Exception:
                time_str = "--:--:--"
                status = row["status"]

        rows.append({
            "MSSV": mssv,
            "Full Name": name,
            "Time": time_str,
            "Status": status
        })

    return pd.DataFrame(rows)


def get_today_log_for_class(class_id):
    """Get only attended records for today (simple log)."""
    conn = get_connection()
    today = datetime.now().strftime("%Y-%m-%d")
    query = """SELECT student_db_key, timestamp, confidence, status
               FROM attendance WHERE class_id=? AND date=?"""
    df = pd.read_sql_query(query, conn, params=(class_id, today))
    conn.close()
    return df


def export_csv(class_id=None, export_path="app/attendance_export.csv", subject_id=None):
    conn = get_connection()
    if class_id:
        today = datetime.now().strftime("%Y-%m-%d")
        if subject_id is not None:
            query = '''
                SELECT s.mssv, s.full_name, a.timestamp, a.confidence, a.status
                FROM attendance a
                LEFT JOIN students s ON a.student_db_key = s.db_key
                WHERE a.class_id = ? AND a.subject_id = ? AND a.date = ?
            '''
            df = pd.read_sql_query(query, conn, params=(class_id, subject_id, today))
        else:
            query = '''
                SELECT s.mssv, s.full_name, a.timestamp, a.confidence, a.status
                FROM attendance a
                LEFT JOIN students s ON a.student_db_key = s.db_key
                WHERE a.class_id = ? AND a.date = ?
            '''
            df = pd.read_sql_query(query, conn, params=(class_id, today))
    else:
        df = pd.read_sql_query("SELECT * FROM attendance", conn)
    df.to_csv(export_path, index=False)
    conn.close()
    write_audit_log(
        "report.exported",
        entity_type="class" if class_id else "attendance",
        entity_id=str(class_id) if class_id else None,
        details=f"path={export_path};subject_id={subject_id};rows={len(df)}",
    )
    return export_path


def clear_attendance(class_id=None, subject_id=None):
    backup_sqlite_db(DB_PATH)
    conn = get_connection()
    c = conn.cursor()
    if class_id:
        today = datetime.now().strftime("%Y-%m-%d")
        if subject_id is not None:
            c.execute("DELETE FROM attendance WHERE class_id=? AND subject_id=? AND date=?", (class_id, subject_id, today))
        else:
            c.execute("DELETE FROM attendance WHERE class_id=? AND date=?", (class_id, today))
    else:
        c.execute("DELETE FROM attendance")
    conn.commit()
    conn.close()
    write_audit_log(
        "attendance.cleared",
        entity_type="class" if class_id else "attendance",
        entity_id=str(class_id) if class_id else None,
    )


init_db()
