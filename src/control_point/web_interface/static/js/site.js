// static/js/site.js

const siteId = window.location.pathname.split("/").pop();

// --- DOM ---
const siteTitle = document.getElementById("site-title");
const profileSection = document.getElementById("profile-section");
const profileSourceBadge = document.getElementById("profile-source-badge");
const btnSaveProfile = document.getElementById("btn-save-profile");
const documentsSection = document.getElementById("documents-section");
const pprContent = document.getElementById("ppr-content");
const analysisResult = document.getElementById("analysis-result");

// --- Drawer ---
const btnSettings = document.getElementById("btn-settings");
const drawer = document.getElementById("drawer");
const drawerOverlay = document.getElementById("drawer-overlay");
const btnDrawerClose = document.getElementById("btn-drawer-close");

// --- ППР-аккордеон ---
const pprSection = document.getElementById("ppr-section");
const pprSectionHeader = document.getElementById("ppr-section-header");
const pprSectionMeta = document.getElementById("ppr-section-meta");

// --- Анализ ---
const analysisDrop = document.getElementById("analysis-drop");
const fileAnalysis = document.getElementById("file-analysis");
const analysisFilesHint = document.getElementById("analysis-files-hint");
const btnAnalyze = document.getElementById("btn-analyze");

// --- Статус ---
const statusBadge = document.getElementById("status-badge");
const statusBody = document.getElementById("status-body");

// --- Состояние ---
let currentPPR = null;
let currentProfile = null;
let selectedAnalysisFiles = [];


// ============================================================
// Стройка
// ============================================================

async function loadSite() {
    try {
        const site = await API.getSite(siteId);
        siteTitle.textContent = site.name;
    } catch (e) {
        siteTitle.textContent = "Ошибка загрузки";
        console.error("loadSite error:", e);
    }
}


// ============================================================
// Статус — заглушка
// ============================================================

function renderStatus() {
    statusBadge.textContent = "Недостаточно данных";
    statusBadge.className = "status-card-badge unknown";

    statusBody.innerHTML = `
        <div class="status-card-empty">
            Статус будет рассчитан после анализа кадров и сопоставления
            с планом работ.
        </div>
    `;
}


// ============================================================
// Профиль объекта
// ============================================================

async function loadProfile() {
    try {
        currentProfile = await API.getProfile(siteId);
        renderProfile(currentProfile);
    } catch (e) {
        console.error("loadProfile error:", e);
        profileSection.innerHTML = `
            <div class="error-box">
                <strong>Не удалось загрузить профиль</strong>
                <code>${escapeHtml(e.message)}</code>
            </div>
        `;
    }
}


function renderProfile(profile) {
    // если null — берём дефолты ObjectProfile
    const p = profile || {
        site_length_m: null,
        site_width_m: null,
        building_length_m: null,
        building_width_m: null,
        floors: null,
        floor_height_m: 3.0,
        pit_depth_m: 0.0,
        wall_thickness_m: 0.51,
        slab_thickness_m: 0.2,
        foundation_slab_thickness_m: 0.4,
        prep_thickness_m: 0.1,
        gravel_base_thickness_m: 0.2,
        sand_base_thickness_m: 0.15,
        pit_slope_coef: 1.15,
        roof_slope_coef: 1.05,
    };

    const src = profile?.profile_source || "manual";
    profileSourceBadge.textContent = src;
    profileSourceBadge.className = `badge badge-${src}`;

    profileSection.innerHTML = `
        <div class="profile-grid">
            <fieldset class="profile-group">
                <legend>Участок</legend>
                ${profileInput("site_length_m", "Длина участка, м", p.site_length_m)}
                ${profileInput("site_width_m", "Ширина участка, м", p.site_width_m)}
            </fieldset>

            <fieldset class="profile-group">
                <legend>Здание</legend>
                ${profileInput("building_length_m", "Длина здания, м", p.building_length_m)}
                ${profileInput("building_width_m", "Ширина здания, м", p.building_width_m)}
                ${profileInput("floors", "Этажность", p.floors)}
                ${profileInput("floor_height_m", "Высота этажа, м", p.floor_height_m)}
            </fieldset>

            <fieldset class="profile-group">
                <legend>Котлован</legend>
                ${profileInput("pit_depth_m", "Глубина котлована, м", p.pit_depth_m)}
                ${profileInput("pit_slope_coef", "Коэф. откосов", p.pit_slope_coef)}
            </fieldset>

            <fieldset class="profile-group">
                <legend>Конструктив</legend>
                ${profileInput("wall_thickness_m", "Толщина стен, м", p.wall_thickness_m)}
                ${profileInput("slab_thickness_m", "Толщина перекрытия, м", p.slab_thickness_m)}
                ${profileInput("foundation_slab_thickness_m", "Толщина фундаментной плиты, м", p.foundation_slab_thickness_m)}
                ${profileInput("roof_slope_coef", "Коэф. уклона кровли", p.roof_slope_coef)}
            </fieldset>
        </div>
    `;
}


function profileInput(name, label, value) {
    return `
        <label class="profile-field">
            <span>${escapeHtml(label)}</span>
            <input type="number" step="0.01" data-profile-field="${name}"
                   value="${value ?? ""}">
        </label>
    `;
}


function collectProfile() {
    const data = {};
    profileSection.querySelectorAll("[data-profile-field]").forEach(input => {
        const key = input.dataset.profileField;
        const val = input.value.trim();
        data[key] = val === "" ? null : parseFloat(val);
    });
    return data;
}


if (btnSaveProfile) {
    btnSaveProfile.addEventListener("click", async () => {
        const data = collectProfile();
        try {
            await API.patchProfile(siteId, data);
            await loadProfile();
            alert("Профиль сохранён");
        } catch (err) {
            alert(`Ошибка: ${err.message}`);
        }
    });
}


// ============================================================
// Документы
// ============================================================

async function loadDocuments() {
    try {
        const ppr = await API.getPPR(siteId);
        renderDocuments(ppr);
    } catch (e) {
        console.error("loadDocuments error:", e);
        documentsSection.innerHTML = `
            <div class="error-box">
                <strong>Не удалось загрузить документы</strong>
                <code>${escapeHtml(e.message)}</code>
            </div>
        `;
    }
}


function renderDocuments(ppr) {
    const items = [];

    if (ppr.has_ppr_file) {
        items.push({
            kind: "ppr",
            icon: "PDF",
            name: "Проект производства работ (ППР)",
            meta: "PDF-документ",
            url: API.downloadPPRUrl(siteId),
        });
    }

    if (ppr.has_calendar_file) {
        items.push({
            kind: "calendar",
            icon: "CSV",
            name: "Календарный план работ",
            meta: "CSV-файл",
            url: API.downloadCalendarUrl(siteId),
        });
    }

    if (ppr.frames_count) {
        items.push({
            kind: "frames",
            icon: "IMG",
            name: "Кадры с площадки",
            meta: `${ppr.frames_count} файлов`,
            url: null,
        });
    }

    if (!items.length) {
        documentsSection.innerHTML = `
            <div class="loading">Документы не загружены</div>
        `;
        return;
    }

    documentsSection.innerHTML = items.map(item => `
        <div class="document-item">
            <div class="document-icon">${item.icon}</div>
            <div class="document-info">
                <div class="document-name">${escapeHtml(item.name)}</div>
                <div class="document-meta">${escapeHtml(item.meta)}</div>
            </div>
            ${item.url
                ? `<a href="${item.url}" class="btn document-download" download>Скачать</a>`
                : `<span class="document-tag">на сервере</span>`
            }
        </div>
    `).join("");
}


// ============================================================
// Утилита — сортировка Job по дате начала
// ============================================================

function sortJobs(jobs) {
    if (!jobs) return;
    jobs.sort((a, b) => {
        const da = a.start_datetime || "9999-12-31";
        const db = b.start_datetime || "9999-12-31";
        return da.localeCompare(db);
    });
}


// ============================================================
// ППР — загрузка и рендер
// ============================================================

async function loadPPR() {
    try {
        currentPPR = await API.getPPR(siteId);
        sortJobs(currentPPR.jobs);
        renderPPRSectionMeta(currentPPR);
        renderPPR(currentPPR);
    } catch (e) {
        console.error("loadPPR error:", e);

        pprSectionMeta.textContent = "";
        pprContent.innerHTML = `
            <div class="error-box">
                <strong>Не удалось загрузить ППР</strong>
                <code>${escapeHtml(e.message)}</code>
            </div>
        `;
    }
}


function renderPPRSectionMeta(ppr) {
    if (!ppr.jobs || !ppr.jobs.length) {
        pprSectionMeta.textContent = "ППР не инициализирован";
        return;
    }

    const jobs = ppr.jobs.length;
    const tasks = ppr.jobs.reduce((acc, j) => acc + (j.tasks?.length || 0), 0);
    pprSectionMeta.textContent = `${jobs} видов работ · ${tasks} операций`;
}


function renderPPR(ppr, preserveOpen = true) {
    // сохраняем открытые аккордеоны
    const openJobs = new Set();
    const openTasks = new Set();

    if (preserveOpen) {
        pprContent.querySelectorAll(".job-accordion.open").forEach(el => {
            openJobs.add(parseInt(el.dataset.jobIndex));
        });
        pprContent.querySelectorAll(".task-accordion.open").forEach(el => {
            const jobIdx = parseInt(el.closest(".job-accordion").dataset.jobIndex);
            const taskIdx = parseInt(el.dataset.taskIndex);
            openTasks.add(`${jobIdx}:${taskIdx}`);
        });
    }

    if (!ppr.jobs || !ppr.jobs.length) {
        pprContent.innerHTML = `<div class="loading">ППР не инициализирован</div>`;
        return;
    }

    let html = "";

    ppr.jobs.forEach((job, jobIndex) => {
        html += renderJob(job, jobIndex);
    });

    pprContent.innerHTML = html;

    // восстанавливаем открытые
    if (preserveOpen) {
        pprContent.querySelectorAll(".job-accordion").forEach(el => {
            if (openJobs.has(parseInt(el.dataset.jobIndex))) el.classList.add("open");
        });
        pprContent.querySelectorAll(".task-accordion").forEach(el => {
            const jobIdx = parseInt(el.closest(".job-accordion").dataset.jobIndex);
            const taskIdx = parseInt(el.dataset.taskIndex);
            if (openTasks.has(`${jobIdx}:${taskIdx}`)) el.classList.add("open");
        });
    }

    attachAccordionHandlers();
    attachEditHandlers();
    attachDeleteHandlers();
    attachAddHandlers();
}


function renderJob(job, jobIndex) {
    const taskCount = (job.tasks || []).length;

    return `
        <div class="accordion job-accordion readonly" data-job-index="${jobIndex}">
            <div class="accordion-header" data-toggle>
                <span class="accordion-arrow">▸</span>
                <span class="accordion-title">${escapeHtml(job.name)}</span>
                <span class="accordion-meta">${formatDate(job.start_datetime) || "—"} → ${formatDate(job.stop_datetime) || "—"}</span>
                <span class="accordion-meta">${taskCount} операций</span>
                <div class="accordion-actions">
                    <button type="button" class="btn-edit-job">Изменить</button>
                    <button type="button" class="btn-delete-job" title="Удалить">×</button>
                </div>
            </div>
            <div class="accordion-body">
                <div class="job-fields">
                    <input type="text" class="job-name" value="${escapeAttr(job.name)}" placeholder="Название" disabled>
                    <input type="text" class="job-code" value="${escapeAttr(job.matched_catalog_code || "")}" placeholder="Код" disabled>
                </div>
                <div class="job-fields dates">
                    ${renderDateInput("job-start", job.start_datetime)}
                    ${renderDateInput("job-stop", job.stop_datetime)}
                </div>
                <div class="accordion-subtoolbar">
                    <button type="button" class="btn-link btn-add-task">+ Операция</button>
                </div>
                ${(job.tasks || []).map((t, ti) => renderTask(t, jobIndex, ti)).join("")}
            </div>
        </div>
    `;
}


function renderTask(task, jobIndex, taskIndex) {
    const allocCount = (task.allocations || []).length;

    return `
        <div class="accordion task-accordion readonly" data-task-index="${taskIndex}">
            <div class="accordion-header" data-toggle>
                <span class="accordion-arrow">▸</span>
                <span class="accordion-title task-title">${escapeHtml(task.name)}</span>
                <span class="accordion-meta">${task.volume ?? "—"} ${escapeHtml(task.unit || "")}</span>
                <span class="accordion-meta">${formatDate(task.start_datetime) || "—"} → ${formatDate(task.stop_datetime) || "—"}</span>
                <div class="accordion-actions">
                    <button type="button" class="btn-edit-task">Изменить</button>
                    <button type="button" class="btn-delete-task" title="Удалить">×</button>
                </div>
            </div>
            <div class="accordion-body">
                <div class="task-fields">
                    <input type="text" class="task-name" value="${escapeAttr(task.name)}" placeholder="Название" disabled>
                    <input type="number" class="task-volume" value="${task.volume ?? ""}" step="0.01" placeholder="Объём" disabled>
                    <select class="task-unit" disabled>
                        ${renderUnitOptions(task.unit)}
                    </select>
                </div>
                <div class="task-fields dates">
                    ${renderDateInput("task-start", task.start_datetime)}
                    ${renderDateInput("task-stop", task.stop_datetime)}
                </div>
                <div class="accordion-subtoolbar">
                    <button type="button" class="btn-link btn-add-alloc">+ Ресурс</button>
                </div>
                ${allocCount ? `
                    <div class="allocations">
                        <div class="allocation-header">РЕСУРСЫ</div>
                        ${(task.allocations || []).map((a, ai) => renderAllocation(a, ai)).join("")}
                    </div>
                ` : ""}
            </div>
        </div>
    `;
}


function renderAllocation(alloc, allocIndex) {
    return `
        <div class="allocation-row" data-alloc-index="${allocIndex}">
            <input type="text" class="alloc-name" value="${escapeAttr(alloc.resource_name)}" placeholder="Ресурс" disabled>
            <select class="alloc-unit" disabled>
                ${renderUnitOptions(alloc.unit)}
            </select>
            <input type="number" class="alloc-qty" value="${alloc.quantity ?? ""}" step="0.01" placeholder="Кол-во" disabled>
            ${renderDateInput("alloc-start", alloc.start_datetime)}
            ${renderDateInput("alloc-stop", alloc.stop_datetime)}
            <button type="button" class="btn-delete-alloc" title="Удалить">×</button>
        </div>
    `;
}


function renderDateInput(className, value) {
    return `<input type="text"
                   class="${className} date-input"
                   value="${formatDateRu(value)}"
                   placeholder="дд.мм.гггг"
                   maxlength="10"
                   disabled>`;
}


function renderUnitOptions(currentUnit) {
    return UNITS.map(u =>
        `<option value="${escapeAttr(u)}" ${u === currentUnit ? "selected" : ""}>${escapeHtml(u)}</option>`
    ).join("");
}


// ============================================================
// Аккордеоны (Job / Task)
// ============================================================

function attachAccordionHandlers() {
    pprContent.querySelectorAll("[data-toggle]").forEach(header => {
        header.addEventListener("click", (e) => {
            if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "BUTTON") return;
            const accordion = header.closest(".accordion");
            accordion.classList.toggle("open");
        });
    });
}


// ============================================================
// Режим редактирования
// ============================================================

function attachEditHandlers() {
    pprContent.querySelectorAll(".btn-edit-job").forEach(btn => {
        btn.addEventListener("click", (e) => {
            e.stopPropagation();
            enterEditMode(btn.closest(".job-accordion"), "job");
        });
    });

    pprContent.querySelectorAll(".btn-edit-task").forEach(btn => {
        btn.addEventListener("click", (e) => {
            e.stopPropagation();
            enterEditMode(btn.closest(".task-accordion"), "task");
        });
    });
}


function enterEditMode(element, kind) {
    element.classList.remove("readonly");
    element.querySelectorAll("input, select").forEach(input => {
        input.disabled = false;
    });

    // гарантированно открыт
    element.classList.add("open");

    const actions = element.querySelector(".accordion-actions");
    actions.innerHTML = `
        <button type="button" class="btn-save-inline">Сохранить</button>
        <button type="button" class="btn-cancel-inline">Отмена</button>
    `;

    actions.querySelector(".btn-save-inline").addEventListener("click", async (e) => {
        e.stopPropagation();
        await saveInlineAndPersist(element, kind);
        exitEditMode(element, kind);
    });

    actions.querySelector(".btn-cancel-inline").addEventListener("click", (e) => {
        e.stopPropagation();
        cancelInline(element, kind);
    });
}


function exitEditMode(element, kind) {
    element.classList.add("readonly");
    element.querySelectorAll("input, select").forEach(input => {
        input.disabled = true;
    });

    // оставляем открытым
    element.classList.add("open");

    const actions = element.querySelector(".accordion-actions");
    const label = kind === "job" ? "btn-edit-job" : "btn-edit-task";
    actions.innerHTML = `
        <button type="button" class="${label}">Изменить</button>
        <button type="button" class="btn-delete-${kind}" title="Удалить">×</button>
    `;

    actions.querySelector(`.${label}`).addEventListener("click", (e) => {
        e.stopPropagation();
        enterEditMode(element, kind);
    });

    actions.querySelector(`.btn-delete-${kind}`).addEventListener("click", (e) => {
        e.stopPropagation();
        handleDelete(element, kind);
    });
}


function cancelInline(element, kind) {
    if (kind === "job") {
        const jobIndex = parseInt(element.dataset.jobIndex);
        const job = currentPPR.jobs[jobIndex];

        element.querySelector(".job-name").value = job.name || "";
        element.querySelector(".job-code").value = job.matched_catalog_code || "";
        setDateVal(element.querySelector(".job-start"), job.start_datetime);
        setDateVal(element.querySelector(".job-stop"), job.stop_datetime);

    } else if (kind === "task") {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.dataset.taskIndex);
        const task = currentPPR.jobs[jobIndex].tasks[taskIndex];

        element.querySelector(".task-name").value = task.name || "";
        element.querySelector(".task-volume").value = task.volume ?? "";
        element.querySelector(".task-unit").value = task.unit || "?";
        setDateVal(element.querySelector(".task-start"), task.start_datetime);
        setDateVal(element.querySelector(".task-stop"), task.stop_datetime);

        element.querySelectorAll(".allocation-row").forEach(allocEl => {
            const allocIndex = parseInt(allocEl.dataset.allocIndex);
            const alloc = task.allocations[allocIndex];

            allocEl.querySelector(".alloc-name").value = alloc.resource_name || "";
            allocEl.querySelector(".alloc-unit").value = alloc.unit || "?";
            allocEl.querySelector(".alloc-qty").value = alloc.quantity ?? "";
            setDateVal(allocEl.querySelector(".alloc-start"), alloc.start_datetime);
            setDateVal(allocEl.querySelector(".alloc-stop"), alloc.stop_datetime);
        });
    }

    exitEditMode(element, kind);
}


async function saveInlineAndPersist(element, kind) {
    saveInline(element, kind);
    const ok = await persistPPR();
    if (ok) {
        renderPPRSectionMeta(currentPPR);
    }
}


function saveInline(element, kind) {
    if (kind === "job") {
        const jobIndex = parseInt(element.dataset.jobIndex);
        collectJobFromDom(element, jobIndex);
    } else {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.dataset.taskIndex);
        collectTaskFromDom(element, jobIndex, taskIndex);
    }

    const title = element.querySelector(".accordion-title");
    const meta = element.querySelectorAll(".accordion-meta");

    if (kind === "job") {
        const job = currentPPR.jobs[parseInt(element.dataset.jobIndex)];
        title.textContent = job.name;
        meta[0].textContent = `${formatDate(job.start_datetime) || "—"} → ${formatDate(job.stop_datetime) || "—"}`;
    } else {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.dataset.taskIndex);
        const task = currentPPR.jobs[jobIndex].tasks[taskIndex];
        title.textContent = task.name;
        meta[0].textContent = `${task.volume ?? "—"} ${task.unit || ""}`;
        meta[1].textContent = `${formatDate(task.start_datetime) || "—"} → ${formatDate(task.stop_datetime) || "—"}`;
    }
}


// ============================================================
// Сбор несохранённых правок из DOM в currentPPR
// ============================================================

function flushAllEdits() {
    pprContent.querySelectorAll(".accordion:not(.readonly)").forEach(accordion => {
        if (accordion.classList.contains("job-accordion")) {
            const jobIndex = parseInt(accordion.dataset.jobIndex);
            collectJobFromDom(accordion, jobIndex);
        } else if (accordion.classList.contains("task-accordion")) {
            const jobIndex = parseInt(accordion.closest(".job-accordion").dataset.jobIndex);
            const taskIndex = parseInt(accordion.dataset.taskIndex);
            collectTaskFromDom(accordion, jobIndex, taskIndex);
        }
    });
}


function collectJobFromDom(element, jobIndex) {
    const job = currentPPR.jobs[jobIndex];
    if (!job) return;

    job.name = element.querySelector(".job-name").value;
    job.matched_catalog_code = element.querySelector(".job-code").value || null;

    let start = readDateInput(element.querySelector(".job-start"));
    let stop = readDateInput(element.querySelector(".job-stop"));

    if (start && stop && stop < start) {
        stop = start;
        const stopEl = element.querySelector(".job-stop");
        if (stopEl) stopEl.value = formatDateRu(start);
    }

    job.start_datetime = start;
    job.stop_datetime = stop;
}


function collectTaskFromDom(element, jobIndex, taskIndex) {
    const task = currentPPR.jobs[jobIndex]?.tasks[taskIndex];
    if (!task) return;

    task.name = element.querySelector(".task-name").value;
    task.unit = element.querySelector(".task-unit").value;
    task.volume = parseFloat(element.querySelector(".task-volume").value) || null;

    let tStart = readDateInput(element.querySelector(".task-start"));
    let tStop = readDateInput(element.querySelector(".task-stop"));

    if (tStart && tStop && tStop < tStart) {
        tStop = tStart;
        const stopEl = element.querySelector(".task-stop");
        if (stopEl) stopEl.value = formatDateRu(tStart);
    }

    task.start_datetime = tStart;
    task.stop_datetime = tStop;

    element.querySelectorAll(".allocation-row").forEach(allocEl => {
        const allocIndex = parseInt(allocEl.dataset.allocIndex);
        const alloc = task.allocations[allocIndex];
        if (!alloc) return;

        alloc.resource_name = allocEl.querySelector(".alloc-name").value;
        alloc.unit = allocEl.querySelector(".alloc-unit").value;
        alloc.quantity = parseFloat(allocEl.querySelector(".alloc-qty").value) || null;

        let aStart = readDateInput(allocEl.querySelector(".alloc-start"));
        let aStop = readDateInput(allocEl.querySelector(".alloc-stop"));

        if (aStart && aStop && aStop < aStart) {
            aStop = aStart;
            const stopEl = allocEl.querySelector(".alloc-stop");
            if (stopEl) stopEl.value = formatDateRu(aStart);
        }

        alloc.start_datetime = aStart;
        alloc.stop_datetime = aStop;
    });
}


// ============================================================
// Enter → сохранить inline
// ============================================================

pprContent.addEventListener("keydown", async (e) => {
    if (e.key !== "Enter") return;
    const target = e.target;
    if (target.tagName !== "INPUT") return;

    const accordion = target.closest(".accordion");
    if (!accordion || accordion.classList.contains("readonly")) return;

    e.preventDefault();
    const kind = accordion.classList.contains("job-accordion") ? "job" : "task";
    await saveInlineAndPersist(accordion, kind);
    exitEditMode(accordion, kind);
});


// ============================================================
// Маска для дат дд.мм.гггг
// ============================================================

pprContent.addEventListener("input", (e) => {
    const el = e.target;
    if (!el.classList.contains("date-input")) return;
    if (el.disabled) return;

    let v = el.value.replace(/\D/g, "");
    if (v.length > 8) v = v.slice(0, 8);

    let out = "";
    if (v.length > 0) out += v.slice(0, 2);
    if (v.length > 2) out += "." + v.slice(2, 4);
    if (v.length > 4) out += "." + v.slice(4, 8);
    el.value = out;
});


// ============================================================
// CRUD — удаление
// ============================================================

function attachDeleteHandlers() {
    pprContent.querySelectorAll(".btn-delete-job").forEach(btn => {
        btn.addEventListener("click", (e) => {
            e.stopPropagation();
            handleDelete(btn.closest(".job-accordion"), "job");
        });
    });

    pprContent.querySelectorAll(".btn-delete-task").forEach(btn => {
        btn.addEventListener("click", (e) => {
            e.stopPropagation();
            handleDelete(btn.closest(".task-accordion"), "task");
        });
    });

    pprContent.querySelectorAll(".btn-delete-alloc").forEach(btn => {
        btn.addEventListener("click", (e) => {
            e.stopPropagation();
            handleDelete(btn.closest(".allocation-row"), "alloc");
        });
    });
}


async function handleDelete(element, kind) {
    if (!confirm("Удалить?")) return;

    flushAllEdits();

    if (kind === "job") {
        const jobIndex = parseInt(element.dataset.jobIndex);
        currentPPR.jobs.splice(jobIndex, 1);

    } else if (kind === "task") {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.dataset.taskIndex);
        currentPPR.jobs[jobIndex].tasks.splice(taskIndex, 1);

    } else if (kind === "alloc") {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.closest(".task-accordion").dataset.taskIndex);
        const allocIndex = parseInt(element.dataset.allocIndex);
        currentPPR.jobs[jobIndex].tasks[taskIndex].allocations.splice(allocIndex, 1);
    }

    const ok = await persistPPR();
    if (ok) {
        renderPPR(currentPPR);
        renderPPRSectionMeta(currentPPR);
    }
}


// ============================================================
// CRUD — добавление
// ============================================================

function attachAddHandlers() {
    const btnAddJob = document.getElementById("btn-add-job");
    if (btnAddJob) {
        btnAddJob.addEventListener("click", async () => {
            flushAllEdits();

            currentPPR.jobs.push({
                name: "Новый вид работ",
                matched_catalog_code: null,
                start_datetime: null,
                stop_datetime: null,
                tasks: [],
            });

            const ok = await persistPPR();
            if (ok) {
                renderPPR(currentPPR);
                renderPPRSectionMeta(currentPPR);
            }
        });
    }

    pprContent.querySelectorAll(".btn-add-task").forEach(btn => {
        btn.addEventListener("click", async (e) => {
            e.stopPropagation();
            flushAllEdits();

            const jobEl = btn.closest(".job-accordion");
            const jobIndex = parseInt(jobEl.dataset.jobIndex);

            currentPPR.jobs[jobIndex].tasks.push({
                name: "Новая операция",
                unit: "м³",
                volume: null,
                start_datetime: null,
                stop_datetime: null,
                allocations: [],
            });

            const ok = await persistPPR();
            if (ok) {
                renderPPR(currentPPR);
                renderPPRSectionMeta(currentPPR);
            }
        });
    });

    pprContent.querySelectorAll(".btn-add-alloc").forEach(btn => {
        btn.addEventListener("click", async (e) => {
            e.stopPropagation();
            flushAllEdits();

            const taskEl = btn.closest(".task-accordion");
            const jobEl = taskEl.closest(".job-accordion");
            const jobIndex = parseInt(jobEl.dataset.jobIndex);
            const taskIndex = parseInt(taskEl.dataset.taskIndex);

            currentPPR.jobs[jobIndex].tasks[taskIndex].allocations.push({
                resource_name: "Новый ресурс",
                resource_kind: "machinery",
                quantity: null,
                unit: "маш.-час",
                start_datetime: null,
                stop_datetime: null,
            });

            const ok = await persistPPR();
            if (ok) {
                renderPPR(currentPPR);
                renderPPRSectionMeta(currentPPR);
            }
        });
    });
}


// ============================================================
// persistPPR
// ============================================================

async function persistPPR() {
    try {
        await API.updatePPR(siteId, { jobs: currentPPR.jobs });
        return true;
    } catch (err) {
        alert(`Ошибка сохранения: ${err.message}`);
        return false;
    }
}


// ============================================================
// ППР-секция — аккордеон
// ============================================================

if (pprSectionHeader) {
    pprSectionHeader.addEventListener("click", () => {
        pprSection.classList.toggle("open");
    });
}


// ============================================================
// Анализ — загрузка файлов + запуск
// ============================================================

if (fileAnalysis) {
    fileAnalysis.addEventListener("change", (e) => {
        selectedAnalysisFiles = Array.from(e.target.files);
        updateAnalysisHint();
    });
}


if (analysisDrop) {
    ["dragenter", "dragover"].forEach(evt => {
        analysisDrop.addEventListener(evt, (e) => {
            e.preventDefault();
            analysisDrop.classList.add("dragover");
        });
    });

    ["dragleave", "drop"].forEach(evt => {
        analysisDrop.addEventListener(evt, (e) => {
            e.preventDefault();
            analysisDrop.classList.remove("dragover");
        });
    });

    analysisDrop.addEventListener("drop", (e) => {
        const files = Array.from(e.dataTransfer.files).filter(f => f.type.startsWith("image/"));
        if (files.length) {
            selectedAnalysisFiles = files;
            updateAnalysisHint();
        }
    });
}


function updateAnalysisHint() {
    if (!selectedAnalysisFiles.length) {
        analysisFilesHint.textContent = "или нажмите, чтобы выбрать файлы";
        btnAnalyze.disabled = true;
    } else {
        analysisFilesHint.textContent = `Выбрано файлов: ${selectedAnalysisFiles.length}`;
        btnAnalyze.disabled = false;
    }
}


if (btnAnalyze) {
    btnAnalyze.addEventListener("click", async () => {
        if (!selectedAnalysisFiles.length) return;

        btnAnalyze.disabled = true;
        analysisResult.innerHTML = `<div class="loading">Анализ</div>`;

        try {
            const result = await API.analyzeFrames(siteId, selectedAnalysisFiles);
            renderAnalysis(result);
        } catch (err) {
            analysisResult.innerHTML = `<div class="loading">Ошибка: ${escapeHtml(err.message)}</div>`;
        } finally {
            btnAnalyze.disabled = false;
        }
    });
}


function renderAnalysis(result) {
    if (!result.statuses.length) {
        analysisResult.innerHTML = `<div class="loading">Нет данных для анализа</div>`;
        return;
    }

    analysisResult.innerHTML = result.statuses.map(s => `
        <div class="analysis-item ${s.status}">
            <div>${escapeHtml(s.job_name)}</div>
            <div><span class="status-badge ${s.status}">${s.status}</span></div>
            <div>${escapeHtml(s.comment || "")}</div>
        </div>
    `).join("");
}


// ============================================================
// Кнопки развернуть/свернуть ППР
// ============================================================

const btnExpandAll = document.getElementById("btn-expand-all");
const btnCollapseAll = document.getElementById("btn-collapse-all");

if (btnExpandAll) {
    btnExpandAll.addEventListener("click", () => {
        pprContent.querySelectorAll(".accordion").forEach(el => el.classList.add("open"));
    });
}

if (btnCollapseAll) {
    btnCollapseAll.addEventListener("click", () => {
        pprContent.querySelectorAll(".accordion").forEach(el => el.classList.remove("open"));
    });
}


// ============================================================
// Drawer
// ============================================================

function openDrawer() {
    drawer.classList.remove("hidden");
    drawerOverlay.classList.remove("hidden");
}

function closeDrawer() {
    drawer.classList.add("hidden");
    drawerOverlay.classList.add("hidden");
}

if (btnSettings) {
    btnSettings.addEventListener("click", openDrawer);
}

if (btnDrawerClose) {
    btnDrawerClose.addEventListener("click", closeDrawer);
}

if (drawerOverlay) {
    drawerOverlay.addEventListener("click", closeDrawer);
}

document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !drawer.classList.contains("hidden")) {
        closeDrawer();
    }
});


// ============================================================
// Аккордеоны в drawer
// ============================================================

function attachDrawerAccordions() {
    drawer.querySelectorAll("[data-toggle]").forEach(header => {
        header.addEventListener("click", () => {
            const section = header.closest("[data-accordion]");
            if (section) section.classList.toggle("open");
        });
    });
}


// ============================================================
// Утилиты — даты
// ============================================================

function formatDateRu(value) {
    if (!value) return "";
    const d = value.slice(0, 10);
    const parts = d.split("-");
    if (parts.length !== 3) return "";
    const [y, m, day] = parts;
    return `${day}.${m}.${y}`;
}


function parseDateRu(value) {
    if (!value) return null;
    const m = value.match(/^(\d{2})\.(\d{2})\.(\d{4})$/);
    if (!m) return null;

    const day = parseInt(m[1], 10);
    const month = parseInt(m[2], 10);
    const year = parseInt(m[3], 10);

    if (month < 1 || month > 12) return null;
    if (day < 1 || day > 31) return null;
    if (year < 1900 || year > 2100) return null;

    const d = new Date(year, month - 1, day);
    if (d.getFullYear() !== year || d.getMonth() !== month - 1 || d.getDate() !== day) {
        return null;
    }

    const dd = String(day).padStart(2, "0");
    const mm = String(month).padStart(2, "0");
    return `${year}-${mm}-${dd}T00:00:00`;
}


function readDateInput(el) {
    if (!el || !el.value) return null;
    return parseDateRu(el.value);
}


function setDateVal(el, value) {
    if (el) el.value = formatDateRu(value);
}


function formatDate(value) {
    return formatDateRu(value);
}


// ============================================================
// Утилиты — прочее
// ============================================================

function escapeHtml(str) {
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}


function escapeAttr(str) {
    return escapeHtml(str).replace(/"/g, "&quot;");
}


// ============================================================
// Запуск
// ============================================================

loadSite();
renderStatus();
loadProfile();
loadPPR();
loadDocuments();
attachDrawerAccordions();