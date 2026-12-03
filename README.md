# Online School Examination Management System (OSEMS)

A clean, self-contained web application built with **FastAPI**, **SQLite (`sqlite3`)**, and **HTML5/CSS3/Vanilla JavaScript** supporting multi-institution student registration, online MCQ exam creation with slot conflict validation, duplicate-safe exam submission, auto-grading, and teacher/admin reporting.

---

## Project Structure

```text
osems/
├── backend/
│   ├── __init__.py
│   ├── database.py      # SQLite schema, PBKDF2-HMAC-SHA256 hashing, seed data
│   └── main.py          # FastAPI app, Pydantic validation, API endpoints, static serving
├── frontend/
│   ├── index.html       # Student Portal + Demo Teacher/Admin View
│   ├── styles.css       # Modern academic UI styling
│   └── app.js           # Client-side state & Fetch API workflows
└── README.md
```

---

## Setup & Run Instructions

### 1. Navigate to the project folder
```powershell
cd osems
```

### 2. Install Dependencies
Using the pre-configured virtual environment (if present) or your Python environment:
```powershell
pip install fastapi uvicorn
```
*(Or with the local venv on Windows PowerShell:)*
```powershell
.\.venv\Scripts\Activate.ps1
pip install fastapi uvicorn
```

### 3. Run the Server
```powershell
uvicorn backend.main:app --reload
```

Open **http://127.0.0.1:8000** in your browser. Interactive API docs are also available at **http://127.0.0.1:8000/docs**.

---

## Pre-Seeded Demo Data (Works Immediately on First Run)

- **Sample Institution:** `Greenfield Institute of Technology`
- **Sample Students:**
  - `STU101` — Aarav Sharma (`pass123`)
  - `STU102` — Priya Nair (`pass123`)
- **Sample Exam:** `Computer Science Fundamentals` (5 MCQs, 10:00-11:00)

---

## 5-Minute Viva Demo Walkthrough

1. **Multi-College Registration & Login:**
   - Log in as `STU101` (`pass123`) using the 1-click demo chip, OR switch to **New Student Registration** and register a student from another college (e.g., `Riverside Junior College`, `STU201`).
   - Test error handling: duplicate `(institution_name, student_id)` registration or invalid password.
2. **Exam Creation & Conflict Check (Demo Teacher/Admin View):**
   - Click **Demo Teacher/Admin View** in the top header.
   - Create a new exam (or click **Auto-Fill Sample Exam**) for `"All Institutions"` or a specific college.
   - Try creating another exam at the exact same date & overlapping time slot to demonstrate SQLite schedule conflict detection (`HTTP 409`).
3. **Online Exam & Duplicate-Safe Submission:**
   - Return to **Student Portal**, click **Start Exam**, answer all MCQs, and submit.
   - View the instant score, percentage, `Pass`/`Fail` badge, and ISO submission timestamp.
   - Re-opening or re-submitting the same exam is blocked by both the Python `set` guard and SQLite `UNIQUE` constraint.
4. **Results & Reports / Notifications:**
   - Inspect **My Results** as a student (filtering an unattempted exam shows **Result unavailable**).
   - Switch to **Demo Teacher/Admin View -> Reports & Notifications** to view upcoming schedule notifications, KPI metrics, and filterable student/institution result tables with recorded **User IP** (searching a nonexistent Student ID displays a clear error).

---

## How to Explain Every Part in Your Viva

1. **Database (`backend/database.py`):**
   - Uses Python's built-in `sqlite3` library (`osems.db`) with 4 tables: `users`, `exams`, `submissions`, and `results`.
   - Passwords are never stored in plain text: `hash_password()` generates a random 16-byte `salt` (`os.urandom(16).hex()`) and hashes `salt + password` with `hashlib.sha256`.
2. **User IP Tracking (`get_client_ip` in `backend/main.py`):**
   - FastAPI passes a `Request` object to routes. `get_client_ip(request)` checks the `X-Forwarded-For` header (if behind a proxy) or falls back to `request.client.host`.
   - The IP address is displayed live in the top header (`/api/client-ip`), saved in `users.ip_address` on registration/login, saved in `submissions.ip_address` / `results.ip_address` on exam submission, and shown in the Admin Result Report table.
3. **Slot Conflict Check (`parse_exam_slot` + `create_exam`):**
   - Uses `datetime.strptime` to validate `YYYY-MM-DD` and `HH:MM-HH:MM`, checks `end > start`, and verifies no existing exam for the same institution (or `"All Institutions"`) overlaps on that date (`new_start < existing_end and new_end > existing_start`).
4. **Duplicate Submission Guard & Auto-Grading (`submit_exam`):**
   - Builds a Python `set` of `(institution_name, student_id, exam_id)` from `submissions` so a student cannot submit the same exam twice (also enforced by SQLite `UNIQUE`).
   - Builds a Python `dict` (`grading_map = {question_id: correct_option}`) from `questions_json`, counts matching answers, calculates percentage, and assigns `Pass` (>= 40%) or `Fail`.

