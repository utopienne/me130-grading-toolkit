/* ME-130 Grading Toolkit browser UI. No build step, no framework. */
"use strict";

const $ = (id) => document.getElementById(id);

const state = {
  config: {},
  setup: {},
  students: [],
  summary: {},
  last_log: [],
  view: "setup",
  selectedIndex: null,
  dirty: false,
  saving: false,
  busy: false,
  currentPdfUrl: "",
};

const SETUP_ACTION_IDS = [
  "unpackBtn",
  "buildBtn",
  "refreshBtn",
  "saveSettingsBtn",
  "openTaskSchedulerBtn",
  "openExportDirBtn",
  "openBatchDirBtn",
  "exportBtn",
];

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return "0 B";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function formatBatchName(batchFile) {
  const match = String(batchFile || "").match(/^Batch_(\d+)/i);
  if (match) return `Batch ${match[1]}`;
  return batchFile || "No batch";
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString();
}

function shortName(value) {
  const text = String(value || "").trim();
  return text ? text.slice(0, 2).toUpperCase() : "??";
}

function currentStudent() {
  if (state.selectedIndex === null) return null;
  return state.students[state.selectedIndex] || null;
}

let toastTimer = null;
function toast(message, kind = "info") {
  const element = $("toast");
  if (!element) return;
  element.textContent = message;
  element.className = `toast ${kind}`;
  element.classList.remove("hidden");
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.classList.add("hidden"), 5000);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    data = {};
  }
  if (!response.ok) {
    throw new Error(data.error || `Request failed (${response.status})`);
  }
  return data;
}

function readNumber(id, fallback) {
  const raw = $(id).value.trim();
  if (raw === "") return fallback;
  const value = Number(raw);
  return Number.isFinite(value) ? value : fallback;
}

function collectConfig() {
  return {
    submissions_zip: $("cfgSubmissionsZip").value.trim(),
    cad_root: $("cfgCadRoot").value.trim(),
    export_dir: $("cfgExportDir").value.trim(),
    batch_dir: $("cfgBatchDir").value.trim(),
    batch_size: readNumber("cfgBatchSize", 6),
    min_good_bytes: readNumber("cfgMinGoodBytes", 4096),
    min_parts: readNumber("cfgMinParts", 6),
    min_drawings: readNumber("cfgMinDrawings", 7),
    min_assemblies: readNumber("cfgMinAssemblies", 1),
    assignment_name: $("cfgAssignmentName").value.trim() || "Final Project",
    points_possible: readNumber("cfgPointsPossible", 100),
  };
}

function populateConfigFields() {
  const config = state.config || {};
  $("cfgSubmissionsZip").value = config.submissions_zip || "";
  $("cfgCadRoot").value = config.cad_root || "";
  $("cfgExportDir").value = config.export_dir || "";
  $("cfgBatchDir").value = config.batch_dir || "";
  $("cfgBatchSize").value = config.batch_size ?? 6;
  $("cfgMinGoodBytes").value = config.min_good_bytes ?? 4096;
  $("cfgMinParts").value = config.min_parts ?? 6;
  $("cfgMinDrawings").value = config.min_drawings ?? 7;
  $("cfgMinAssemblies").value = config.min_assemblies ?? 1;
  $("cfgAssignmentName").value = config.assignment_name || "Final Project";
  $("cfgPointsPossible").value = config.points_possible ?? 100;
}

function applyState(data) {
  state.config = data.config || {};
  state.setup = data.setup || {};
  state.students = data.students || [];
  state.summary = data.summary || {};
  state.last_log = data.last_log || [];
  populateConfigFields();
  renderSetup();
  renderTop();
  populateBatchFilter();

  if (state.selectedIndex !== null && state.selectedIndex >= state.students.length) {
    state.selectedIndex = null;
  }
  renderStudentList();

  renderGradeEmptyState();
  if (state.view === "grade") {
    if (!state.students.length) {
      state.selectedIndex = null;
      return;
    }
    if (state.selectedIndex === null) {
      state.selectedIndex = firstStudentIndex();
      state.dirty = false;
      renderSelectedStudent({ reloadPdf: true });
    } else {
      renderSelectedStudent({ reloadPdf: false });
    }
  }
}

function firstStudentIndex() {
  const ungraded = state.students.findIndex(
    (student) => !String(student.score || "").trim()
  );
  return ungraded >= 0 ? ungraded : 0;
}

function renderTop() {
  const summary = state.summary || {};
  const total = Number(summary.total || 0);
  const graded = Number(summary.graded || 0);
  $("topStatus").textContent = total
    ? `${graded} / ${total} graded`
    : "Needs setup";
  const exportBtn = $("exportBtn");
  exportBtn.disabled = total === 0 || state.busy;

  const progress = total ? Math.round((graded / total) * 100) : 0;
  $("progressBar").style.width = `${progress}%`;
  $("progressText").textContent = total
    ? `${graded} / ${total} graded`
    : "No students loaded";
}

function renderSetup() {
  const setup = state.setup || {};
  const zip = setup.zip || {};
  const cad = setup.cad || {};
  const exportInfo = setup.export || {};
  const batch = setup.batch || {};
  const cadStats = cad.stats || {};

  const cards = [
    {
      label: "Canvas zip",
      value: zip.exists ? formatBytes(zip.size) : "Not found",
      sub: zip.path || "Choose a submissions zip",
    },
    {
      label: "Student CAD",
      value: cad.exists ? `${cad.student_count ?? 0} students` : "Not found",
      sub: cad.exists
        ? `${cadStats.manifest_rows ?? 0} audited · ${cadStats.no_cad ?? 0} no CAD`
        : cad.path || "Choose a CAD root",
    },
    {
      label: "Task Scheduler exports",
      value: exportInfo.exists
        ? `${exportInfo.pdf_count ?? 0} PDFs`
        : "Not found",
      sub: exportInfo.exists
        ? `${exportInfo.easm_count ?? 0} eDrawings · ${exportInfo.path || ""}`
        : exportInfo.path || "Choose an export folder",
    },
    {
      label: "Grading batches",
      value: batch.exists ? `${batch.batch_count ?? 0} batches` : "Not built",
      sub: batch.exists
        ? `${batch.student_count ?? 0} students in grading_sheet.csv`
        : batch.path || "Choose an output folder",
    },
    {
      label: "SOLIDWORKS Task Scheduler",
      value: setup.task_scheduler ? "Found" : "Not found",
      sub: setup.task_scheduler || "Open it from the SOLIDWORKS Tools menu",
    },
  ];

  $("setupStats").innerHTML = cards
    .map(
      (card) => `<div class="stat-card">
        <div class="stat-label">${escapeHtml(card.label)}</div>
        <div class="stat-value">${escapeHtml(card.value)}</div>
        <div class="stat-sub">${escapeHtml(card.sub)}</div>
      </div>`
    )
    .join("");

  const logText =
    (state.last_log || []).join("\n") || "No activity yet.";
  $("setupLog").textContent = logText;

  $("goGradeBtn").disabled = !(state.students || []).length;
}

function statusBadgeClass(status) {
  const text = String(status || "").toUpperCase();
  if (
    text.includes("COLLISION") ||
    text.includes("NO_CAD") ||
    text.includes("READ_ERROR")
  ) {
    return "bad";
  }
  if (
    text.includes("NO_MATCH") ||
    text.includes("BLANK") ||
    text.includes("NO_SW_CAD") ||
    text.includes("UNSORTED")
  ) {
    return "warn";
  }
  if (!text || text === "OK") return "ok";
  return "info";
}

function renderStudentList(opts = {}) {
  const list = $("studentList");
  const search = $("studentSearch").value.trim().toLowerCase();
  const status = $("statusFilter").value;
  const batch = $("batchFilter").value;
  const filtered = [];

  state.students.forEach((student, index) => {
    if (!matchesFilters(student, search, status, batch)) return;
    filtered.push({ student, index });
  });

  if (!filtered.length) {
    list.innerHTML = `<div class="empty-state" style="box-shadow:none;border:0;padding:24px 10px">
      <h3>No matches</h3>
      <p class="muted">Try clearing the search or filters.</p>
    </div>`;
    updateNavigationButtons();
    return;
  }

  let html = "";
  let currentBatch = "";
  for (const { student, index } of filtered) {
    const batchFile = student.batch_file || "";
    if (batchFile !== currentBatch) {
      currentBatch = batchFile;
      const countInBatch = state.students.filter(
        (item) => (item.batch_file || "") === batchFile
      ).length;
      html += `<div class="batch-heading"><span>${escapeHtml(
        formatBatchName(batchFile)
      )}</span><span>${countInBatch} students</span></div>`;
    }
    const active = index === state.selectedIndex ? " active" : "";
    const score = String(student.score || "").trim();
    const scoreClass = score ? " graded" : "";
    const hasGradeFlags = (student.flags || []).length > 0;
    const hasIssues =
      student.status && String(student.status).toUpperCase() !== "OK";
    const dots =
      (hasGradeFlags ? '<span class="flag-dot" title="Grade flags"></span>' : "") +
      (hasIssues ? '<span class="flag-dot issue-dot" title="Submission issue"></span>' : "");
    html += `<button class="student-item${active}" type="button" data-index="${index}" title="${escapeHtml(
      student.student_folder || student.display_name || ""
    )}">
      <span class="avatar">${escapeHtml(shortName(student.display_name))}</span>
      <span class="student-meta">
        <span class="student-name">${escapeHtml(student.display_name || student.student_folder)}${dots}</span>
        <span class="student-sub">${escapeHtml(formatBatchName(student.batch_file))} · ${Number(
      student.matched_pdfs || 0
    )} PDFs${hasIssues ? ` · ${escapeHtml(student.status)}` : ""}</span>
      </span>
      <span class="score-badge${scoreClass}">${escapeHtml(score || "—")}</span>
    </button>`;
  }
  list.innerHTML = html;
  updateNavigationButtons();
  if (opts.scroll) {
    const active = list.querySelector(".student-item.active");
    if (active) active.scrollIntoView({ block: "nearest" });
  }
}

function matchesFilters(student, search, status, batch) {
  if (batch !== "all" && (student.batch_file || "") !== batch) return false;
  if (search) {
    const haystack = [
      student.display_name,
      student.student_folder,
      student.batch_file,
      student.canvas_user_id,
      student.canvas_username,
      student.status,
    ]
      .join(" ")
      .toLowerCase();
    if (!haystack.includes(search)) return false;
  }
  const score = String(student.score || "").trim();
  if (status === "graded") return Boolean(score);
  if (status === "ungraded") return !score;
  if (status === "flagged") return (student.flags || []).length > 0;
  if (status === "issues") {
    return Boolean(
      student.status && String(student.status).toUpperCase() !== "OK"
    );
  }
  if (status === "nocad") {
    const text = String(student.status || "").toUpperCase();
    return (
      text.includes("NO_CAD") ||
      text.includes("NO_SW_CAD") ||
      text.includes("UNSORTED")
    );
  }
  return true;
}

function filteredIndices() {
  const search = $("studentSearch").value.trim().toLowerCase();
  const status = $("statusFilter").value;
  const batch = $("batchFilter").value;
  const indices = [];
  state.students.forEach((student, index) => {
    if (matchesFilters(student, search, status, batch)) indices.push(index);
  });
  return indices;
}

function updateNavigationButtons() {
  const indices = filteredIndices();
  const position = indices.indexOf(state.selectedIndex);
  $("prevStudentBtn").disabled = position <= 0;
  $("nextStudentBtn").disabled =
    position < 0 || position >= indices.length - 1;
}

function populateBatchFilter() {
  const select = $("batchFilter");
  const previous = select.value;
  const batches = [];
  const counts = new Map();
  for (const student of state.students) {
    const batch = student.batch_file || "";
    if (!batch) continue;
    if (!counts.has(batch)) batches.push(batch);
    counts.set(batch, (counts.get(batch) || 0) + 1);
  }
  select.innerHTML =
    `<option value="all">All batches</option>` +
    batches
      .map(
        (batch) =>
          `<option value="${escapeHtml(batch)}">${escapeHtml(
            formatBatchName(batch)
          )} (${counts.get(batch)})</option>`
      )
      .join("");
  if (previous === "all" || batches.includes(previous)) {
    select.value = previous || "all";
  } else {
    select.value = "all";
  }
}

function renderGradeEmptyState() {
  const hasStudents = state.students.length > 0;
  $("gradeEmpty").classList.toggle("hidden", hasStudents);
  $("gradeWorkspace").classList.toggle("hidden", !hasStudents);
}

function renderSelectedStudent(opts = {}) {
  const student = currentStudent();
  if (!student) {
    $("studentName").textContent = "Select a student";
    $("studentFolder").textContent = "";
    $("studentBadges").innerHTML = "";
    $("scoreInput").value = "";
    $("commentsInput").value = "";
    document
      .querySelectorAll(".flags-fieldset input")
      .forEach((input) => (input.checked = false));
    $("saveStatus").textContent = "";
    $("pdfFrame").src = "about:blank";
    $("pdfFrame").classList.add("hidden");
    $("pdfEmpty").classList.remove("hidden");
    $("pdfEmpty").textContent =
      "Select a student to view their header and drawing PDFs.";
    $("issueBox").innerHTML = "";
    $("openPdfLink").removeAttribute("href");
    $("openCadBtn").disabled = true;
    $("openEdrawingBtn").disabled = true;
    updateNavigationButtons();
    return;
  }

  const identity = student.canvas_username
    ? `${student.canvas_username}${student.canvas_user_id ? ` (${student.canvas_user_id})` : ""}`
    : "";
  $("studentName").textContent = student.display_name || student.student_folder;
  $("studentFolder").textContent = student.student_folder || "";
  $("studentFolder").title = student.cad_folder_path || "";

  const badges = [];
  badges.push(`<span class="badge info">${escapeHtml(formatBatchName(student.batch_file))}</span>`);
  if (identity) badges.push(`<span class="badge">Canvas ${escapeHtml(identity)}</span>`);
  if (student.source_type && student.source_type !== "unknown") {
    badges.push(`<span class="badge">Source: ${escapeHtml(student.source_type)}</span>`);
  }
  badges.push(`<span class="badge">${Number(student.matched_pdfs || 0)} drawing PDFs</span>`);
  if (student.matched_edrawings) {
    badges.push(`<span class="badge">${Number(student.matched_edrawings)} eDrawings</span>`);
  }
  if (student.ambiguous_flags) {
    badges.push(`<span class="badge bad">${Number(student.ambiguous_flags)} collisions</span>`);
  }
  if (student.blank_suspects) {
    badges.push(`<span class="badge warn">${Number(student.blank_suspects)} blank suspects</span>`);
  }
  if (student.read_errors) {
    badges.push(`<span class="badge bad">${Number(student.read_errors)} read errors</span>`);
  }
  if (student.status && String(student.status).toUpperCase() !== "OK") {
    badges.push(
      `<span class="badge ${statusBadgeClass(student.status)}">${escapeHtml(
        student.status
      )}</span>`
    );
  }
  $("studentBadges").innerHTML = badges.join("");

  const score = String(student.score || "").trim();
  $("scoreInput").max = state.config.points_possible ?? 100;
  $("scoreInput").value = score;
  $("commentsInput").value = student.comments || "";
  $("pointsHint").textContent = `/ ${state.config.points_possible ?? 100} points`;
  const flags = new Set(student.flags || []);
  document.querySelectorAll(".flags-fieldset input").forEach((input) => {
    input.checked = flags.has(input.value);
  });

  const status = $("saveStatus");
  status.className = "save-status";
  status.textContent = student.updated_at
    ? `Saved ${formatDate(student.updated_at)}${student.grader ? ` by ${student.grader}` : ""}`
    : "";
  if (status.textContent) status.classList.add("saved");
  state.dirty = false;

  $("openCadBtn").disabled = !student.cad_folder_path;
  $("openEdrawingBtn").disabled = !student.has_edrawing;
  $("openCadBtn").title = student.cad_folder_path || "";
  $("openEdrawingBtn").title = student.has_edrawing
    ? "Open the first matching .EASM with the default eDrawings viewer"
    : "No matching eDrawing was found";
  const pdfLink = $("openPdfLink");
  if (student.has_pdf && student.pdf_url) {
    pdfLink.removeAttribute("aria-disabled");
    pdfLink.classList.remove("disabled");
    pdfLink.href = student.pdf_url;
    pdfLink.target = "_blank";
  } else {
    pdfLink.removeAttribute("href");
    pdfLink.classList.add("disabled");
    pdfLink.setAttribute("aria-disabled", "true");
  }

  const frame = $("pdfFrame");
  const empty = $("pdfEmpty");
  if (student.has_pdf) {
    frame.classList.remove("hidden");
    empty.classList.add("hidden");
    if (opts.reloadPdf || state.currentPdfUrl !== student.pdf_url) {
      frame.src = `${student.pdf_url}?v=${Date.now()}`;
      state.currentPdfUrl = student.pdf_url;
    }
  } else {
    frame.classList.add("hidden");
    empty.classList.remove("hidden");
    empty.textContent = "No readable drawing PDF is available for this student.";
  }

  const issueLines = [];
  issueLines.push(
    `<div class="issue-line"><strong>Submission status:</strong> ${escapeHtml(
      student.status || "OK"
    )}</div>`
  );
  issueLines.push(
    `<div class="issue-line">Matched PDFs: ${Number(student.matched_pdfs || 0)} · Collisions: ${Number(
      student.ambiguous_flags || 0
    )} · Blank suspects: ${Number(student.blank_suspects || 0)} · Read errors: ${Number(
      student.read_errors || 0
    )}</div>`
  );
  issueLines.push(
    `<div class="issue-line">Matched eDrawings: ${Number(student.matched_edrawings || 0)}</div>`
  );
  if (student.flags && student.flags.length) {
    issueLines.push(
      `<div class="issue-line"><strong>Grade flags:</strong> ${escapeHtml(
        student.flags.join(", ")
      )}</div>`
    );
  }
  if (student.edrawing_files && student.edrawing_files.length) {
    issueLines.push(
      `<div class="issue-line"><strong>eDrawing:</strong> ${escapeHtml(
        student.edrawing_files[0]
      )}</div>`
    );
  }
  $("issueBox").innerHTML = issueLines.join("");
  updateNavigationButtons();
}

function markDirty() {
  if (state.selectedIndex === null) return;
  state.dirty = true;
  const status = $("saveStatus");
  status.className = "save-status dirty";
  status.textContent = "Unsaved changes";
}

async function saveCurrent(opts = {}) {
  const student = currentStudent();
  if (!student || state.saving) return false;
  state.saving = true;
  const flags = [...document.querySelectorAll(".flags-fieldset input:checked")].map(
    (input) => input.value
  );
  const payload = {
    index: state.selectedIndex,
    score: $("scoreInput").value,
    comments: $("commentsInput").value,
    flags,
    grader: $("graderName").value.trim(),
  };
  try {
    const data = await api("/api/grade", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.students[state.selectedIndex] = data.student;
    state.summary = data.summary || state.summary;
    state.dirty = false;
    renderTop();
    renderStudentList();
    renderSelectedStudent({ reloadPdf: false });
    if (data.warning) {
      toast(data.warning, "warning");
    } else if (!opts.silent) {
      toast("Saved", "success");
    }
    return true;
  } catch (error) {
    toast(error.message, "error");
    return false;
  } finally {
    state.saving = false;
  }
}

async function navigateStudent(offset) {
  if (state.dirty && !(await saveCurrent({ silent: true }))) return;
  const indices = filteredIndices();
  let position = indices.indexOf(state.selectedIndex);
  if (position < 0) position = 0;
  const nextPosition = position + offset;
  if (nextPosition < 0 || nextPosition >= indices.length) return;
  await selectStudent(indices[nextPosition], { skipSave: true });
}

async function selectStudent(index, opts = {}) {
  if (index === state.selectedIndex) return;
  if (state.dirty && state.selectedIndex !== null && !opts.skipSave) {
    const saved = await saveCurrent({ silent: true });
    if (!saved) return;
  }
  state.selectedIndex = index;
  state.dirty = false;
  renderStudentList({ scroll: true });
  renderSelectedStudent({ reloadPdf: true });
}

function updateGradeViewVisibility() {
  state.view = "grade";
  $("setupView").classList.add("hidden");
  $("gradeView").classList.remove("hidden");
  $("tabSetup").classList.remove("active");
  $("tabGrade").classList.add("active");
  renderGradeEmptyState();
  if (state.students.length) {
    if (state.selectedIndex === null) {
      state.selectedIndex = firstStudentIndex();
    }
    renderStudentList({ scroll: true });
    renderSelectedStudent({ reloadPdf: true });
  }
}

async function switchView(view) {
  if (state.dirty && state.selectedIndex !== null) {
    if (!(await saveCurrent({ silent: true }))) return;
  }
  state.view = view;
  if (view === "grade") {
    updateGradeViewVisibility();
  } else {
    $("setupView").classList.remove("hidden");
    $("gradeView").classList.add("hidden");
    $("tabSetup").classList.add("active");
    $("tabGrade").classList.remove("active");
    renderSetup();
  }
}

async function refreshState() {
  const data = await api("/api/state");
  applyState(data);
  return data;
}

function setBusy(flag) {
  state.busy = flag;
  for (const id of SETUP_ACTION_IDS) {
    const element = $(id);
    if (element) element.disabled = flag;
  }
  if (!flag) renderTop();
}

async function withBusy(task) {
  if (state.busy) return;
  setBusy(true);
  try {
    await task();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function saveConfig(silent = false) {
  const data = await api("/api/config", {
    method: "POST",
    body: JSON.stringify(collectConfig()),
  });
  applyState(data);
  if (!silent) toast("Settings saved", "success");
  return data;
}

async function runUnpack() {
  await withBusy(async () => {
    await saveConfig(true);
    let data;
    try {
      data = await api("/api/unpack", {
        method: "POST",
        body: JSON.stringify({ overwrite: false }),
      });
    } catch (error) {
      if (
        String(error.message).includes("already exists") &&
        confirm(
          `${error.message}\n\nReplace the existing CAD folder contents?\n\nThis deletes the current CAD root before extracting the Canvas zip again.`
        )
      ) {
        data = await api("/api/unpack", {
          method: "POST",
          body: JSON.stringify({ overwrite: true }),
        });
      } else {
        throw error;
      }
    }
    state.last_log = data.result.log || [];
    await refreshState();
    toast(
      `Unpacked ${data.result.student_count} student folders.`,
      "success"
    );
    await switchView("setup");
  });
}

async function runBuild() {
  await withBusy(async () => {
    await saveConfig(true);
    const data = await api("/api/build", {
      method: "POST",
      body: JSON.stringify({}),
    });
    state.last_log = data.result.log || [];
    await refreshState();
    toast(
      `Built ${data.result.batch_count} batches for ${data.result.student_count} students.`,
      "success"
    );
    if (state.students.length) await switchView("grade");
    else await switchView("setup");
  });
}

async function openTarget(kind, index = null) {
  const payload = { kind };
  if (index !== null) payload.index = index;
  try {
    const data = await api("/api/open", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    toast(`Opened ${data.path}`, "success");
  } catch (error) {
    toast(error.message, "error");
  }
}

function renderExportDialog(data) {
  const result = data.result || {};
  $("exportIntro").textContent =
    "Download the grading sheet for Excel, the Canvas gradebook CSV, or the separate comments CSV.";
  $("exportLinks").innerHTML = (data.downloads || [])
    .map(
      (item) =>
        `<a class="btn secondary" href="${escapeHtml(item.url)}" target="_blank" rel="noopener">${escapeHtml(
          item.label
        )}</a>`
    )
    .join("");
  const warnings = result.warnings || [];
  $("exportWarnings").innerHTML = warnings.length
    ? `<div><strong>Notes:</strong></div>${warnings
        .map((warning) => `<div>${escapeHtml(warning)}</div>`)
        .join("")}`
    : "";
}

async function exportGrades() {
  if (state.dirty && !(await saveCurrent({ silent: true }))) return;
  try {
    const data = await api("/api/export", {
      method: "POST",
      body: JSON.stringify({}),
    });
    renderExportDialog(data);
    $("exportDialog").showModal();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function syncFromCsv() {
  if (
    !confirm(
      "Reload grades from grading_sheet.csv? This overwrites grades saved in the app for this batch folder with whatever is in the CSV."
    )
  ) {
    return;
  }
  try {
    const data = await api("/api/sync-from-csv", {
      method: "POST",
      body: JSON.stringify({}),
    });
    applyState(data);
    $("exportDialog").close();
    toast("Reloaded grades from grading_sheet.csv", "success");
  } catch (error) {
    toast(error.message, "error");
  }
}

async function browseForPath(button) {
  const targetId = button.dataset.target;
  const kind = button.dataset.browse;
  const target = $(targetId);
  const initial = target.value.trim();
  try {
    const data = await api("/api/browse", {
      method: "POST",
      body: JSON.stringify({
        kind,
        title: kind === "dir" ? "Select a folder" : "Select a file",
        initialdir: initial,
      }),
    });
    if (data.path) {
      target.value = data.path;
      target.dispatchEvent(new Event("change", { bubbles: true }));
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

function bindEvents() {
  $("tabSetup").addEventListener("click", () => switchView("setup"));
  $("tabGrade").addEventListener("click", () => switchView("grade"));
  $("goGradeBtn").addEventListener("click", () => switchView("grade"));
  document.querySelectorAll("[data-go-setup]").forEach((button) => {
    button.addEventListener("click", () => switchView("setup"));
  });

  document.querySelectorAll("[data-browse]").forEach((button) => {
    button.addEventListener("click", () => browseForPath(button));
  });

  $("saveSettingsBtn").addEventListener("click", async () => {
    try {
      await saveConfig(false);
    } catch (error) {
      toast(error.message, "error");
    }
  });
  $("unpackBtn").addEventListener("click", runUnpack);
  $("buildBtn").addEventListener("click", runBuild);
  $("refreshBtn").addEventListener("click", async () => {
    try {
      await refreshState();
      toast("Counts refreshed", "success");
    } catch (error) {
      toast(error.message, "error");
    }
  });
  $("openTaskSchedulerBtn").addEventListener("click", () =>
    openTarget("task_scheduler")
  );
  $("openExportDirBtn").addEventListener("click", () =>
    openTarget("export_dir")
  );
  $("openBatchDirBtn").addEventListener("click", () => openTarget("batch_dir"));

  $("studentSearch").addEventListener("input", () =>
    renderStudentList({ scroll: false })
  );
  $("statusFilter").addEventListener("change", () =>
    renderStudentList({ scroll: false })
  );
  $("batchFilter").addEventListener("change", () =>
    renderStudentList({ scroll: false })
  );
  $("studentList").addEventListener("click", (event) => {
    const button = event.target.closest(".student-item");
    if (!button) return;
    selectStudent(Number(button.dataset.index));
  });

  $("scoreInput").addEventListener("input", markDirty);
  $("commentsInput").addEventListener("input", markDirty);
  document
    .querySelectorAll(".flags-fieldset input")
    .forEach((input) => input.addEventListener("change", markDirty));
  $("graderName").addEventListener("input", () => {
    localStorage.setItem("me130-grader", $("graderName").value);
  });

  $("saveGradeBtn").addEventListener("click", () => saveCurrent());
  $("saveNextBtn").addEventListener("click", async () => {
    if (!(await saveCurrent({ silent: true }))) return;
    await navigateStudent(1);
  });
  $("prevStudentBtn").addEventListener("click", () => navigateStudent(-1));
  $("nextStudentBtn").addEventListener("click", () => navigateStudent(1));

  $("openCadBtn").addEventListener("click", () =>
    openTarget("student_cad", state.selectedIndex)
  );
  $("openEdrawingBtn").addEventListener("click", () =>
    openTarget("student_edrawing", state.selectedIndex)
  );

  $("exportBtn").addEventListener("click", exportGrades);
  $("closeDialogBtn").addEventListener("click", () =>
    $("exportDialog").close()
  );
  $("syncFromCsvBtn").addEventListener("click", syncFromCsv);

  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      if (state.selectedIndex !== null) saveCurrent();
      return;
    }
    if (!event.altKey) return;
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      navigateStudent(-1);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      navigateStudent(1);
    }
  });

  window.addEventListener("beforeunload", (event) => {
    if (!state.dirty) return;
    event.preventDefault();
    event.returnValue = "";
  });
}

async function init() {
  const savedGrader = localStorage.getItem("me130-grader") || "";
  $("graderName").value = savedGrader;
  bindEvents();
  try {
    const data = await api("/api/state");
    applyState(data);
    const requestedView = new URLSearchParams(window.location.search).get("view");
    if (requestedView === "setup") {
      await switchView("setup");
    } else if (requestedView === "grade" && data.students && data.students.length) {
      await switchView("grade");
    } else if (data.students && data.students.length) {
      await switchView("grade");
    } else {
      await switchView("setup");
    }
  } catch (error) {
    toast(`Could not load app state: ${error.message}`, "error");
  }
}

document.addEventListener("DOMContentLoaded", init);
