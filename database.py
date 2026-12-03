"""SQLite database setup, salted SHA-256 password hashing, and seed data for OSEMS."""

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "osems.db"
DEFAULT_INSTITUTION = "Greenfield Institute of Technology"


def hash_password(password: str, salt: str = None) -> str:
    """Hash a password with a random 16-byte salt using SHA-256."""
    if salt is None:
        salt = os.urandom(16).hex()
    digest = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return f"{salt}:{digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Check if a plain password matches the stored 'salt:hash' value."""
    if ":" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split(":", 1)
    actual_digest = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return actual_digest == expected_digest


def get_connection() -> sqlite3.Connection:
    """Open a connection to the SQLite database with dictionary-style rows."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create tables if missing and insert 1 sample college, 2 students, and 1 exam."""
    conn = get_connection()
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

        # Seed 1 sample college & 2 sample students if users table is empty
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count == 0:
            now_str = datetime.now().isoformat(timespec="seconds")
            sample_students = [
                (DEFAULT_INSTITUTION, "STU101", "Aarav Sharma", hash_password("pass123"), "student", "127.0.0.1", now_str),
                (DEFAULT_INSTITUTION, "STU102", "Priya Nair", hash_password("pass123"), "student", "127.0.0.1", now_str),
            ]
            conn.executemany(
                """
                INSERT INTO users (institution_name, student_id, student_name, password_hash, role, ip_address, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                sample_students,
            )

        # Seed 1 sample exam if exams table is empty
        exam_count = conn.execute("SELECT COUNT(*) FROM exams").fetchone()[0]
        if exam_count == 0:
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
