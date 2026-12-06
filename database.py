import sqlite3
from pathlib import Path
from config import Config

DEPARTMENTS = {
    "Electrical": "Electrical Department",
    "Plumbing": "Plumbing & Water Department",
    "IT": "IT & Network Department",
    "Civil": "Civil & Infrastructure Department",
    "Housekeeping": "Housekeeping Department",
    "Security": "Security Department",
    "Transport": "Transport Department",
    "General": "General Administration",
}

def get_db():
    db_path = Path(Config.DATABASE)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student','faculty','department','admin')),
            department_id INTEGER,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(department_id) REFERENCES departments(id)
        );
        CREATE TABLE IF NOT EXISTS complaints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            location TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'Normal',
            photo_filename TEXT,
            status TEXT NOT NULL DEFAULT 'Pending',
            reporter_id INTEGER NOT NULL,
            department_id INTEGER NOT NULL,
            assigned_to INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(reporter_id) REFERENCES users(id),
            FOREIGN KEY(department_id) REFERENCES departments(id),
            FOREIGN KEY(assigned_to) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS complaint_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            complaint_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            note TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(complaint_id) REFERENCES complaints(id),
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """)
        for code, name in DEPARTMENTS.items():
            conn.execute(
                "INSERT OR IGNORE INTO departments(code, name) VALUES (?, ?)",
                (code, name)
            )
