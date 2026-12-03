"""FastAPI backend for Online School Examination Management System (OSEMS)."""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Union

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.database import (
    DEFAULT_INSTITUTION,
    get_connection,
    hash_password,
    init_db,
    verify_password,
)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
ALL_INSTITUTIONS = "All Institutions"
PASS_PERCENTAGE = 40.0

# Initialize SQLite tables and seed data on startup
init_db()

app = FastAPI(title="OSEMS - Online School Examination Management System")
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


# ---------------------------------------------------------------------------
# Request Schemas (Pydantic)
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    institution_name: str = DEFAULT_INSTITUTION
    student_id: str
    student_name: str
    password: str


class LoginRequest(BaseModel):
    student_id: str
    password: str
    institution_name: Optional[str] = None


class QuestionInput(BaseModel):
    question_text: str
    options: List[str]
    correct_option: Union[int, str]


class CreateExamRequest(BaseModel):
    institution_name: str
    subject_name: str
    exam_date: str
    exam_time: str
    questions: List[QuestionInput]


class SubmitExamRequest(BaseModel):
    institution_name: str
    student_id: str
    answers: Dict[str, int]


# ---------------------------------------------------------------------------
# Simple Helper Functions
# ---------------------------------------------------------------------------


def get_client_ip(request: Request) -> str:
    """Read the user's IP address from proxy headers or direct client socket."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def parse_exam_slot(exam_date: str, exam_time: str):
    """Validate YYYY-MM-DD date and HH:MM-HH:MM slot using datetime."""
    try:
        date_obj = datetime.strptime(exam_date.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid exam_date. Use YYYY-MM-DD format.")

    clean_time = exam_time.replace(" ", "")
    if "-" not in clean_time:
        raise HTTPException(status_code=400, detail="Invalid exam_time. Use HH:MM-HH:MM (e.g. 10:00-11:00).")

    start_str, end_str = clean_time.split("-", 1)
    try:
        start_t = datetime.strptime(start_str, "%H:%M").time()
        end_t = datetime.strptime(end_str, "%H:%M").time()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid time values. Use 24-hour HH:MM-HH:MM.")

    start_dt = datetime.combine(date_obj, start_t)
    end_dt = datetime.combine(date_obj, end_t)
    if end_dt <= start_dt:
        raise HTTPException(status_code=400, detail="End time must be after start time.")

    return start_dt, end_dt, f"{start_t.strftime('%H:%M')}-{end_t.strftime('%H:%M')}"


def normalize_correct_option(value: Union[int, str]) -> int:
    """Convert A/B/C/D or 0/1/2/3 into an option index 0..3."""
    if isinstance(value, str):
        letter_map = {"A": 0, "B": 1, "C": 2, "D": 3}
        upper = value.strip().upper()
        if upper in letter_map:
            return letter_map[upper]
        if upper.isdigit():
            value = int(upper)
        else:
            raise HTTPException(status_code=400, detail="correct_option must be 0-3 or A-D.")
    if value not in (0, 1, 2, 3):
        raise HTTPException(status_code=400, detail="correct_option must be between 0 and 3.")
    return int(value)


def get_schedule_status(exam_date: str) -> str:
    """Label an exam as Upcoming, Today, or Past compared to today's date."""
    today = datetime.now().date()
    exam_d = datetime.strptime(exam_date, "%Y-%m-%d").date()
    if exam_d > today:
        return "Upcoming"
    if exam_d == today:
        return "Today"
    return "Past"


def format_exam_row(row, include_answers: bool = False, submitted_ids: set = None) -> dict:
    """Convert a SQLite exam row to a JSON-ready dict (hiding answers for students)."""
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


def find_student(conn: sqlite3.Connection, student_id: str, institution_name: Optional[str] = None):
    """Look up a student by ID (and optional institution_name)."""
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
            raise HTTPException(
                status_code=404,
                detail=f"No user found with ID '{student_id}' at '{institution_name}'.",
            )
        return row

    rows = conn.execute(
        "SELECT * FROM users WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))",
        (student_id,),
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail=f"No user found with Student ID '{student_id}'.")
    if len(rows) > 1:
        names = ", ".join(r["institution_name"] for r in rows)
        raise HTTPException(
            status_code=409,
            detail=f"Multiple institutions have ID '{student_id}' ({names}). Please specify institution_name.",
        )
    return rows[0]


# ---------------------------------------------------------------------------
# Frontend & IP Info Routes
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
def serve_frontend():
    """Serve the OSEMS web page."""
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def health_check(request: Request):
    """Return service status and the caller's detected IP address."""
    return {"status": "ok", "service": "OSEMS", "ip_address": get_client_ip(request)}


@app.get("/api/client-ip")
def client_ip(request: Request):
    """Return the user's current IP address."""
    return {"ip_address": get_client_ip(request)}


@app.get("/api/institutions")
def list_institutions():
    """Return all known institutions for dropdown/autocomplete suggestions."""
    conn = get_connection()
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

    unique = {DEFAULT_INSTITUTION}
    for r in rows:
        unique.add(r["institution_name"])
    return {"default_institution": DEFAULT_INSTITUTION, "institutions": sorted(unique)}


# ---------------------------------------------------------------------------
# Registration & Login Routes (with IP logging)
# ---------------------------------------------------------------------------


@app.post("/api/auth/register", status_code=201)
def register_student(payload: RegisterRequest, request: Request):
    """Register a new student from the default college or any external institution."""
    institution = payload.institution_name.strip()
    student_id = payload.student_id.strip()
    student_name = payload.student_name.strip()
    password = payload.password

    if not institution or not student_id or not student_name or len(password) < 3:
        raise HTTPException(
            status_code=400,
            detail="Please fill all fields (password must be at least 3 characters).",
        )

    if institution.lower() == ALL_INSTITUTIONS.lower():
        raise HTTPException(status_code=400, detail=f"'{ALL_INSTITUTIONS}' is reserved for exams.")

    user_ip = get_client_ip(request)
    created_at = datetime.now().isoformat(timespec="seconds")
    password_hash = hash_password(password)

    conn = get_connection()
    try:
        duplicate = conn.execute(
            """
            SELECT id FROM users
            WHERE LOWER(TRIM(institution_name)) = LOWER(TRIM(?))
              AND LOWER(TRIM(student_id)) = LOWER(TRIM(?))
            """,
            (institution, student_id),
        ).fetchone()
        if duplicate:
            raise HTTPException(
                status_code=409,
                detail=f"Duplicate ID: '{student_id}' is already registered at '{institution}'.",
            )

        cursor = conn.execute(
            """
            INSERT INTO users (institution_name, student_id, student_name, password_hash, role, ip_address, created_at)
            VALUES (?, ?, ?, ?, 'student', ?, ?)
            """,
            (institution, student_id, student_name, password_hash, user_ip, created_at),
        )
        conn.commit()
        user_id = cursor.lastrowid
    finally:
        conn.close()

    return {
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
    }


@app.post("/api/auth/login")
def login_student(payload: LoginRequest, request: Request):
    """Log in a returning student and update their latest IP address."""
    student_id = payload.student_id.strip()
    institution = payload.institution_name.strip() if payload.institution_name else None
    if not student_id or not payload.password:
        raise HTTPException(status_code=400, detail="Student ID and password are required.")

    user_ip = get_client_ip(request)

    conn = get_connection()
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
                raise HTTPException(
                    status_code=401,
                    detail=f"Invalid credentials: No account for '{student_id}' at '{institution}'.",
                )
        else:
            matches = conn.execute(
                "SELECT * FROM users WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))",
                (student_id,),
            ).fetchall()
            if not matches:
                raise HTTPException(
                    status_code=401,
                    detail=f"Invalid credentials: Student ID '{student_id}' not found.",
                )
            if len(matches) > 1:
                inst_list = ", ".join(m["institution_name"] for m in matches)
                raise HTTPException(
                    status_code=409,
                    detail=f"Student ID '{student_id}' exists in multiple institutions ({inst_list}). Enter Institution Name.",
                )
            user = matches[0]

        if not verify_password(payload.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid credentials: Incorrect password.")

        conn.execute("UPDATE users SET ip_address = ? WHERE id = ?", (user_ip, user["id"]))
        conn.commit()
    finally:
        conn.close()

    return {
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
    }


# ---------------------------------------------------------------------------
# Exam Creation & Listing Routes
# ---------------------------------------------------------------------------


@app.get("/api/exams")
def list_exams(
    institution_name: Optional[str] = Query(default=None),
    student_id: Optional[str] = Query(default=None),
    include_answers: bool = Query(default=False),
):
    """List exams for an institution (including 'All Institutions' exams)."""
    conn = get_connection()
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

        return {"exams": [format_exam_row(r, include_answers, submitted_ids) for r in rows]}
    finally:
        conn.close()


@app.get("/api/exams/{exam_id}")
def get_exam(
    exam_id: int,
    student_id: Optional[str] = Query(default=None),
    institution_name: Optional[str] = Query(default=None),
):
    """Fetch a single exam for a student to attempt."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM exams WHERE exam_id = ?", (exam_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Exam ID {exam_id} does not exist.")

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

        return {"exam": format_exam_row(row, include_answers=False, submitted_ids=submitted_ids)}
    finally:
        conn.close()


@app.post("/api/exams", status_code=201)
def create_exam(payload: CreateExamRequest):
    """Create a brand-new exam and validate schedule conflicts in SQLite."""
    institution = payload.institution_name.strip()
    subject = payload.subject_name.strip()
    if not institution or not subject:
        raise HTTPException(status_code=400, detail="Institution and subject name are required.")
    if not payload.questions:
        raise HTTPException(status_code=400, detail="Add at least 1 multiple-choice question.")

    new_start, new_end, canonical_slot = parse_exam_slot(payload.exam_date, payload.exam_time)

    # Validate and structure questions as a Python list of dicts
    questions_list = []
    for idx, q in enumerate(payload.questions, start=1):
        text = q.question_text.strip()
        opts = [o.strip() for o in q.options]
        if not text or len(opts) != 4 or any(not o for o in opts):
            raise HTTPException(status_code=400, detail=f"Question {idx} must have text and 4 non-empty options.")
        questions_list.append(
            {
                "id": idx,
                "question_text": text,
                "options": opts,
                "correct_option": normalize_correct_option(q.correct_option),
            }
        )

    conn = get_connection()
    try:
        same_date_rows = conn.execute(
            "SELECT * FROM exams WHERE exam_date = ?", (payload.exam_date.strip(),)
        ).fetchall()

        for existing in same_date_rows:
            same_inst = existing["institution_name"].strip().lower() == institution.lower()
            either_all = (
                existing["institution_name"].strip().lower() == ALL_INSTITUTIONS.lower()
                or institution.lower() == ALL_INSTITUTIONS.lower()
            )
            if not (same_inst or either_all):
                continue

            ex_start, ex_end, _ = parse_exam_slot(existing["exam_date"], existing["exam_time"])
            if new_start < ex_end and new_end > ex_start:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Schedule conflict: '{existing['subject_name']}' for '{existing['institution_name']}' "
                        f"is already scheduled on {existing['exam_date']} ({existing['exam_time']})."
                    ),
                )

        cursor = conn.execute(
            """
            INSERT INTO exams (institution_name, subject_name, exam_date, exam_time, questions_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (institution, subject, payload.exam_date.strip(), canonical_slot, json.dumps(questions_list)),
        )
        conn.commit()
        created_id = cursor.lastrowid
        created_row = conn.execute("SELECT * FROM exams WHERE exam_id = ?", (created_id,)).fetchone()
        return {
            "message": f"Exam '{subject}' (#{created_id}) saved for {payload.exam_date} ({canonical_slot}).",
            "exam": format_exam_row(created_row, include_answers=True),
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Exam Submission & Auto-Grading Route (with duplicate set + IP logging)
# ---------------------------------------------------------------------------


@app.post("/api/exams/{exam_id}/submit", status_code=201)
def submit_exam(exam_id: int, payload: SubmitExamRequest, request: Request):
    """Submit student answers, prevent duplicates via a Python set, auto-grade, and record IP."""
    user_ip = get_client_ip(request)

    conn = get_connection()
    try:
        exam = conn.execute("SELECT * FROM exams WHERE exam_id = ?", (exam_id,)).fetchone()
        if not exam:
            raise HTTPException(status_code=404, detail=f"Exam ID {exam_id} does not exist.")

        student = find_student(conn, payload.student_id, payload.institution_name)

        # Build a Python set of existing (institution, student_id, exam_id) submissions
        sub_rows = conn.execute("SELECT institution_name, student_id, exam_id FROM submissions").fetchall()
        submitted_set = {
            (r["institution_name"].strip().lower(), r["student_id"].strip().lower(), int(r["exam_id"]))
            for r in sub_rows
        }
        current_key = (
            student["institution_name"].strip().lower(),
            student["student_id"].strip().lower(),
            exam_id,
        )
        if current_key in submitted_set:
            raise HTTPException(
                status_code=409,
                detail=f"Duplicate submission blocked: '{student['student_id']}' already submitted this exam.",
            )

        # Auto-grade using a Python dictionary: {question_id: correct_option}
        questions = json.loads(exam["questions_json"])
        grading_map = {str(q["id"]): int(q["correct_option"]) for q in questions}

        marks = 0
        for qid, correct_opt in grading_map.items():
            if payload.answers.get(qid) == correct_opt:
                marks += 1

        total_marks = len(grading_map)
        percentage = round((marks / total_marks) * 100, 2) if total_marks > 0 else 0.0
        status = "Pass" if percentage >= PASS_PERCENTAGE else "Fail"
        submission_time = datetime.now().isoformat(timespec="seconds")

        cursor = conn.execute(
            """
            INSERT INTO submissions (
                institution_name, student_id, exam_id, answers_json, submission_time, marks, status, ip_address
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student["institution_name"],
                student["student_id"],
                exam_id,
                json.dumps(payload.answers),
                submission_time,
                marks,
                status,
                user_ip,
            ),
        )
        submission_id = cursor.lastrowid

        conn.execute(
            """
            INSERT INTO results (
                submission_id, institution_name, student_id, exam_id,
                marks, total_marks, percentage, status, ip_address, evaluated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                submission_id,
                student["institution_name"],
                student["student_id"],
                exam_id,
                marks,
                total_marks,
                percentage,
                status,
                user_ip,
                submission_time,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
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
    }


# ---------------------------------------------------------------------------
# Student Results & Teacher/Admin Reports + Notifications
# ---------------------------------------------------------------------------


@app.get("/api/results")
def get_student_results(
    student_id: str = Query(...),
    institution_name: Optional[str] = Query(default=None),
    exam_id: Optional[int] = Query(default=None),
):
    """Return calculated results for a student, or 'Result unavailable' if not attempted."""
    conn = get_connection()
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
    finally:
        conn.close()

    if not rows:
        return {
            "available": False,
            "message": "Result unavailable: No attempted or evaluated exam record found.",
            "results": [],
        }

    return {"available": True, "message": f"Found {len(rows)} result(s).", "results": rows}


@app.get("/api/admin/reports")
def get_admin_reports(
    institution_name: Optional[str] = Query(default=None),
    student_id: Optional[str] = Query(default=None),
    exam_id: Optional[int] = Query(default=None),
):
    """Return upcoming exam notifications and student/institution result reports (with IP)."""
    conn = get_connection()
    try:
        if student_id and student_id.strip():
            exists = conn.execute(
                "SELECT 1 FROM users WHERE LOWER(TRIM(student_id)) = LOWER(TRIM(?))",
                (student_id.strip(),),
            ).fetchone()
            if not exists:
                raise HTTPException(
                    status_code=404,
                    detail=f"Invalid Student ID: '{student_id.strip()}' is not registered.",
                )

        if exam_id is not None:
            exam_exists = conn.execute("SELECT 1 FROM exams WHERE exam_id = ?", (exam_id,)).fetchone()
            if not exam_exists:
                raise HTTPException(status_code=404, detail=f"Invalid Exam ID: #{exam_id} does not exist.")

        exam_rows = conn.execute(
            """
            SELECT e.*, COUNT(s.submission_id) AS submission_count
            FROM exams e
            LEFT JOIN submissions s ON s.exam_id = e.exam_id
            GROUP BY e.exam_id
            ORDER BY e.exam_date ASC, e.exam_time ASC
            """
        ).fetchall()

        notifications = []
        for row in exam_rows:
            notifications.append(
                {
                    "exam_id": row["exam_id"],
                    "institution_name": row["institution_name"],
                    "subject_name": row["subject_name"],
                    "exam_date": row["exam_date"],
                    "exam_time": row["exam_time"],
                    "schedule_status": get_schedule_status(row["exam_date"]),
                    "question_count": len(json.loads(row["questions_json"])),
                    "submission_count": row["submission_count"],
                }
            )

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
        if institution_name and institution_name.strip():
            query += " AND LOWER(TRIM(r.institution_name)) = LOWER(TRIM(?))"
            params.append(institution_name.strip())
        if student_id and student_id.strip():
            query += " AND LOWER(TRIM(r.student_id)) = LOWER(TRIM(?))"
            params.append(student_id.strip())
        if exam_id is not None:
            query += " AND r.exam_id = ?"
            params.append(exam_id)
        query += " ORDER BY r.evaluated_at DESC"

        report_rows = [dict(r) for r in conn.execute(query, params).fetchall()]

        total_students = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0]
        total_institutions = conn.execute(
            "SELECT COUNT(DISTINCT LOWER(TRIM(institution_name))) FROM users"
        ).fetchone()[0]
        total_submissions = len(report_rows)
        pass_count = sum(1 for r in report_rows if r["status"] == "Pass")
        pass_rate = round((pass_count / total_submissions) * 100, 1) if total_submissions else 0.0

        return {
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
        }
    finally:
        conn.close()
