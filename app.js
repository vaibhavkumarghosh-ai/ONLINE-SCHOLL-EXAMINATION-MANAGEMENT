/* OSEMS Frontend Application (Vanilla JS) */

const state = {
  mode: "student", // "student" | "admin"
  studentSubtab: "exams", // "exams" | "results"
  adminSubtab: "create", // "create" | "reports"
  user: null,
  exams: [],
  activeExam: null,
  institutions: [],
};

// ---------------------------------------------------------------------------
// Utilities & API Wrapper
// ---------------------------------------------------------------------------

function $(id) {
  return document.getElementById(id);
}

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
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

function showAlert(message, type = "info") {
  const box = $("global-alert");
  const text = $("global-alert-text");
  box.className = `alert alert-${type}`;
  text.textContent = message;
  box.classList.remove("hidden");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function hideAlert() {
  $("global-alert").classList.add("hidden");
}

async function apiFetch(url, options = {}) {
  const config = {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  };
  const response = await fetch(url, config);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const errMsg = data.detail || data.message || `Request failed (${response.status})`;
    throw new Error(errMsg);
  }
  return data;
}

// ---------------------------------------------------------------------------
// Initialization & Institutions Datalist
// ---------------------------------------------------------------------------

async function loadClientIp() {
  try {
    const data = await apiFetch("/api/client-ip");
    $("client-ip-badge").textContent = `Your IP: ${data.ip_address}`;
  } catch {
    $("client-ip-badge").textContent = "Your IP: unknown";
  }
}

async function loadInstitutions() {
  try {
    const data = await apiFetch("/api/institutions");
    state.institutions = data.institutions || [];
    const datalist = $("institution-list");
    datalist.innerHTML = state.institutions
      .map((inst) => `<option value="${escapeHtml(inst)}"></option>`)
      .join("");
  } catch {
    // Non-critical autocomplete helper
  }
}

function setDefaultCreateExamDate() {
  const dateInput = $("exam-date");
  if (!dateInput.value) {
    const target = new Date();
    target.setDate(target.getDate() + 3);
    dateInput.value = target.toISOString().slice(0, 10);
  }
}

// ---------------------------------------------------------------------------
// Mode & Tab Navigation
// ---------------------------------------------------------------------------

function setMode(mode) {
  state.mode = mode;
  $("mode-student-btn").classList.toggle("active", mode === "student");
  $("mode-admin-btn").classList.toggle("active", mode === "admin");
  $("student-portal-section").classList.toggle("hidden", mode !== "student");
  $("admin-portal-section").classList.toggle("hidden", mode !== "admin");
  hideAlert();

  if (mode === "admin") {
    loadInstitutions();
    if (state.adminSubtab === "reports") {
      loadAdminReports();
    }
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

  if (tab === "exams") {
    loadStudentExams();
  } else {
    loadStudentResults();
  }
}

function setAdminSubtab(tab) {
  state.adminSubtab = tab;
  $("adm-tab-create").classList.toggle("active", tab === "create");
  $("adm-tab-reports").classList.toggle("active", tab === "reports");
  $("admin-create-panel").classList.toggle("hidden", tab !== "create");
  $("admin-reports-panel").classList.toggle("hidden", tab !== "reports");

  if (tab === "reports") {
    loadAdminReports();
  }
}

function updateUserUI() {
  const loggedIn = Boolean(state.user);
  $("auth-view").classList.toggle("hidden", loggedIn);
  $("student-dashboard").classList.toggle("hidden", !loggedIn);
  $("user-pill").classList.toggle("hidden", !loggedIn);

  if (loggedIn) {
    $("pill-name").textContent = `${state.user.student_name} (${state.user.student_id})`;
    $("pill-meta").textContent = state.user.institution_name;
    $("student-exam-scope-note").textContent =
      `Showing exams for ${state.user.institution_name} and All Institutions.`;
    setStudentSubtab("exams");
  }
}

// ---------------------------------------------------------------------------
// Authentication (Login & Multi-College Registration)
// ---------------------------------------------------------------------------

function switchAuthTab(tab) {
  const isLogin = tab === "login";
  $("tab-login-btn").classList.toggle("active", isLogin);
  $("tab-register-btn").classList.toggle("active", !isLogin);
  $("login-form").classList.toggle("hidden", !isLogin);
  $("register-form").classList.toggle("hidden", isLogin);
}

async function handleLoginSubmit(event) {
  event.preventDefault();
  const student_id = $("login-student-id").value.trim();
  const password = $("login-password").value;
  const institution_name = $("login-institution").value.trim();

  if (!student_id || !password) {
    showAlert("Please enter both Student ID and Password to log in.", "error");
    return;
  }

  try {
    const data = await apiFetch("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        student_id,
        password,
        institution_name: institution_name || null,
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
  const student_id = $("reg-student-id").value.trim();
  const student_name = $("reg-student-name").value.trim();
  const password = $("reg-password").value;

  if (!institution_name || !student_id || !student_name || !password) {
    showAlert("All registration fields (Institution, Student ID, Name, Password) are required.", "error");
    return;
  }

  try {
    const data = await apiFetch("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({
        institution_name,
        student_id,
        student_name,
        password,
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

// ---------------------------------------------------------------------------
// Student Exam Listing, Taking & Submission
// ---------------------------------------------------------------------------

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
    grid.innerHTML = `<div class="empty-state">No exams are currently scheduled for ${escapeHtml(
      state.user.institution_name
    )}. Ask a teacher in Demo Teacher/Admin View to create one!</div>`;
    return;
  }

  grid.innerHTML = state.exams
    .map((exam) => {
      const statusBadgeClass =
        exam.schedule_status === "Today"
          ? "badge-warning"
          : exam.schedule_status === "Upcoming"
          ? "badge-info"
          : "badge-neutral";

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
          <div class="exam-card-actions">
            ${submissionBadge}
            ${actionBtn}
          </div>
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

    const form = $("take-exam-form");
    form.innerHTML =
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
        .join("") +
      `
      <div class="form-actions">
        <button class="btn btn-primary" type="submit">Submit Examination</button>
      </div>
      `;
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
    showAlert(
      `Please answer all questions before submitting (${unansweredCount} unanswered question(s) highlighted).`,
      "warning"
    );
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
        <span class="badge ${sub.status === "Pass" ? "badge-success" : "badge-danger"}">
          ${escapeHtml(sub.status)}
        </span>
      </div>
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Score</div>
          <div class="kpi-value">${sub.marks} / ${sub.total_marks}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Percentage</div>
          <div class="kpi-value">${sub.percentage}%</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Submission ID</div>
          <div class="kpi-value">#${sub.submission_id}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Recorded IP</div>
          <div class="kpi-value" style="font-size: 1.1rem;">${escapeHtml(sub.ip_address || "unknown")}</div>
        </div>
      </div>
      <div class="form-actions" style="margin-top: 1rem; gap: 0.6rem;">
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

// ---------------------------------------------------------------------------
// Student Results View
// ---------------------------------------------------------------------------

function populateStudentResultExamFilter() {
  const select = $("student-result-exam-filter");
  const current = select.value;
  select.innerHTML =
    `<option value="">All Attempted Exams</option>` +
    state.exams
      .map(
        (ex) =>
          `<option value="${ex.exam_id}">#${ex.exam_id} — ${escapeHtml(ex.subject_name)} (${escapeHtml(
            ex.exam_date
          )})</option>`
      )
      .join("");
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
      container.innerHTML = `
        <div class="card empty-state">
          <h3>Result Unavailable</h3>
          <p>${escapeHtml(data.message)}</p>
        </div>
      `;
      return;
    }

    container.innerHTML = data.results
      .map(
        (res) => `
        <article class="card result-spotlight ${res.status.toLowerCase()}">
          <div class="section-header compact">
            <div>
              <span class="eyebrow">${escapeHtml(res.institution_name)} • Exam #${res.exam_id}</span>
              <h2>${escapeHtml(res.subject_name)}</h2>
              <p class="muted">Exam Slot: ${escapeHtml(res.exam_date)} (${escapeHtml(
          res.exam_time
        )}) • Evaluated: ${escapeHtml(formatDateTime(res.evaluated_at))}</p>
            </div>
            <span class="badge ${res.status === "Pass" ? "badge-success" : "badge-danger"}">
              ${escapeHtml(res.status)}
            </span>
          </div>
          <div class="kpi-grid">
            <div class="kpi-card">
              <div class="kpi-label">Marks Scored</div>
              <div class="kpi-value">${res.marks} / ${res.total_marks}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Percentage</div>
              <div class="kpi-value">${res.percentage}%</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Student ID</div>
              <div class="kpi-value">${escapeHtml(res.student_id)}</div>
            </div>
          </div>
        </article>
      `
      )
      .join("");
  } catch (err) {
    container.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
  }
}

// ---------------------------------------------------------------------------
// Teacher / Admin: Exam Creation & Dynamic Question Builder
// ---------------------------------------------------------------------------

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
      <input type="text" class="q-text" placeholder="Enter question prompt" value="${escapeHtml(
        prefill?.question_text || ""
      )}" required />
    </div>
    <div class="form-grid-2">
      <div class="field">
        <label>Option A <span class="req">*</span></label>
        <input type="text" class="q-opt-0" placeholder="Option A" value="${escapeHtml(
          prefill?.options?.[0] || ""
        )}" required />
      </div>
      <div class="field">
        <label>Option B <span class="req">*</span></label>
        <input type="text" class="q-opt-1" placeholder="Option B" value="${escapeHtml(
          prefill?.options?.[1] || ""
        )}" required />
      </div>
      <div class="field">
        <label>Option C <span class="req">*</span></label>
        <input type="text" class="q-opt-2" placeholder="Option C" value="${escapeHtml(
          prefill?.options?.[2] || ""
        )}" required />
      </div>
      <div class="field">
        <label>Option D <span class="req">*</span></label>
        <input type="text" class="q-opt-3" placeholder="Option D" value="${escapeHtml(
          prefill?.options?.[3] || ""
        )}" required />
      </div>
    </div>
    <div class="field" style="max-width: 240px;">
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
    renumberQuestionBlocks();
  });

  list.appendChild(block);
}

function renumberQuestionBlocks() {
  Array.from($("questions-builder-list").children).forEach((el, idx) => {
    el.querySelector(".q-num").textContent = String(idx + 1);
  });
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
  addQuestionBlock({
    question_text: "Which Python library is built-in for handling JSON serialization?",
    options: ["fastapi", "uvicorn", "json", "pydantic"],
    correct_option: 2,
  });
  showAlert("Sample exam template filled. Adjust any fields or click Save Exam.", "info");
}

async function handleCreateExamSubmit(event) {
  event.preventDefault();
  const institution_name = $("exam-institution").value.trim();
  const subject_name = $("exam-subject").value.trim();
  const exam_date = $("exam-date").value;
  const startTime = $("exam-start-time").value;
  const endTime = $("exam-end-time").value;

  if (!institution_name || !subject_name || !exam_date || !startTime || !endTime) {
    showAlert("Please complete Institution, Subject, Date, Start Time, and End Time.", "error");
    return;
  }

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
        institution_name,
        subject_name,
        exam_date,
        exam_time: `${startTime}-${endTime}`,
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

// ---------------------------------------------------------------------------
// Teacher / Admin: Reports & Notifications
// ---------------------------------------------------------------------------

async function loadAdminReports() {
  const institution = $("filter-institution").value.trim();
  const studentId = $("filter-student-id").value.trim();
  const examId = $("filter-exam-id").value;

  const params = new URLSearchParams();
  if (institution) params.set("institution_name", institution);
  if (studentId) params.set("student_id", studentId);
  if (examId) params.set("exam_id", examId);

  const feedback = $("report-feedback");
  feedback.classList.add("hidden");

  try {
    const data = await apiFetch(`/api/admin/reports?${params.toString()}`);
    renderAdminKpis(data.summary);
    renderAdminNotifications(data.notifications);
    populateAdminExamDropdown(data.notifications, examId);
    renderAdminResultsTable(data.results, data.empty_message);
  } catch (err) {
    feedback.className = "alert alert-error";
    feedback.textContent = err.message;
    feedback.classList.remove("hidden");
    $("admin-results-tbody").innerHTML = "";
  }
}

function renderAdminKpis(summary) {
  $("admin-kpi-grid").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Registered Students</div>
      <div class="kpi-value">${summary.total_students}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Institutions</div>
      <div class="kpi-value">${summary.total_institutions}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Scheduled Exams</div>
      <div class="kpi-value">${summary.total_exams}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Submissions</div>
      <div class="kpi-value">${summary.total_submissions}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Pass Rate</div>
      <div class="kpi-value">${summary.pass_rate}%</div>
    </div>
  `;
}

function renderAdminNotifications(notifications) {
  const list = $("admin-notifications-list");
  if (!notifications.length) {
    list.innerHTML = `<div class="empty-state">No exams scheduled yet.</div>`;
    return;
  }

  list.innerHTML = notifications
    .map((item) => {
      const badgeClass =
        item.schedule_status === "Today"
          ? "badge-warning"
          : item.schedule_status === "Upcoming"
          ? "badge-info"
          : "badge-neutral";

      return `
        <div class="notif-item">
          <div>
            <strong>#${item.exam_id} — ${escapeHtml(item.subject_name)}</strong>
            <div class="muted" style="font-size: 0.84rem;">
              Institution: <strong>${escapeHtml(item.institution_name)}</strong> •
              ${escapeHtml(item.exam_date)} (${escapeHtml(item.exam_time)}) •
              ${item.question_count} Questions
            </div>
          </div>
          <div class="inline-controls">
            <span class="badge badge-neutral">${item.submission_count} Submission(s)</span>
            <span class="badge ${badgeClass}">${escapeHtml(item.schedule_status)}</span>
          </div>
        </div>
      `;
    })
    .join("");
}

function populateAdminExamDropdown(notifications, selectedVal) {
  const select = $("filter-exam-id");
  select.innerHTML =
    `<option value="">All Exams</option>` +
    notifications
      .map(
        (n) =>
          `<option value="${n.exam_id}">#${n.exam_id} — ${escapeHtml(n.subject_name)} (${escapeHtml(
            n.exam_date
          )})</option>`
      )
      .join("");
  select.value = selectedVal || "";
}

function renderAdminResultsTable(results, emptyMessage) {
  const tbody = $("admin-results-tbody");
  if (!results.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="10" style="text-align: center; color: var(--muted); padding: 1.4rem;">
          ${escapeHtml(emptyMessage || "No result records found yet.")}
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = results
    .map(
      (r) => `
      <tr>
        <td><strong>${escapeHtml(r.student_id)}</strong></td>
        <td>${escapeHtml(r.student_name || "—")}</td>
        <td>${escapeHtml(r.institution_name)}</td>
        <td>${escapeHtml(r.subject_name)} (#${r.exam_id})</td>
        <td>${escapeHtml(r.exam_date)} (${escapeHtml(r.exam_time)})</td>
        <td>${r.marks} / ${r.total_marks}</td>
        <td>${r.percentage}%</td>
        <td>
          <span class="badge ${r.status === "Pass" ? "badge-success" : "badge-danger"}">
            ${escapeHtml(r.status)}
          </span>
        </td>
        <td><code>${escapeHtml(r.ip_address || "—")}</code></td>
        <td>${escapeHtml(formatDateTime(r.evaluated_at))}</td>
      </tr>
    `
    )
    .join("");
}

// ---------------------------------------------------------------------------
// Wire Event Listeners & Boot
// ---------------------------------------------------------------------------

document.addEventListener("DOMContentLoaded", () => {
  $("global-alert-close").addEventListener("click", hideAlert);

  // Portal mode toggle
  $("mode-student-btn").addEventListener("click", () => setMode("student"));
  $("mode-admin-btn").addEventListener("click", () => setMode("admin"));
  $("logout-btn").addEventListener("click", logout);

  // Auth tabs & forms
  $("tab-login-btn").addEventListener("click", () => switchAuthTab("login"));
  $("tab-register-btn").addEventListener("click", () => switchAuthTab("register"));
  $("login-form").addEventListener("submit", handleLoginSubmit);
  $("register-form").addEventListener("submit", handleRegisterSubmit);

  // Quick demo chips
  document.querySelectorAll("[data-demo-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchAuthTab("login");
      $("login-student-id").value = btn.dataset.demoId;
      $("login-password").value = btn.dataset.demoPass;
      $("login-institution").value = btn.dataset.demoInst;
    });
  });

  // Student subtabs & actions
  $("stu-tab-exams").addEventListener("click", () => setStudentSubtab("exams"));
  $("stu-tab-results").addEventListener("click", () => setStudentSubtab("results"));
  $("stu-refresh-btn").addEventListener("click", () => {
    if (state.studentSubtab === "exams") loadStudentExams();
    else loadStudentResults();
  });
  $("cancel-take-btn").addEventListener("click", () => setStudentSubtab("exams"));
  $("take-exam-form").addEventListener("submit", handleExamSubmit);
  $("check-result-btn").addEventListener("click", loadStudentResults);

  // Admin subtabs & actions
  $("adm-tab-create").addEventListener("click", () => setAdminSubtab("create"));
  $("adm-tab-reports").addEventListener("click", () => setAdminSubtab("reports"));
  $("set-all-inst-btn").addEventListener("click", () => {
    $("exam-institution").value = "All Institutions";
  });
  $("add-question-btn").addEventListener("click", () => addQuestionBlock());
  $("fill-sample-exam-btn").addEventListener("click", fillSampleExam);
  $("create-exam-form").addEventListener("submit", handleCreateExamSubmit);
  $("admin-refresh-btn").addEventListener("click", loadAdminReports);
  $("report-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    loadAdminReports();
  });
  $("reset-filter-btn").addEventListener("click", () => {
    $("report-filter-form").reset();
    loadAdminReports();
  });

  // Initial state
  setDefaultCreateExamDate();
  addQuestionBlock();
  loadClientIp();
  loadInstitutions();
});

// Expose inline card actions cleanly
window.startExam = startExam;
window.inspectExamResult = inspectExamResult;
window.setStudentSubtab = setStudentSubtab;
