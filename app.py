"""Single-file localhost OSEMS (HTML + CSS + JS + Python HTTP server + SQLite)."""

from datetime import datetime, timedelta
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = 8080
DB_PATH = Path(__file__).resolve().parent / "osems_local.db"
DEFAULT_INSTITUTION = "Greenfield Institute of Technology"
ALL_INSTITUTIONS = "All Institutions"
PASS_PERCENTAGE = 40.0


def hash_password(password: str, salt: str | None = None) -> str:
    if salt is None:
        salt = os.urandom(16).hex()
    digest = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return f"{salt}:{digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if ":" not in stored_hash:
        return False
    salt, expected = stored_hash.split(":", 1)
    actual = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return actual == expected


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institution_name TEXT NOT NULL,
                student_id TEXT NOT NULL,
                student_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student',
                ip_address TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(institution_name COLLATE NOCASE, student_id COLLATE NOCASE)
            );

            CREATE TABLE IF NOT EXISTS exams (
                exam_id INTEGER PRIMARY KEY AUTOINCREMENT,
                institution_name TEXT NOT NULL,
                subject_name TEXT NOT NULL,
                exam_date TEXT NOT NULL,
                exam_time TEXT NOT NULL,
                questions_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS submissions (
                submission_id INTEGER PRIMARY KEY AUTOINCREMENT,
                institution_name TEXT NOT NULL,
                student_id TEXT NOT NULL,
                exam_id INTEGER NOT NULL,
                answers_json TEXT NOT NULL,
                submission_time TEXT NOT NULL,
                marks INTEGER NOT NULL,
                status TEXT NOT NULL,
                ip_address TEXT DEFAULT '',
                UNIQUE(institution_name COLLATE NOCASE, student_id COLLATE NOCASE, exam_id)
            );

            CREATE TABLE IF NOT EXISTS results (
                result_id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id INTEGER NOT NULL UNIQUE,
                institution_name TEXT NOT NULL,
                student_id TEXT NOT NULL,
                exam_id INTEGER NOT NULL,
                marks INTEGER NOT NULL,
                total_marks INTEGER NOT NULL,
                percentage REAL NOT NULL,
                status TEXT NOT NULL,
                ip_address TEXT DEFAULT '',
                evaluated_at TEXT NOT NULL
            );
            """
        )

        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            now_str = datetime.now().isoformat(timespec="seconds")
            conn.executemany(
                """
                INSERT INTO users (institution_name, student_id, student_name, password_hash, role, ip_address, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (DEFAULT_INSTITUTION, "STU101", "Aarav Sharma", hash_password("pass123"), "student", "127.0.0.1", now_str),
                    (DEFAULT_INSTITUTION, "STU102", "Priya Nair", hash_password("pass123"), "student", "127.0.0.1", now_str),
                ],
            )

        if conn.execute("SELECT COUNT(*) FROM exams").fetchone()[0] == 0:
            exam_date = (datetime.now().date() + timedelta(days=2)).strftime("%Y-%m-%d")
            sample_questions = [
                {
                    "id": 1,
                    "question_text": "Which data structure works on First-In, First-Out (FIFO)?",
                    "options": ["Stack", "Queue", "Tree", "Graph"],
                    "correct_option": 1,
                },
                {
                    "id": 2,
                    "question_text": "What is the time complexity of binary search on a sorted list?",
                    "options": ["O(n)", "O(n^2)", "O(log n)", "O(1)"],
                    "correct_option": 2,
                },
                {
                    "id": 3,
                    "question_text": "Which SQL constraint uniquely identifies each row in a table?",
                    "options": ["FOREIGN KEY", "CHECK", "PRIMARY KEY", "DEFAULT"],
                    "correct_option": 2,
                },
                {
                    "id": 4,
                    "question_text": "Which HTTP status code means a resource was created?",
                    "options": ["200", "201", "400", "404"],
                    "correct_option": 1,
                },
                {
                    "id": 5,
                    "question_text": "Which built-in Python module provides SHA-256 password hashing?",
                    "options": ["sqlite3", "hashlib", "datetime", "json"],
                    "correct_option": 1,
                },
            ]
            conn.execute(
                """
                INSERT INTO exams (institution_name, subject_name, exam_date, exam_time, questions_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (DEFAULT_INSTITUTION, "Computer Science Fundamentals", exam_date, "10:00-11:00", json.dumps(sample_questions)),
            )

        conn.commit()
    finally:
        conn.close()


def parse_exam_slot(exam_date: str, exam_time: str):
    date_obj = datetime.strptime(exam_date.strip(), "%Y-%m-%d").date()
    clean_time = exam_time.replace(" ", "")
    if "-" not in clean_time:
        raise ValueError("Invalid exam_time. Use HH:MM-HH:MM (e.g. 10:00-11:00).")
    start_str, end_str = clean_time.split("-", 1)
    start_t = datetime.strptime(start_str, "%H:%M").time()
    end_t = datetime.strptime(end_str, "%H:%M").time()
    start_dt = datetime.combine(date_obj, start_t)
    end_dt = datetime.combine(date_obj, end_t)
    if end_dt <= start_dt:
        raise ValueError("End time must be after start time.")
    return start_dt, end_dt, f"{start_t.strftime('%H:%M')}-{end_t.strftime('%H:%M')}"


def normalize_correct_option(value) -> int:
    if isinstance(value, str):
        letter_map = {"A": 0, "B": 1, "C": 2, "D": 3}
        upper = value.strip().upper()
        if upper in letter_map:
            return letter_map[upper]
        if upper.isdigit():
            value = int(upper)
        else:
            raise ValueError("correct_option must be 0-3 or A-D.")
    if value not in (0, 1, 2, 3):
        raise ValueError("correct_option must be between 0 and 3.")
    return int(value)


def get_schedule_status(exam_date: str) -> str:
    today = datetime.now().date()
    exam_d = datetime.strptime(exam_date, "%Y-%m-%d").date()
    if exam_d > today:
        return "Upcoming"
    if exam_d == today:
        return "Today"
    return "Past"


def format_exam_row(row, include_answers: bool = False, submitted_ids: set | None = None) -> dict:
    raw_questions = json.loads(row["questions_json"])
    questions = []
    for idx, q in enumerate(raw_questions, start=1):
        item = {
            "id": q.get("id", idx),
            "question_text": q["question_text"],
            "options": q["options"],
        }
        if include_answers:
            item["correct_option"] = q["correct_option"]
        questions.append(item)

    return {
        "exam_id": row["exam_id"],
        "institution_name": row["institution_name"],
        "subject_name": row["subject_name"],
        "exam_date": row["exam_date"],
        "exam_time": row["exam_time"],
        "schedule_status": get_schedule_status(row["exam_date"]),
        "question_count": len(questions),
        "questions": questions,
        "already_submitted": bool(submitted_ids and row["exam_id"] in submitted_ids),
    }


def find_student(conn: sqlite3.Connection, student_id: str, institution_name: str | None = None):
    if institution_name and institution_name.strip():
        row = conn.execute(
            """
            SELECT * FROM users
            WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))
              AND LOWER(TRIM(institution_name)) = LOWER(TRIM(?))
            """,
            (student_id, institution_name),
        ).fetchone()
        if not row:
            raise LookupError(f"No user found with ID '{student_id}' at '{institution_name}'.")
        return row

    rows = conn.execute(
        "SELECT * FROM users WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))",
        (student_id,),
    ).fetchall()
    if not rows:
        raise LookupError(f"No user found with Student ID '{student_id}'.")
    if len(rows) > 1:
        names = ", ".join(r["institution_name"] for r in rows)
        raise RuntimeError(f"Multiple institutions have ID '{student_id}' ({names}). Please specify institution_name.")
    return rows[0]


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>OSEMS — Online School Examination Management System</title>
  <style>
    :root {
      --bg: #f3f6fb;
      --surface: #ffffff;
      --surface-alt: #f8fafc;
      --border: #dce3ee;
      --text: #16243b;
      --muted: #5b6b84;
      --primary: #1d4ed8;
      --primary-dark: #1e3a8a;
      --primary-soft: #eff6ff;
      --success: #047857;
      --success-bg: #ecfdf5;
      --success-border: #a7f3d0;
      --warning: #b45309;
      --warning-bg: #fffbeb;
      --warning-border: #fde68a;
      --danger: #b91c1c;
      --danger-bg: #fef2f2;
      --danger-border: #fecaca;
      --radius: 12px;
      --shadow: 0 4px 18px rgba(15, 23, 42, 0.06);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .hidden { display: none !important; }
    .container { width: min(1140px, 94vw); margin: 0 auto; }
    .topbar {
      background: linear-gradient(135deg, #132a4a 0%, #1d4ed8 100%);
      color: #ffffff;
      padding: 1rem 0;
      box-shadow: 0 4px 14px rgba(19, 42, 74, 0.22);
    }
    .topbar-inner {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
    }
    .brand { display: flex; align-items: center; gap: 0.9rem; }
    .brand-badge {
      background: rgba(255, 255, 255, 0.16);
      border: 1px solid rgba(255, 255, 255, 0.35);
      border-radius: 10px;
      padding: 0.45rem 0.75rem;
      font-weight: 800;
      letter-spacing: 0.06em;
      font-size: 0.95rem;
    }
    .brand h1 { margin: 0; font-size: 1.15rem; font-weight: 700; }
    .subtitle { margin: 0.1rem 0 0; font-size: 0.82rem; color: rgba(255, 255, 255, 0.82); }
    .topbar-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 0.75rem; }
    .ip-pill {
      background: rgba(255, 255, 255, 0.14);
      border: 1px solid rgba(255, 255, 255, 0.28);
      border-radius: 999px;
      padding: 0.3rem 0.75rem;
      font-size: 0.78rem;
      font-weight: 600;
      color: #ffffff;
      font-variant-numeric: tabular-nums;
    }
    .mode-switch {
      display: inline-flex;
      background: rgba(15, 23, 42, 0.28);
      padding: 0.22rem;
      border-radius: 10px;
      gap: 0.25rem;
    }
    .mode-btn {
      border: none;
      background: transparent;
      color: rgba(255, 255, 255, 0.86);
      padding: 0.45rem 0.85rem;
      border-radius: 8px;
      font-weight: 600;
      font-size: 0.85rem;
      cursor: pointer;
    }
    .mode-btn.active { background: #ffffff; color: var(--primary-dark); }
    .user-pill {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      background: rgba(255, 255, 255, 0.14);
      border: 1px solid rgba(255, 255, 255, 0.25);
      border-radius: 10px;
      padding: 0.35rem 0.65rem;
    }
    .user-pill-info { display: flex; flex-direction: column; font-size: 0.78rem; line-height: 1.25; }
    .user-pill .btn-outline { color: #ffffff; border-color: rgba(255, 255, 255, 0.5); background: transparent; }
    .main-content { padding: 1.6rem 0 3rem; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.4rem;
      box-shadow: var(--shadow);
    }
    .stack-md { display: flex; flex-direction: column; gap: 1rem; margin-top: 1rem; }
    .stack-lg { display: flex; flex-direction: column; gap: 1.35rem; }
    .alert {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      padding: 0.85rem 1.1rem;
      border-radius: 10px;
      margin-bottom: 1.2rem;
      font-weight: 500;
      border: 1px solid transparent;
    }
    .alert-success { background: var(--success-bg); color: var(--success); border-color: var(--success-border); }
    .alert-error { background: var(--danger-bg); color: var(--danger); border-color: var(--danger-border); }
    .alert-info { background: var(--primary-soft); color: var(--primary-dark); border-color: #bfdbfe; }
    .alert-warning { background: var(--warning-bg); color: var(--warning); border-color: var(--warning-border); }
    .alert-close { border: none; background: transparent; font-size: 1.25rem; line-height: 1; cursor: pointer; color: inherit; }
    .auth-layout { display: grid; grid-template-columns: 1fr 1.15fr; gap: 1.5rem; align-items: start; }
    .eyebrow {
      display: inline-block;
      font-size: 0.74rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--primary);
      margin-bottom: 0.35rem;
    }
    .auth-intro h2 { margin: 0 0 0.6rem; font-size: 1.5rem; }
    .demo-box {
      margin-top: 1.25rem;
      padding: 1rem;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 10px;
    }
    .demo-box h3 { margin: 0 0 0.35rem; font-size: 0.95rem; }
    .chip-row { display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 0.65rem 0; }
    .chip-btn {
      border: 1px solid #cbd5e1;
      background: #ffffff;
      color: var(--text);
      border-radius: 999px;
      padding: 0.35rem 0.75rem;
      font-size: 0.8rem;
      font-weight: 600;
      cursor: pointer;
    }
    .chip-btn:hover { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }
    .small-note { font-size: 0.82rem; margin-bottom: 0; }
    .tab-bar {
      display: grid;
      grid-template-columns: 1fr 1fr;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 0.25rem;
      margin-bottom: 1.2rem;
    }
    .tab-btn {
      border: none;
      background: transparent;
      padding: 0.6rem 0.75rem;
      border-radius: 8px;
      font-weight: 600;
      color: var(--muted);
      cursor: pointer;
    }
    .tab-btn.active { background: var(--surface); color: var(--primary); box-shadow: 0 1px 4px rgba(15, 23, 42, 0.08); }
    .subnav-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.75rem; margin-bottom: 1.25rem; }
    .subnav-tabs { display: flex; gap: 0.5rem; }
    .subnav-btn {
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      padding: 0.55rem 1rem;
      border-radius: 9px;
      font-weight: 600;
      cursor: pointer;
    }
    .subnav-btn.active { background: var(--primary); border-color: var(--primary); color: #ffffff; }
    .form-stack { display: flex; flex-direction: column; gap: 1rem; }
    .form-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.9rem; }
    .form-grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.9rem; }
    .field { display: flex; flex-direction: column; gap: 0.35rem; }
    .field label { font-size: 0.85rem; font-weight: 600; color: var(--text); }
    .req { color: var(--danger); }
    .muted { color: var(--muted); font-weight: 400; }
    .field input, .field select, .inline-controls select {
      width: 100%;
      padding: 0.62rem 0.75rem;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      font-size: 0.93rem;
      font-family: inherit;
      background: #ffffff;
      color: var(--text);
    }
    .field-hint { font-size: 0.78rem; color: var(--muted); }
    .input-with-chip { display: flex; gap: 0.5rem; align-items: center; }
    .input-with-chip input { flex: 1; }
    .btn {
      border: none;
      border-radius: 8px;
      padding: 0.65rem 1.1rem;
      font-size: 0.92rem;
      font-weight: 600;
      cursor: pointer;
    }
    .btn-sm { padding: 0.44rem 0.85rem; font-size: 0.83rem; }
    .btn-block { width: 100%; }
    .btn-primary { background: var(--primary); color: #ffffff; }
    .btn-primary:hover { background: var(--primary-dark); }
    .btn-outline { background: #ffffff; color: var(--text); border: 1px solid #cbd5e1; }
    .btn-outline:hover { border-color: var(--primary); color: var(--primary); }
    .btn-danger-outline { background: #ffffff; color: var(--danger); border: 1px solid var(--danger-border); }
    .badge { display: inline-flex; align-items: center; padding: 0.22rem 0.6rem; border-radius: 999px; font-size: 0.75rem; font-weight: 700; }
    .badge-success { background: var(--success-bg); color: var(--success); border: 1px solid var(--success-border); }
    .badge-danger { background: var(--danger-bg); color: var(--danger); border: 1px solid var(--danger-border); }
    .badge-warning { background: var(--warning-bg); color: var(--warning); border: 1px solid var(--warning-border); }
    .badge-info { background: var(--primary-soft); color: var(--primary-dark); border: 1px solid #bfdbfe; }
    .badge-neutral { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }
    .section-header { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 0.9rem; margin-bottom: 1rem; }
    .section-header.compact { margin-bottom: 0.75rem; }
    .section-header h2 { margin: 0 0 0.2rem; font-size: 1.2rem; }
    .section-header p { margin: 0; font-size: 0.9rem; }
    .inline-controls { display: flex; align-items: center; gap: 0.5rem; }
    .card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 1rem; }
    .exam-card { display: flex; flex-direction: column; justify-content: space-between; gap: 0.9rem; }
    .exam-card-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 0.5rem; }
    .exam-card h3 { margin: 0.25rem 0 0.35rem; font-size: 1.08rem; }
    .exam-meta { display: flex; flex-direction: column; gap: 0.25rem; font-size: 0.86rem; color: var(--muted); }
    .exam-card-actions { display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; padding-top: 0.65rem; border-top: 1px solid var(--border); }
    .exam-runner-header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 1rem; margin-bottom: 1rem; }
    .exam-runner-header h2 { margin: 0.15rem 0; }
    .question-stack { display: flex; flex-direction: column; gap: 1rem; }
    .question-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 1.15rem; box-shadow: var(--shadow); }
    .question-card.unanswered-highlight { border-color: var(--warning); background: #fffdf5; }
    .question-title { margin: 0 0 0.8rem; font-size: 1rem; font-weight: 600; }
    .options-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.6rem; }
    .option-label {
      display: flex;
      align-items: center;
      gap: 0.55rem;
      padding: 0.65rem 0.8rem;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      cursor: pointer;
      background: var(--surface-alt);
    }
    .option-label:hover { border-color: var(--primary); background: var(--primary-soft); }
    .questions-builder-header { display: flex; align-items: center; justify-content: space-between; border-top: 1px solid var(--border); padding-top: 1rem; }
    .questions-builder-header h3 { margin: 0; font-size: 1rem; }
    .builder-q-card { background: var(--surface-alt); border: 1px solid var(--border); border-radius: 10px; padding: 1rem; display: flex; flex-direction: column; gap: 0.75rem; }
    .builder-q-head { display: flex; align-items: center; justify-content: space-between; }
    .form-actions { display: flex; justify-content: flex-end; padding-top: 0.5rem; }
    .result-spotlight { border-left: 5px solid var(--primary); }
    .result-spotlight.pass { border-left-color: var(--success); }
    .result-spotlight.fail { border-left-color: var(--danger); }
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 0.9rem; }
    .kpi-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 1rem 1.1rem; box-shadow: var(--shadow); }
    .kpi-label { font-size: 0.78rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }
    .kpi-value { margin-top: 0.3rem; font-size: 1.55rem; font-weight: 800; color: var(--text); font-variant-numeric: tabular-nums; }
    .notifications-list { display: flex; flex-direction: column; gap: 0.65rem; }
    .notif-item { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.75rem; padding: 0.75rem 0.95rem; border: 1px solid var(--border); border-radius: 10px; background: var(--surface-alt); }
    .filter-bar { display: grid; grid-template-columns: 1fr 1fr 1fr auto; gap: 0.75rem; align-items: end; margin-bottom: 1rem; }
    .filter-actions { display: flex; gap: 0.45rem; }
    .table-wrap { overflow-x: auto; }
    .data-table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    .data-table th, .data-table td { text-align: left; padding: 0.7rem 0.75rem; border-bottom: 1px solid var(--border); white-space: nowrap; }
    .data-table th { background: var(--surface-alt); color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; }
    .empty-state { text-align: center; padding: 1.8rem 1rem; color: var(--muted); background: var(--surface-alt); border: 1px dashed var(--border); border-radius: 10px; }
    @media (max-width: 820px) {
      .auth-layout, .form-grid-2, .form-grid-3, .options-list, .filter-bar { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="container topbar-inner">
      <div class="brand">
        <div class="brand-badge">OSEMS</div>
        <div>
          <h1>Online School Examination Management System</h1>
          <p class="subtitle">Multi-Institution Assessment, Auto-Grading &amp; Academic Reporting</p>
        </div>
      </div>
      <div class="topbar-controls">
        <span id="client-ip-badge" class="ip-pill" title="Detected Client IP Address">IP: detecting...</span>
        <div class="mode-switch" role="tablist" aria-label="Portal Mode">
          <button id="mode-student-btn" class="mode-btn active" type="button">Student Portal</button>
          <button id="mode-admin-btn" class="mode-btn" type="button">Demo Teacher/Admin View</button>
        </div>
        <div id="user-pill" class="user-pill hidden">
          <div class="user-pill-info">
            <strong id="pill-name"></strong>
            <span id="pill-meta"></span>
          </div>
          <button id="logout-btn" class="btn btn-outline btn-sm" type="button">Logout</button>
        </div>
      </div>
    </div>
  </header>

  <main class="container main-content">
    <div id="global-alert" class="alert hidden" role="alert">
      <span id="global-alert-text"></span>
      <button id="global-alert-close" class="alert-close" type="button" aria-label="Dismiss">&times;</button>
    </div>

    <section id="student-portal-section">
      <div id="auth-view" class="auth-layout">
        <div class="card auth-intro">
          <span class="eyebrow">Academic Portal</span>
          <h2>Welcome to OSEMS</h2>
          <p>
            Students from <strong>Greenfield Institute of Technology</strong> or any external
            school/college can register, take scheduled MCQ examinations, and receive instant
            auto-graded results.
          </p>
          <div class="demo-box">
            <h3>Quick Viva Demo Accounts</h3>
            <p class="muted">Click to auto-fill credentials (password: <code>pass123</code>):</p>
            <div class="chip-row">
              <button type="button" class="chip-btn" data-demo-id="STU101" data-demo-pass="pass123" data-demo-inst="Greenfield Institute of Technology">
                Aarav Sharma (STU101)
              </button>
              <button type="button" class="chip-btn" data-demo-id="STU102" data-demo-pass="pass123" data-demo-inst="Greenfield Institute of Technology">
                Priya Nair (STU102)
              </button>
            </div>
            <p class="muted small-note">
              Need to create exams or inspect reports? Switch to
              <strong>Demo Teacher/Admin View</strong> in the header anytime.
            </p>
          </div>
        </div>

        <div class="card auth-card">
          <div class="tab-bar">
            <button id="tab-login-btn" class="tab-btn active" type="button">Student Login</button>
            <button id="tab-register-btn" class="tab-btn" type="button">New Student Registration</button>
          </div>

          <form id="login-form" class="form-stack" novalidate>
            <div class="field">
              <label for="login-student-id">Student ID <span class="req">*</span></label>
              <input id="login-student-id" type="text" placeholder="e.g., STU101" required />
            </div>
            <div class="field">
              <label for="login-password">Password <span class="req">*</span></label>
              <input id="login-password" type="password" placeholder="Enter your password" required />
            </div>
            <div class="field">
              <label for="login-institution">Institution Name <span class="muted">(optional, for disambiguation)</span></label>
              <input id="login-institution" type="text" list="institution-list" placeholder="Leave blank if ID is unique" />
            </div>
            <button class="btn btn-primary btn-block" type="submit">Sign In to Student Portal</button>
          </form>

          <form id="register-form" class="form-stack hidden" novalidate>
            <div class="field">
              <label for="reg-institution">Institution / School / College Name <span class="req">*</span></label>
              <input id="reg-institution" type="text" list="institution-list" value="Greenfield Institute of Technology" required />
              <small class="field-hint">Defaulted to Greenfield Institute of Technology — edit for any other college.</small>
            </div>
            <div class="form-grid-2">
              <div class="field">
                <label for="reg-student-id">Student ID <span class="req">*</span></label>
                <input id="reg-student-id" type="text" placeholder="e.g., STU205" required />
              </div>
              <div class="field">
                <label for="reg-student-name">Full Name <span class="req">*</span></label>
                <input id="reg-student-name" type="text" placeholder="e.g., Riya Verma" required />
              </div>
            </div>
            <div class="field">
              <label for="reg-password">Password <span class="req">*</span></label>
              <input id="reg-password" type="password" placeholder="Minimum 3 characters" required />
            </div>
            <button class="btn btn-primary btn-block" type="submit">Register &amp; Continue</button>
          </form>
        </div>
      </div>

      <div id="student-dashboard" class="hidden">
        <div class="subnav-bar">
          <div class="subnav-tabs">
            <button id="stu-tab-exams" class="subnav-btn active" type="button">Available Exams</button>
            <button id="stu-tab-results" class="subnav-btn" type="button">My Results</button>
          </div>
          <button id="stu-refresh-btn" class="btn btn-outline btn-sm" type="button">Refresh</button>
        </div>

        <div id="student-exams-panel">
          <div class="section-header">
            <div>
              <h2>Available Examinations</h2>
              <p class="muted" id="student-exam-scope-note"></p>
            </div>
          </div>
          <div id="student-exams-grid" class="card-grid"></div>
        </div>

        <div id="student-take-panel" class="hidden">
          <div class="card exam-runner-header">
            <div>
              <span class="eyebrow" id="take-exam-inst"></span>
              <h2 id="take-exam-title"></h2>
              <p class="muted" id="take-exam-meta"></p>
            </div>
            <button id="cancel-take-btn" class="btn btn-outline" type="button">Back to Exams</button>
          </div>
          <form id="take-exam-form" class="question-stack"></form>
        </div>

        <div id="student-submission-result" class="card result-spotlight hidden"></div>

        <div id="student-results-panel" class="hidden">
          <div class="card filter-card">
            <div class="section-header compact">
              <div>
                <h2>Examination Results</h2>
                <p class="muted">Inspect evaluated scores or check status for a specific exam.</p>
              </div>
              <div class="inline-controls">
                <select id="student-result-exam-filter" aria-label="Filter by exam">
                  <option value="">All Attempted Exams</option>
                </select>
                <button id="check-result-btn" class="btn btn-primary btn-sm" type="button">Check Result</button>
              </div>
            </div>
          </div>
          <div id="student-results-content" class="stack-md"></div>
        </div>
      </div>
    </section>

    <section id="admin-portal-section" class="hidden">
      <div class="subnav-bar">
        <div class="subnav-tabs">
          <button id="adm-tab-create" class="subnav-btn active" type="button">Create New Exam</button>
          <button id="adm-tab-reports" class="subnav-btn" type="button">Reports &amp; Notifications</button>
        </div>
        <span class="badge badge-info">Demo Teacher / Admin Mode</span>
      </div>

      <div id="admin-create-panel" class="card">
        <div class="section-header">
          <div>
            <h2>Create New Examination &amp; Question Set</h2>
            <p class="muted">Schedule a new exam for any institution or all institutions. SQLite checks date &amp; time-slot overlaps.</p>
          </div>
          <button id="fill-sample-exam-btn" class="btn btn-outline btn-sm" type="button">Auto-Fill Sample Exam</button>
        </div>

        <form id="create-exam-form" class="form-stack" novalidate>
          <div class="form-grid-2">
            <div class="field">
              <label for="exam-institution">Target Institution <span class="req">*</span></label>
              <div class="input-with-chip">
                <input id="exam-institution" type="text" list="institution-list" value="Greenfield Institute of Technology" required />
                <button id="set-all-inst-btn" class="chip-btn" type="button">All Institutions</button>
              </div>
            </div>
            <div class="field">
              <label for="exam-subject">Subject Name <span class="req">*</span></label>
              <input id="exam-subject" type="text" placeholder="e.g., Database Management Systems" required />
            </div>
          </div>

          <div class="form-grid-3">
            <div class="field">
              <label for="exam-date">Exam Date <span class="req">*</span></label>
              <input id="exam-date" type="date" required />
            </div>
            <div class="field">
              <label for="exam-start-time">Start Time <span class="req">*</span></label>
              <input id="exam-start-time" type="time" value="14:00" required />
            </div>
            <div class="field">
              <label for="exam-end-time">End Time <span class="req">*</span></label>
              <input id="exam-end-time" type="time" value="15:00" required />
            </div>
          </div>

          <div class="questions-builder-header">
            <h3>Multiple-Choice Questions</h3>
            <button id="add-question-btn" class="btn btn-outline btn-sm" type="button">+ Add Question</button>
          </div>

          <div id="questions-builder-list" class="question-stack"></div>

          <div class="form-actions">
            <button class="btn btn-primary" type="submit">Save Exam &amp; Publish Schedule</button>
          </div>
        </form>
      </div>

      <div id="admin-reports-panel" class="hidden stack-lg">
        <div id="admin-kpi-grid" class="kpi-grid"></div>

        <div class="card">
          <div class="section-header compact">
            <div>
              <h2>Upcoming Exam Schedules &amp; Notifications</h2>
              <p class="muted">Live schedule feed across all institutions.</p>
            </div>
            <button id="admin-refresh-btn" class="btn btn-outline btn-sm" type="button">Refresh Reports</button>
          </div>
          <div id="admin-notifications-list" class="notifications-list"></div>
        </div>

        <div class="card">
          <div class="section-header">
            <div>
              <h2>Student &amp; Institution Result Report</h2>
              <p class="muted">Filter by institution, student ID, or exam.</p>
            </div>
          </div>

          <form id="report-filter-form" class="filter-bar">
            <div class="field">
              <label for="filter-institution">Institution</label>
              <input id="filter-institution" type="text" list="institution-list" placeholder="All institutions" />
            </div>
            <div class="field">
              <label for="filter-student-id">Student ID</label>
              <input id="filter-student-id" type="text" placeholder="e.g., STU101" />
            </div>
            <div class="field">
              <label for="filter-exam-id">Exam</label>
              <select id="filter-exam-id">
                <option value="">All Exams</option>
              </select>
            </div>
            <div class="filter-actions">
              <button class="btn btn-primary btn-sm" type="submit">Filter</button>
              <button id="reset-filter-btn" class="btn btn-outline btn-sm" type="button">Reset</button>
            </div>
          </form>

          <div id="report-feedback" class="hidden"></div>

          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Student ID</th>
                  <th>Student Name</th>
                  <th>Institution</th>
                  <th>Subject</th>
                  <th>Date &amp; Slot</th>
                  <th>Marks</th>
                  <th>Percentage</th>
                  <th>Status</th>
                  <th>User IP</th>
                  <th>Submitted At</th>
                </tr>
              </thead>
              <tbody id="admin-results-tbody"></tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  </main>

  <datalist id="institution-list"></datalist>

  <script>
    const state = {
      mode: "student",
      studentSubtab: "exams",
      adminSubtab: "create",
      user: null,
      exams: [],
      activeExam: null,
      institutions: [],
    };

    const $ = (id) => document.getElementById(id);

    function escapeHtml(value) {
      return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function formatDateTime(iso) {
      if (!iso) return "—";
      const d = new Date(iso);
      return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
    }

    function showAlert(message, type = "info") {
      const box = $("global-alert");
      box.className = `alert alert-${type}`;
      $("global-alert-text").textContent = message;
      box.classList.remove("hidden");
      window.scrollTo({ top: 0, behavior: "smooth" });
    }

    function hideAlert() {
      $("global-alert").classList.add("hidden");
    }

    async function apiFetch(url, options = {}) {
      const response = await fetch(url, {
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        ...options,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.detail || data.message || `Request failed (${response.status})`);
      }
      return data;
    }

    async function loadClientIp() {
      try {
        const data = await apiFetch("/api/client-ip");
        $("client-ip-badge").textContent = `Your IP: ${data.ip_address}`;
      } catch {
        $("client-ip-badge").textContent = "Your IP: 127.0.0.1";
      }
    }

    async function loadInstitutions() {
      try {
        const data = await apiFetch("/api/institutions");
        state.institutions = data.institutions || [];
        $("institution-list").innerHTML = state.institutions
          .map((inst) => `<option value="${escapeHtml(inst)}"></option>`)
          .join("");
      } catch {}
    }

    function setDefaultCreateExamDate() {
      const dateInput = $("exam-date");
      if (!dateInput.value) {
        const target = new Date();
        target.setDate(target.getDate() + 3);
        dateInput.value = target.toISOString().slice(0, 10);
      }
    }

    function setMode(mode) {
      state.mode = mode;
      $("mode-student-btn").classList.toggle("active", mode === "student");
      $("mode-admin-btn").classList.toggle("active", mode === "admin");
      $("student-portal-section").classList.toggle("hidden", mode !== "student");
      $("admin-portal-section").classList.toggle("hidden", mode !== "admin");
      hideAlert();
      if (mode === "admin") {
        loadInstitutions();
        if (state.adminSubtab === "reports") loadAdminReports();
      } else if (state.user) {
        loadStudentExams();
      }
    }

    function setStudentSubtab(tab) {
      state.studentSubtab = tab;
      $("stu-tab-exams").classList.toggle("active", tab === "exams");
      $("stu-tab-results").classList.toggle("active", tab === "results");
      $("student-take-panel").classList.add("hidden");
      $("student-submission-result").classList.add("hidden");
      $("student-exams-panel").classList.toggle("hidden", tab !== "exams");
      $("student-results-panel").classList.toggle("hidden", tab !== "results");
      if (tab === "exams") loadStudentExams();
      else loadStudentResults();
    }

    function setAdminSubtab(tab) {
      state.adminSubtab = tab;
      $("adm-tab-create").classList.toggle("active", tab === "create");
      $("adm-tab-reports").classList.toggle("active", tab === "reports");
      $("admin-create-panel").classList.toggle("hidden", tab !== "create");
      $("admin-reports-panel").classList.toggle("hidden", tab !== "reports");
      if (tab === "reports") loadAdminReports();
    }

    function updateUserUI() {
      const loggedIn = Boolean(state.user);
      $("auth-view").classList.toggle("hidden", loggedIn);
      $("student-dashboard").classList.toggle("hidden", !loggedIn);
      $("user-pill").classList.toggle("hidden", !loggedIn);
      if (loggedIn) {
        $("pill-name").textContent = `${state.user.student_name} (${state.user.student_id})`;
        $("pill-meta").textContent = state.user.institution_name;
        $("student-exam-scope-note").textContent = `Showing exams for ${state.user.institution_name} and All Institutions.`;
        setStudentSubtab("exams");
      }
    }

    function switchAuthTab(tab) {
      const isLogin = tab === "login";
      $("tab-login-btn").classList.toggle("active", isLogin);
      $("tab-register-btn").classList.toggle("active", !isLogin);
      $("login-form").classList.toggle("hidden", !isLogin);
      $("register-form").classList.toggle("hidden", isLogin);
    }

    async function handleLoginSubmit(event) {
      event.preventDefault();
      try {
        const data = await apiFetch("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({
            student_id: $("login-student-id").value.trim(),
            password: $("login-password").value,
            institution_name: $("login-institution").value.trim() || null,
          }),
        });
        state.user = data.user;
        showAlert(data.message, "success");
        updateUserUI();
      } catch (err) {
        showAlert(err.message, "error");
      }
    }

    async function handleRegisterSubmit(event) {
      event.preventDefault();
      const institution_name = $("reg-institution").value.trim();
      try {
        const data = await apiFetch("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            institution_name,
            student_id: $("reg-student-id").value.trim(),
            student_name: $("reg-student-name").value.trim(),
            password: $("reg-password").value,
          }),
        });
        state.user = data.user;
        await loadInstitutions();
        showAlert(data.message, "success");
        $("register-form").reset();
        $("reg-institution").value = institution_name;
        updateUserUI();
      } catch (err) {
        showAlert(err.message, "error");
      }
    }

    function logout() {
      state.user = null;
      state.activeExam = null;
      $("login-password").value = "";
      updateUserUI();
      showAlert("You have signed out cleanly.", "info");
    }

    async function loadStudentExams() {
      if (!state.user) return;
      try {
        const params = new URLSearchParams({
          institution_name: state.user.institution_name,
          student_id: state.user.student_id,
        });
        const data = await apiFetch(`/api/exams?${params.toString()}`);
        state.exams = data.exams || [];
        renderStudentExams();
        populateStudentResultExamFilter();
      } catch (err) {
        showAlert(err.message, "error");
      }
    }

    function renderStudentExams() {
      const grid = $("student-exams-grid");
      if (!state.exams.length) {
        grid.innerHTML = `<div class="empty-state">No exams are currently scheduled for ${escapeHtml(state.user.institution_name)}.</div>`;
        return;
      }
      grid.innerHTML = state.exams
        .map((exam) => {
          const statusBadgeClass = exam.schedule_status === "Today" ? "badge-warning" : exam.schedule_status === "Upcoming" ? "badge-info" : "badge-neutral";
          const actionBtn = exam.already_submitted
            ? `<button class="btn btn-outline btn-sm" type="button" onclick="inspectExamResult(${exam.exam_id})">View Result</button>`
            : `<button class="btn btn-primary btn-sm" type="button" onclick="startExam(${exam.exam_id})">Start Exam</button>`;
          const submissionBadge = exam.already_submitted
            ? `<span class="badge badge-success">Submitted</span>`
            : `<span class="badge badge-neutral">Not Attempted</span>`;
          return `
            <article class="card exam-card">
              <div>
                <div class="exam-card-top">
                  <span class="eyebrow">${escapeHtml(exam.institution_name)}</span>
                  <span class="badge ${statusBadgeClass}">${escapeHtml(exam.schedule_status)}</span>
                </div>
                <h3>${escapeHtml(exam.subject_name)}</h3>
                <div class="exam-meta">
                  <span><strong>Exam ID:</strong> #${exam.exam_id}</span>
                  <span><strong>Date:</strong> ${escapeHtml(exam.exam_date)}</span>
                  <span><strong>Time Slot:</strong> ${escapeHtml(exam.exam_time)}</span>
                  <span><strong>Questions:</strong> ${exam.question_count} MCQs</span>
                </div>
              </div>
              <div class="exam-card-actions">${submissionBadge}${actionBtn}</div>
            </article>
          `;
        })
        .join("");
    }

    async function startExam(examId) {
      try {
        const params = new URLSearchParams({
          institution_name: state.user.institution_name,
          student_id: state.user.student_id,
        });
        const data = await apiFetch(`/api/exams/${examId}?${params.toString()}`);
        const exam = data.exam;
        if (exam.already_submitted) {
          showAlert("You have already submitted this exam. Showing your saved results.", "warning");
          inspectExamResult(examId);
          return;
        }
        state.activeExam = exam;
        $("student-exams-panel").classList.add("hidden");
        $("student-submission-result").classList.add("hidden");
        $("student-take-panel").classList.remove("hidden");
        $("take-exam-inst").textContent = `${exam.institution_name} • Exam #${exam.exam_id}`;
        $("take-exam-title").textContent = exam.subject_name;
        $("take-exam-meta").textContent = `Scheduled: ${exam.exam_date} (${exam.exam_time}) • ${exam.question_count} Questions`;
        $("take-exam-form").innerHTML =
          exam.questions
            .map(
              (q, qIdx) => `
              <div class="question-card" id="q-card-${q.id}">
                <p class="question-title">Q${qIdx + 1}. ${escapeHtml(q.question_text)}</p>
                <div class="options-list">
                  ${q.options
                    .map(
                      (opt, optIdx) => `
                      <label class="option-label">
                        <input type="radio" name="q_${q.id}" value="${optIdx}" />
                        <span><strong>${String.fromCharCode(65 + optIdx)}.</strong> ${escapeHtml(opt)}</span>
                      </label>
                    `
                    )
                    .join("")}
                </div>
              </div>
            `
            )
            .join("") + `<div class="form-actions"><button class="btn btn-primary" type="submit">Submit Examination</button></div>`;
      } catch (err) {
        showAlert(err.message, "error");
      }
    }

    async function handleExamSubmit(event) {
      event.preventDefault();
      const exam = state.activeExam;
      if (!exam || !state.user) return;
      const answers = {};
      let unansweredCount = 0;
      exam.questions.forEach((q) => {
        const selected = document.querySelector(`input[name="q_${q.id}"]:checked`);
        const card = $(`q-card-${q.id}`);
        if (selected) {
          answers[String(q.id)] = Number(selected.value);
          card.classList.remove("unanswered-highlight");
        } else {
          unansweredCount += 1;
          card.classList.add("unanswered-highlight");
        }
      });
      if (unansweredCount > 0) {
        showAlert(`Please answer all questions before submitting (${unansweredCount} unanswered question(s) highlighted).`, "warning");
        return;
      }
      try {
        const data = await apiFetch(`/api/exams/${exam.exam_id}/submit`, {
          method: "POST",
          body: JSON.stringify({
            institution_name: state.user.institution_name,
            student_id: state.user.student_id,
            answers,
          }),
        });
        const sub = data.submission;
        showAlert(data.message, "success");
        $("student-take-panel").classList.add("hidden");
        const spotlight = $("student-submission-result");
        spotlight.className = `card result-spotlight ${sub.status.toLowerCase()}`;
        spotlight.innerHTML = `
          <div class="section-header compact">
            <div>
              <span class="eyebrow">Submission Confirmed</span>
              <h2>${escapeHtml(sub.subject_name)}</h2>
              <p class="muted">Submitted at ${escapeHtml(formatDateTime(sub.submission_time))}</p>
            </div>
            <span class="badge ${sub.status === "Pass" ? "badge-success" : "badge-danger"}">${escapeHtml(sub.status)}</span>
          </div>
          <div class="kpi-grid">
            <div class="kpi-card"><div class="kpi-label">Score</div><div class="kpi-value">${sub.marks} / ${sub.total_marks}</div></div>
            <div class="kpi-card"><div class="kpi-label">Percentage</div><div class="kpi-value">${sub.percentage}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Submission ID</div><div class="kpi-value">#${sub.submission_id}</div></div>
            <div class="kpi-card"><div class="kpi-label">Recorded IP</div><div class="kpi-value" style="font-size:1.1rem;">${escapeHtml(sub.ip_address || "127.0.0.1")}</div></div>
          </div>
          <div class="form-actions" style="margin-top:1rem;gap:0.6rem;">
            <button class="btn btn-outline" type="button" onclick="setStudentSubtab('exams')">Back to Exams</button>
            <button class="btn btn-primary" type="button" onclick="setStudentSubtab('results')">View All Results</button>
          </div>
        `;
        spotlight.classList.remove("hidden");
        await loadStudentExams();
      } catch (err) {
        showAlert(err.message, "error");
      }
    }

    function populateStudentResultExamFilter() {
      const select = $("student-result-exam-filter");
      const current = select.value;
      select.innerHTML = `<option value="">All Attempted Exams</option>` + state.exams.map(
        (ex) => `<option value="${ex.exam_id}">#${ex.exam_id} — ${escapeHtml(ex.subject_name)} (${escapeHtml(ex.exam_date)})</option>`
      ).join("");
      select.value = current;
    }

    function inspectExamResult(examId) {
      setStudentSubtab("results");
      $("student-result-exam-filter").value = String(examId);
      loadStudentResults();
    }

    async function loadStudentResults() {
      if (!state.user) return;
      const examId = $("student-result-exam-filter").value;
      const params = new URLSearchParams({
        student_id: state.user.student_id,
        institution_name: state.user.institution_name,
      });
      if (examId) params.set("exam_id", examId);
      const container = $("student-results-content");
      try {
        const data = await apiFetch(`/api/results?${params.toString()}`);
        if (!data.available || !data.results.length) {
          container.innerHTML = `<div class="card empty-state"><h3>Result Unavailable</h3><p>${escapeHtml(data.message)}</p></div>`;
          return;
        }
        container.innerHTML = data.results.map(
          (res) => `
            <article class="card result-spotlight ${res.status.toLowerCase()}">
              <div class="section-header compact">
                <div>
                  <span class="eyebrow">${escapeHtml(res.institution_name)} • Exam #${res.exam_id}</span>
                  <h2>${escapeHtml(res.subject_name)}</h2>
                  <p class="muted">Exam Slot: ${escapeHtml(res.exam_date)} (${escapeHtml(res.exam_time)}) • Evaluated: ${escapeHtml(formatDateTime(res.evaluated_at))}</p>
                </div>
                <span class="badge ${res.status === "Pass" ? "badge-success" : "badge-danger"}">${escapeHtml(res.status)}</span>
              </div>
              <div class="kpi-grid">
                <div class="kpi-card"><div class="kpi-label">Marks Scored</div><div class="kpi-value">${res.marks} / ${res.total_marks}</div></div>
                <div class="kpi-card"><div class="kpi-label">Percentage</div><div class="kpi-value">${res.percentage}%</div></div>
                <div class="kpi-card"><div class="kpi-label">Student ID</div><div class="kpi-value">${escapeHtml(res.student_id)}</div></div>
              </div>
            </article>
          `
        ).join("");
      } catch (err) {
        container.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
      }
    }

    function addQuestionBlock(prefill = null) {
      const list = $("questions-builder-list");
      const index = list.children.length + 1;
      const block = document.createElement("div");
      block.className = "builder-q-card";
      block.innerHTML = `
        <div class="builder-q-head">
          <strong>Question <span class="q-num">${index}</span></strong>
          <button type="button" class="btn btn-danger-outline btn-sm remove-q-btn">Remove</button>
        </div>
        <div class="field">
          <label>Question Text <span class="req">*</span></label>
          <input type="text" class="q-text" placeholder="Enter question prompt" value="${escapeHtml(prefill?.question_text || "")}" required />
        </div>
        <div class="form-grid-2">
          <div class="field"><label>Option A <span class="req">*</span></label><input type="text" class="q-opt-0" value="${escapeHtml(prefill?.options?.[0] || "")}" required /></div>
          <div class="field"><label>Option B <span class="req">*</span></label><input type="text" class="q-opt-1" value="${escapeHtml(prefill?.options?.[1] || "")}" required /></div>
          <div class="field"><label>Option C <span class="req">*</span></label><input type="text" class="q-opt-2" value="${escapeHtml(prefill?.options?.[2] || "")}" required /></div>
          <div class="field"><label>Option D <span class="req">*</span></label><input type="text" class="q-opt-3" value="${escapeHtml(prefill?.options?.[3] || "")}" required /></div>
        </div>
        <div class="field" style="max-width:240px;">
          <label>Correct Option <span class="req">*</span></label>
          <select class="q-correct">
            <option value="0" ${prefill?.correct_option === 0 ? "selected" : ""}>Option A</option>
            <option value="1" ${prefill?.correct_option === 1 ? "selected" : ""}>Option B</option>
            <option value="2" ${prefill?.correct_option === 2 ? "selected" : ""}>Option C</option>
            <option value="3" ${prefill?.correct_option === 3 ? "selected" : ""}>Option D</option>
          </select>
        </div>
      `;
      block.querySelector(".remove-q-btn").addEventListener("click", () => {
        if ($("questions-builder-list").children.length <= 1) {
          showAlert("An exam must have at least 1 question.", "warning");
          return;
        }
        block.remove();
        Array.from($("questions-builder-list").children).forEach((el, idx) => {
          el.querySelector(".q-num").textContent = String(idx + 1);
        });
      });
      list.appendChild(block);
    }

    function fillSampleExam() {
      $("exam-institution").value = "All Institutions";
      $("exam-subject").value = "Web Engineering & Databases";
      setDefaultCreateExamDate();
      $("exam-start-time").value = "14:00";
      $("exam-end-time").value = "15:00";
      $("questions-builder-list").innerHTML = "";
      addQuestionBlock({
        question_text: "Which HTTP method is idempotent and typically used to retrieve resources?",
        options: ["POST", "GET", "PATCH", "CONNECT"],
        correct_option: 1,
      });
      addQuestionBlock({
        question_text: "Which SQLite keyword guarantees uniqueness across column values?",
        options: ["UNIQUE", "ORDER BY", "GROUP BY", "LIMIT"],
        correct_option: 0,
      });
      showAlert("Sample exam template filled. Click Save Exam & Publish Schedule.", "info");
    }

    async function handleCreateExamSubmit(event) {
      event.preventDefault();
      const questions = [];
      const blocks = Array.from($("questions-builder-list").children);
      for (let i = 0; i < blocks.length; i += 1) {
        const b = blocks[i];
        const question_text = b.querySelector(".q-text").value.trim();
        const options = [
          b.querySelector(".q-opt-0").value.trim(),
          b.querySelector(".q-opt-1").value.trim(),
          b.querySelector(".q-opt-2").value.trim(),
          b.querySelector(".q-opt-3").value.trim(),
        ];
        const correct_option = Number(b.querySelector(".q-correct").value);
        if (!question_text || options.some((o) => !o)) {
          showAlert(`Question ${i + 1} is incomplete. Fill the prompt and all 4 options.`, "error");
          return;
        }
        questions.push({ question_text, options, correct_option });
      }
      try {
        const data = await apiFetch("/api/exams", {
          method: "POST",
          body: JSON.stringify({
            institution_name: $("exam-institution").value.trim(),
            subject_name: $("exam-subject").value.trim(),
            exam_date: $("exam-date").value,
            exam_time: `${$("exam-start-time").value}-${$("exam-end-time").value}`,
            questions,
          }),
        });
        showAlert(data.message, "success");
        await loadInstitutions();
        $("exam-subject").value = "";
        $("questions-builder-list").innerHTML = "";
        addQuestionBlock();
      } catch (err) {
        showAlert(err.message, "error");
      }
    }

    async function loadAdminReports() {
      const params = new URLSearchParams();
      if ($("filter-institution").value.trim()) params.set("institution_name", $("filter-institution").value.trim());
      if ($("filter-student-id").value.trim()) params.set("student_id", $("filter-student-id").value.trim());
      if ($("filter-exam-id").value) params.set("exam_id", $("filter-exam-id").value);
      const feedback = $("report-feedback");
      feedback.classList.add("hidden");
      try {
        const data = await apiFetch(`/api/admin/reports?${params.toString()}`);
        $("admin-kpi-grid").innerHTML = `
          <div class="kpi-card"><div class="kpi-label">Registered Students</div><div class="kpi-value">${data.summary.total_students}</div></div>
          <div class="kpi-card"><div class="kpi-label">Institutions</div><div class="kpi-value">${data.summary.total_institutions}</div></div>
          <div class="kpi-card"><div class="kpi-label">Scheduled Exams</div><div class="kpi-value">${data.summary.total_exams}</div></div>
          <div class="kpi-card"><div class="kpi-label">Submissions</div><div class="kpi-value">${data.summary.total_submissions}</div></div>
          <div class="kpi-card"><div class="kpi-label">Pass Rate</div><div class="kpi-value">${data.summary.pass_rate}%</div></div>
        `;
        $("admin-notifications-list").innerHTML = !data.notifications.length
          ? `<div class="empty-state">No exams scheduled yet.</div>`
          : data.notifications.map((item) => {
              const badgeClass = item.schedule_status === "Today" ? "badge-warning" : item.schedule_status === "Upcoming" ? "badge-info" : "badge-neutral";
              return `
                <div class="notif-item">
                  <div>
                    <strong>#${item.exam_id} — ${escapeHtml(item.subject_name)}</strong>
                    <div class="muted" style="font-size:0.84rem;">
                      Institution: <strong>${escapeHtml(item.institution_name)}</strong> • ${escapeHtml(item.exam_date)} (${escapeHtml(item.exam_time)}) • ${item.question_count} Questions
                    </div>
                  </div>
                  <div class="inline-controls">
                    <span class="badge badge-neutral">${item.submission_count} Submission(s)</span>
                    <span class="badge ${badgeClass}">${escapeHtml(item.schedule_status)}</span>
                  </div>
                </div>
              `;
            }).join("");

        const prevExam = $("filter-exam-id").value;
        $("filter-exam-id").innerHTML = `<option value="">All Exams</option>` + data.notifications.map(
          (n) => `<option value="${n.exam_id}">#${n.exam_id} — ${escapeHtml(n.subject_name)} (${escapeHtml(n.exam_date)})</option>`
        ).join("");
        $("filter-exam-id").value = prevExam;

        $("admin-results-tbody").innerHTML = !data.results.length
          ? `<tr><td colspan="10" style="text-align:center;color:var(--muted);padding:1.4rem;">${escapeHtml(data.empty_message || "No result records found yet.")}</td></tr>`
          : data.results.map((r) => `
              <tr>
                <td><strong>${escapeHtml(r.student_id)}</strong></td>
                <td>${escapeHtml(r.student_name || "—")}</td>
                <td>${escapeHtml(r.institution_name)}</td>
                <td>${escapeHtml(r.subject_name)} (#${r.exam_id})</td>
                <td>${escapeHtml(r.exam_date)} (${escapeHtml(r.exam_time)})</td>
                <td>${r.marks} / ${r.total_marks}</td>
                <td>${r.percentage}%</td>
                <td><span class="badge ${r.status === "Pass" ? "badge-success" : "badge-danger"}">${escapeHtml(r.status)}</span></td>
                <td><code>${escapeHtml(r.ip_address || "—")}</code></td>
                <td>${escapeHtml(formatDateTime(r.evaluated_at))}</td>
              </tr>
            `).join("");
      } catch (err) {
        feedback.className = "alert alert-error";
        feedback.textContent = err.message;
        feedback.classList.remove("hidden");
        $("admin-results-tbody").innerHTML = "";
      }
    }

    document.addEventListener("DOMContentLoaded", () => {
      $("global-alert-close").addEventListener("click", hideAlert);
      $("mode-student-btn").addEventListener("click", () => setMode("student"));
      $("mode-admin-btn").addEventListener("click", () => setMode("admin"));
      $("logout-btn").addEventListener("click", logout);
      $("tab-login-btn").addEventListener("click", () => switchAuthTab("login"));
      $("tab-register-btn").addEventListener("click", () => switchAuthTab("register"));
      $("login-form").addEventListener("submit", handleLoginSubmit);
      $("register-form").addEventListener("submit", handleRegisterSubmit);
      document.querySelectorAll("[data-demo-id]").forEach((btn) => {
        btn.addEventListener("click", () => {
          switchAuthTab("login");
          $("login-student-id").value = btn.dataset.demoId;
          $("login-password").value = btn.dataset.demoPass;
          $("login-institution").value = btn.dataset.demoInst;
        });
      });
      $("stu-tab-exams").addEventListener("click", () => setStudentSubtab("exams"));
      $("stu-tab-results").addEventListener("click", () => setStudentSubtab("results"));
      $("stu-refresh-btn").addEventListener("click", () => state.studentSubtab === "exams" ? loadStudentExams() : loadStudentResults());
      $("cancel-take-btn").addEventListener("click", () => setStudentSubtab("exams"));
      $("take-exam-form").addEventListener("submit", handleExamSubmit);
      $("check-result-btn").addEventListener("click", loadStudentResults);
      $("adm-tab-create").addEventListener("click", () => setAdminSubtab("create"));
      $("adm-tab-reports").addEventListener("click", () => setAdminSubtab("reports"));
      $("set-all-inst-btn").addEventListener("click", () => { $("exam-institution").value = "All Institutions"; });
      $("add-question-btn").addEventListener("click", () => addQuestionBlock());
      $("fill-sample-exam-btn").addEventListener("click", fillSampleExam);
      $("create-exam-form").addEventListener("submit", handleCreateExamSubmit);
      $("admin-refresh-btn").addEventListener("click", loadAdminReports);
      $("report-filter-form").addEventListener("submit", (e) => { e.preventDefault(); loadAdminReports(); });
      $("reset-filter-btn").addEventListener("click", () => { $("report-filter-form").reset(); loadAdminReports(); });
      setDefaultCreateExamDate();
      addQuestionBlock();
      loadClientIp();
      loadInstitutions();
    });

    window.startExam = startExam;
    window.inspectExamResult = inspectExamResult;
    window.setStudentSubtab = setStudentSubtab;
  </script>
</body>
</html>
"""


class OSEMSHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0] if self.client_address else "127.0.0.1"

    def _send_json(self, status_code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, status_code: int, html: str) -> None:
        raw = html.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/":
            self._send_html(200, HTML_PAGE)
            return

        if path == "/api/health":
            self._send_json(200, {"status": "ok", "service": "OSEMS", "ip_address": self._client_ip()})
            return

        if path == "/api/client-ip":
            self._send_json(200, {"ip_address": self._client_ip()})
            return

        if path == "/api/institutions":
            conn = get_conn()
            try:
                rows = conn.execute(
                    """
                    SELECT DISTINCT institution_name FROM users
                    UNION
                    SELECT DISTINCT institution_name FROM exams
                    WHERE LOWER(institution_name) != LOWER(?)
                    """,
                    (ALL_INSTITUTIONS,),
                ).fetchall()
            finally:
                conn.close()
            unique = {DEFAULT_INSTITUTION} | {r["institution_name"] for r in rows}
            self._send_json(200, {"default_institution": DEFAULT_INSTITUTION, "institutions": sorted(unique)})
            return

        if path == "/api/exams":
            institution_name = qs.get("institution_name", [None])[0]
            student_id = qs.get("student_id", [None])[0]
            conn = get_conn()
            try:
                if institution_name and institution_name.strip().lower() != ALL_INSTITUTIONS.lower():
                    rows = conn.execute(
                        """
                        SELECT * FROM exams
                        WHERE LOWER(TRIM(institution_name)) = LOWER(TRIM(?))
                           OR LOWER(TRIM(institution_name)) = LOWER(?)
                        ORDER BY exam_date ASC, exam_time ASC
                        """,
                        (institution_name.strip(), ALL_INSTITUTIONS),
                    ).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM exams ORDER BY exam_date ASC, exam_time ASC").fetchall()

                submitted_ids = set()
                if student_id and institution_name:
                    sub_rows = conn.execute(
                        """
                        SELECT exam_id FROM submissions
                        WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))
                          AND LOWER(TRIM(institution_name)) = LOWER(TRIM(?))
                        """,
                        (student_id, institution_name),
                    ).fetchall()
                    submitted_ids = {int(r["exam_id"]) for r in sub_rows}

                self._send_json(200, {"exams": [format_exam_row(r, False, submitted_ids) for r in rows]})
            finally:
                conn.close()
            return

        if path.startswith("/api/exams/"):
            try:
                exam_id = int(path.rsplit("/", 1)[1])
            except ValueError:
                self._send_json(400, {"detail": "Invalid exam ID."})
                return
            student_id = qs.get("student_id", [None])[0]
            institution_name = qs.get("institution_name", [None])[0]
            conn = get_conn()
            try:
                row = conn.execute("SELECT * FROM exams WHERE exam_id = ?", (exam_id,)).fetchone()
                if not row:
                    self._send_json(404, {"detail": f"Exam ID {exam_id} does not exist."})
                    return
                submitted_ids = set()
                if student_id and institution_name:
                    sub = conn.execute(
                        """
                        SELECT 1 FROM submissions
                        WHERE exam_id = ?
                          AND LOWER(TRIM(student_id)) = LOWER(TRIM(?))
                          AND LOWER(TRIM(institution_name)) = LOWER(TRIM(?))
                        """,
                        (exam_id, student_id, institution_name),
                    ).fetchone()
                    if sub:
                        submitted_ids.add(exam_id)
                self._send_json(200, {"exam": format_exam_row(row, False, submitted_ids)})
            finally:
                conn.close()
            return

        if path == "/api/results":
            student_id = (qs.get("student_id", [""])[0] or "").strip()
            institution_name = qs.get("institution_name", [None])[0]
            exam_id_raw = qs.get("exam_id", [None])[0]
            if not student_id:
                self._send_json(400, {"detail": "student_id is required."})
                return
            exam_id = int(exam_id_raw) if exam_id_raw else None
            conn = get_conn()
            try:
                student = find_student(conn, student_id, institution_name)
                query = """
                    SELECT r.*, e.subject_name, e.exam_date, e.exam_time
                    FROM results r
                    JOIN exams e ON e.exam_id = r.exam_id
                    WHERE LOWER(TRIM(r.student_id)) = LOWER(TRIM(?))
                      AND LOWER(TRIM(r.institution_name)) = LOWER(TRIM(?))
                """
                params = [student["student_id"], student["institution_name"]]
                if exam_id is not None:
                    query += " AND r.exam_id = ?"
                    params.append(exam_id)
                query += " ORDER BY r.evaluated_at DESC"
                rows = [dict(r) for r in conn.execute(query, params).fetchall()]
            except LookupError as exc:
                self._send_json(404, {"detail": str(exc)})
                return
            except RuntimeError as exc:
                self._send_json(409, {"detail": str(exc)})
                return
            finally:
                conn.close()

            if not rows:
                self._send_json(200, {"available": False, "message": "Result unavailable: No attempted or evaluated exam record found.", "results": []})
            else:
                self._send_json(200, {"available": True, "message": f"Found {len(rows)} result(s).", "results": rows})
            return

        if path == "/api/admin/reports":
            institution_name = (qs.get("institution_name", [""])[0] or "").strip()
            student_id = (qs.get("student_id", [""])[0] or "").strip()
            exam_id_raw = qs.get("exam_id", [None])[0]
            exam_id = int(exam_id_raw) if exam_id_raw else None
            conn = get_conn()
            try:
                if student_id and not conn.execute("SELECT 1 FROM users WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))", (student_id,)).fetchone():
                    self._send_json(404, {"detail": f"Invalid Student ID: '{student_id}' is not registered."})
                    return
                if exam_id is not None and not conn.execute("SELECT 1 FROM exams WHERE exam_id = ?", (exam_id,)).fetchone():
                    self._send_json(404, {"detail": f"Invalid Exam ID: #{exam_id} does not exist."})
                    return

                exam_rows = conn.execute(
                    """
                    SELECT e.*, COUNT(s.submission_id) AS submission_count
                    FROM exams e
                    LEFT JOIN submissions s ON s.exam_id = e.exam_id
                    GROUP BY e.exam_id
                    ORDER BY e.exam_date ASC, e.exam_time ASC
                    """
                ).fetchall()
                notifications = [
                    {
                        "exam_id": r["exam_id"],
                        "institution_name": r["institution_name"],
                        "subject_name": r["subject_name"],
                        "exam_date": r["exam_date"],
                        "exam_time": r["exam_time"],
                        "schedule_status": get_schedule_status(r["exam_date"]),
                        "question_count": len(json.loads(r["questions_json"])),
                        "submission_count": r["submission_count"],
                    }
                    for r in exam_rows
                ]

                query = """
                    SELECT r.*, u.student_name, e.subject_name, e.exam_date, e.exam_time
                    FROM results r
                    JOIN exams e ON e.exam_id = r.exam_id
                    LEFT JOIN users u
                      ON LOWER(TRIM(u.student_id)) = LOWER(TRIM(r.student_id))
                     AND LOWER(TRIM(u.institution_name)) = LOWER(TRIM(r.institution_name))
                    WHERE 1=1
                """
                params = []
                if institution_name:
                    query += " AND LOWER(TRIM(r.institution_name)) = LOWER(TRIM(?))"
                    params.append(institution_name)
                if student_id:
                    query += " AND LOWER(TRIM(r.student_id)) = LOWER(TRIM(?))"
                    params.append(student_id)
                if exam_id is not None:
                    query += " AND r.exam_id = ?"
                    params.append(exam_id)
                query += " ORDER BY r.evaluated_at DESC"
                report_rows = [dict(r) for r in conn.execute(query, params).fetchall()]

                total_students = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0]
                total_institutions = conn.execute("SELECT COUNT(DISTINCT LOWER(TRIM(institution_name))) FROM users").fetchone()[0]
                total_submissions = len(report_rows)
                pass_count = sum(1 for r in report_rows if r["status"] == "Pass")
                pass_rate = round((pass_count / total_submissions) * 100, 1) if total_submissions else 0.0

                self._send_json(200, {
                    "summary": {
                        "total_students": total_students,
                        "total_institutions": total_institutions,
                        "total_exams": len(exam_rows),
                        "total_submissions": total_submissions,
                        "pass_rate": pass_rate,
                    },
                    "notifications": notifications,
                    "results": report_rows,
                    "empty_message": "No submission records match the selected filters." if not report_rows else None,
                })
            finally:
                conn.close()
            return

        self._send_json(404, {"detail": "Not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        payload = self._read_json_body()
        user_ip = self._client_ip()

        if path == "/api/auth/register":
            institution = (payload.get("institution_name") or "").strip()
            student_id = (payload.get("student_id") or "").strip()
            student_name = (payload.get("student_name") or "").strip()
            password = payload.get("password") or ""
            if not institution or not student_id or not student_name or len(password) < 3:
                self._send_json(400, {"detail": "Please fill all fields (password must be at least 3 characters)."})
                return
            if institution.lower() == ALL_INSTITUTIONS.lower():
                self._send_json(400, {"detail": f"'{ALL_INSTITUTIONS}' is reserved for exams."})
                return
            created_at = datetime.now().isoformat(timespec="seconds")
            conn = get_conn()
            try:
                if conn.execute(
                    """
                    SELECT id FROM users
                    WHERE LOWER(TRIM(institution_name)) = LOWER(TRIM(?))
                      AND LOWER(TRIM(student_id)) = LOWER(TRIM(?))
                    """,
                    (institution, student_id),
                ).fetchone():
                    self._send_json(409, {"detail": f"Duplicate ID: '{student_id}' is already registered at '{institution}'."})
                    return
                cur = conn.execute(
                    """
                    INSERT INTO users (institution_name, student_id, student_name, password_hash, role, ip_address, created_at)
                    VALUES (?, ?, ?, ?, 'student', ?, ?)
                    """,
                    (institution, student_id, student_name, hash_password(password), user_ip, created_at),
                )
                conn.commit()
                user_id = cur.lastrowid
            finally:
                conn.close()
            self._send_json(201, {
                "message": f"Registration successful! Welcome, {student_name} (IP: {user_ip}).",
                "user": {
                    "id": user_id,
                    "institution_name": institution,
                    "student_id": student_id,
                    "student_name": student_name,
                    "role": "student",
                    "ip_address": user_ip,
                    "created_at": created_at,
                },
            })
            return

        if path == "/api/auth/login":
            student_id = (payload.get("student_id") or "").strip()
            password = payload.get("password") or ""
            institution = (payload.get("institution_name") or "").strip() or None
            if not student_id or not password:
                self._send_json(400, {"detail": "Student ID and password are required."})
                return
            conn = get_conn()
            try:
                if institution:
                    user = conn.execute(
                        """
                        SELECT * FROM users
                        WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))
                          AND LOWER(TRIM(institution_name)) = LOWER(TRIM(?))
                        """,
                        (student_id, institution),
                    ).fetchone()
                    if not user:
                        self._send_json(401, {"detail": f"Invalid credentials: No account for '{student_id}' at '{institution}'."})
                        return
                else:
                    matches = conn.execute("SELECT * FROM users WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))", (student_id,)).fetchall()
                    if not matches:
                        self._send_json(401, {"detail": f"Invalid credentials: Student ID '{student_id}' not found."})
                        return
                    if len(matches) > 1:
                        names = ", ".join(m["institution_name"] for m in matches)
                        self._send_json(409, {"detail": f"Student ID '{student_id}' exists in multiple institutions ({names}). Enter Institution Name."})
                        return
                    user = matches[0]

                if not verify_password(password, user["password_hash"]):
                    self._send_json(401, {"detail": "Invalid credentials: Incorrect password."})
                    return

                conn.execute("UPDATE users SET ip_address = ? WHERE id = ?", (user_ip, user["id"]))
                conn.commit()
            finally:
                conn.close()
            self._send_json(200, {
                "message": f"Login successful! Welcome back, {user['student_name']} (IP: {user_ip}).",
                "user": {
                    "id": user["id"],
                    "institution_name": user["institution_name"],
                    "student_id": user["student_id"],
                    "student_name": user["student_name"],
                    "role": user["role"],
                    "ip_address": user_ip,
                    "created_at": user["created_at"],
                },
            })
            return

        if path == "/api/exams":
            institution = (payload.get("institution_name") or "").strip()
            subject = (payload.get("subject_name") or "").strip()
            exam_date = (payload.get("exam_date") or "").strip()
            exam_time = (payload.get("exam_time") or "").strip()
            raw_questions = payload.get("questions") or []
            if not institution or not subject:
                self._send_json(400, {"detail": "Institution and subject name are required."})
                return
            if not raw_questions:
                self._send_json(400, {"detail": "Add at least 1 multiple-choice question."})
                return
            try:
                new_start, new_end, canonical_slot = parse_exam_slot(exam_date, exam_time)
                questions_list = []
                for idx, q in enumerate(raw_questions, start=1):
                    text = (q.get("question_text") or "").strip()
                    opts = [str(o).strip() for o in (q.get("options") or [])]
                    if not text or len(opts) != 4 or any(not o for o in opts):
                        raise ValueError(f"Question {idx} must have text and 4 non-empty options.")
                    questions_list.append({
                        "id": idx,
                        "question_text": text,
                        "options": opts,
                        "correct_option": normalize_correct_option(q.get("correct_option")),
                    })
            except ValueError as exc:
                self._send_json(400, {"detail": str(exc)})
                return

            conn = get_conn()
            try:
                for existing in conn.execute("SELECT * FROM exams WHERE exam_date = ?", (exam_date,)).fetchall():
                    same_inst = existing["institution_name"].strip().lower() == institution.lower()
                    either_all = existing["institution_name"].strip().lower() == ALL_INSTITUTIONS.lower() or institution.lower() == ALL_INSTITUTIONS.lower()
                    if not (same_inst or either_all):
                        continue
                    ex_start, ex_end, _ = parse_exam_slot(existing["exam_date"], existing["exam_time"])
                    if new_start < ex_end and new_end > ex_start:
                        self._send_json(409, {
                            "detail": f"Schedule conflict: '{existing['subject_name']}' for '{existing['institution_name']}' is already scheduled on {existing['exam_date']} ({existing['exam_time']})."
                        })
                        return
                cur = conn.execute(
                    """
                    INSERT INTO exams (institution_name, subject_name, exam_date, exam_time, questions_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (institution, subject, exam_date, canonical_slot, json.dumps(questions_list)),
                )
                conn.commit()
                created_row = conn.execute("SELECT * FROM exams WHERE exam_id = ?", (cur.lastrowid,)).fetchone()
            finally:
                conn.close()
            self._send_json(201, {
                "message": f"Exam '{subject}' (#{created_row['exam_id']}) saved for {exam_date} ({canonical_slot}).",
                "exam": format_exam_row(created_row, include_answers=True),
            })
            return

        if path.startswith("/api/exams/") and path.endswith("/submit"):
            try:
                exam_id = int(path.split("/")[3])
            except (IndexError, ValueError):
                self._send_json(400, {"detail": "Invalid exam ID."})
                return
            answers = payload.get("answers") or {}
            conn = get_conn()
            try:
                exam = conn.execute("SELECT * FROM exams WHERE exam_id = ?", (exam_id,)).fetchone()
                if not exam:
                    self._send_json(404, {"detail": f"Exam ID {exam_id} does not exist."})
                    return
                student = find_student(conn, payload.get("student_id", ""), payload.get("institution_name"))
                sub_rows = conn.execute("SELECT institution_name, student_id, exam_id FROM submissions").fetchall()
                submitted_set = {
                    (r["institution_name"].strip().lower(), r["student_id"].strip().lower(), int(r["exam_id"]))
                    for r in sub_rows
                }
                current_key = (student["institution_name"].strip().lower(), student["student_id"].strip().lower(), exam_id)
                if current_key in submitted_set:
                    self._send_json(409, {"detail": f"Duplicate submission blocked: '{student['student_id']}' already submitted this exam."})
                    return

                questions = json.loads(exam["questions_json"])
                grading_map = {str(q["id"]): int(q["correct_option"]) for q in questions}
                marks = sum(1 for qid, correct_opt in grading_map.items() if answers.get(qid) == correct_opt)
                total_marks = len(grading_map)
                percentage = round((marks / total_marks) * 100, 2) if total_marks else 0.0
                status = "Pass" if percentage >= PASS_PERCENTAGE else "Fail"
                submission_time = datetime.now().isoformat(timespec="seconds")

                cur = conn.execute(
                    """
                    INSERT INTO submissions (institution_name, student_id, exam_id, answers_json, submission_time, marks, status, ip_address)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (student["institution_name"], student["student_id"], exam_id, json.dumps(answers), submission_time, marks, status, user_ip),
                )
                submission_id = cur.lastrowid
                conn.execute(
                    """
                    INSERT INTO results (submission_id, institution_name, student_id, exam_id, marks, total_marks, percentage, status, ip_address, evaluated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (submission_id, student["institution_name"], student["student_id"], exam_id, marks, total_marks, percentage, status, user_ip, submission_time),
                )
                conn.commit()
            except LookupError as exc:
                self._send_json(404, {"detail": str(exc)})
                return
            except RuntimeError as exc:
                self._send_json(409, {"detail": str(exc)})
                return
            finally:
                conn.close()

            self._send_json(201, {
                "message": f"Exam submitted! Score: {marks}/{total_marks} ({percentage}%) - {status} (IP: {user_ip}).",
                "submission": {
                    "submission_id": submission_id,
                    "exam_id": exam_id,
                    "subject_name": exam["subject_name"],
                    "institution_name": student["institution_name"],
                    "student_id": student["student_id"],
                    "student_name": student["student_name"],
                    "marks": marks,
                    "total_marks": total_marks,
                    "percentage": percentage,
                    "status": status,
                    "ip_address": user_ip,
                    "submission_time": submission_time,
                },
            })
            return

        self._send_json(404, {"detail": "Not found"})


if __name__ == "__main__":
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), OSEMSHandler)
    print(f"OSEMS single-file server running at http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()