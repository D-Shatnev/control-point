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

// --- Инициализация ---
const initSection = document.getElementById("init-section");
const initStatus = document.getElementById("init-status");
const btnInitialize = document.getElementById("btn-initialize");

let initPPRFile = null;
let initCSVFile = null;
let initCSVFramesFile = null;
let initFrames = [];

// --- Анализ ---
const analysisHero = document.querySelector(".analysis-hero");
const analysisDrop = document.getElementById("analysis-drop");
const fileAnalysis = document.getElementById("file-analysis");
const analysisFilesHint = document.getElementById("analysis-files-hint");
const btnAnalyze = document.getElementById("btn-analyze");

// --- Статус / алерты / этапы ---
const statusCard = document.getElementById("status-card");
const alertsSection = document.getElementById("alerts-section");
const alertsList = document.getElementById("alerts-list");
const stagesSection = document.getElementById("stages-section");
const stagesList = document.getElementById("stages-list");
const unplannedSection = document.getElementById("unplanned-section");
const unplannedList = document.getElementById("unplanned-list");

// --- Состояние ---
let currentDocument = null;
let currentProfile = null;
let selectedAnalysisFiles = [];

const RING_CIRCUMFERENCE = 326.7;  // 2π·52


// ============================================================
// Демо-данные для визуальной отладки
// ============================================================

const DEMO_DASHBOARD = {
    project_status: {
        total_progress_percent: 42,
        global_health: "green",
        current_stage_ids: [5, 6, 7],
        last_observed_at: "2024-09-15T12:34:00+03:00",
        analytics_as_of: "2024-09-15T12:34:00+03:00",
    },
    stages: [
        { id: 1,  name: "Разработка грунта",    status: "completed", progress_percent: 100,
          metrics: { planned_hours: 120, fact_hours: 120, remaining_hours: 0 },
          insight: "Этап завершён в срок" },
        { id: 2,  name: "Бетонная подготовка",  status: "completed", progress_percent: 100,
          metrics: { planned_hours: 48, fact_hours: 48, remaining_hours: 0 },
          insight: "Этап завершён" },
        { id: 3,  name: "Армокаркас",            status: "completed", progress_percent: 100,
          metrics: { planned_hours: 220, fact_hours: 220, remaining_hours: 0 },
          insight: "Без отклонений" },
        { id: 4,  name: "Монолитные плиты",      status: "green",     progress_percent: 75,
          metrics: { planned_hours: 480, fact_hours: 360, remaining_hours: 120 },
          insight: "Идём по графику" },
        { id: 5,  name: "Монолит 3 этаж",        status: "green",     progress_percent: 60,
          metrics: { planned_hours: 320, fact_hours: 192, remaining_hours: 128 },
          insight: "Опережение на 4%" },
        { id: 6,  name: "Кровля",                status: "green",     progress_percent: 45,
          metrics: { planned_hours: 180, fact_hours: 81, remaining_hours: 99 },
          insight: "Без отклонений" },
        { id: 7,  name: "Фасад",                 status: "green",     progress_percent: 30,
          metrics: { planned_hours: 260, fact_hours: 78, remaining_hours: 182 },
          insight: "По графику" },
        { id: 8,  name: "Вентиляция",            status: "warning",   progress_percent: 40,
          metrics: { planned_hours: 140, fact_hours: 56, remaining_hours: 84 },
          insight: "Требуется ускорение на 12%" },
        { id: 9,  name: "Электрика",             status: "warning",   progress_percent: 25,
          metrics: { planned_hours: 200, fact_hours: 50, remaining_hours: 150 },
          insight: "Отставание на 8 часов" },
        { id: 10, name: "Отделка",               status: "red",       progress_percent: 10,
          metrics: { planned_hours: 420, fact_hours: 42, remaining_hours: 378 },
          insight: "Критическое отставание, дедлайн под угрозой" },
        { id: 11, name: "Благоустройство",       status: "untracked", progress_percent: null,
          metrics: { planned_hours: 160, fact_hours: 0, remaining_hours: 160 },
          insight: "Нет визуальных данных" },
        { id: 12, name: "Озеленение",            status: "untracked", progress_percent: null,
          metrics: { planned_hours: 60, fact_hours: 0, remaining_hours: 60 },
          insight: "Этап ещё не начат" },
        { id: 13, name: "Наружные сети",         status: "untracked", progress_percent: null,
          metrics: { planned_hours: 100, fact_hours: 0, remaining_hours: 100 },
          insight: "Нет данных" },
        { id: 14, name: "Сдача объекта",         status: "untracked", progress_percent: null,
          metrics: { planned_hours: 40, fact_hours: 0, remaining_hours: 40 },
          insight: "Этап ещё не начат" },
    ],
    project_alerts: [
        {
            type: "blind_spot",
            message: "Нет визуальных данных с 14:00 до 16:00. Расчёт на интервале ненадёжен.",
            starts_at: "2024-09-15T14:00:00+03:00",
            ends_at: "2024-09-15T16:00:00+03:00",
        },
    ],
    unplanned_resources_log: [
        {
            time: "2024-09-15T11:20:00+03:00",
            equipment_class: "mobile_crane",
            name: "Автокран",
            machine_hours: 2.4,
            reason: "no_active_demand",
            message: "Нецелевая техника на объекте. Риск простоя.",
        },
        {
            time: "2024-09-15T22:15:00+03:00",
            equipment_class: "excavator",
            name: "Экскаватор",
            machine_hours: 0.8,
            reason: "off_shift_activity",
            message: "Техника зафиксирована вне рабочей смены и не начислена в факт этапа.",
        },
    ],
};


// ============================================================
// Показ / скрытие основных секций
// ============================================================

function showMainSections() {
    statusCard?.classList.remove("hidden");
    analysisHero?.classList.remove("hidden");
}

function hideMainSections() {
    statusCard?.classList.add("hidden");
    analysisHero?.classList.add("hidden");
    alertsSection?.classList.add("hidden");
    stagesSection?.classList.add("hidden");
    unplannedSection?.classList.add("hidden");
    pprSection?.classList.add("hidden");
}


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
// Инициализация документа
// ============================================================

function resetInitExcept(activeValue) {
    if (activeValue !== "ppr") {
        initPPRFile = null;
        document.getElementById("file-ppr").value = "";
        document.getElementById("file-ppr-name").textContent = "Файл не выбран";
    }
    if (activeValue !== "csv") {
        initCSVFile = null;
        document.getElementById("file-csv").value = "";
        document.getElementById("file-csv-name").textContent = "Файл не выбран";
    }
    if (activeValue !== "csv+frames") {
        initCSVFramesFile = null;
        initFrames = [];
        document.getElementById("file-csv-frames").value = "";
        document.getElementById("file-csv-frames-name").textContent = "Файл не выбран";
        document.getElementById("file-frames").value = "";
        document.getElementById("file-frames-name").textContent = "Файлы не выбраны";
    }
}


function updateInitUI() {
    const checked = document.querySelector('input[name="init-source"]:checked');
    const val = checked?.value;

    document.querySelectorAll(".init-card").forEach(card => {
        const input = card.querySelector('input[type="radio"]');
        card.classList.toggle("active", input.checked);
    });

    let ok = false;
    if (val === "ppr") ok = !!initPPRFile;
    else if (val === "csv") ok = !!initCSVFile;
    else if (val === "csv+frames") ok = !!initCSVFramesFile;

    btnInitialize.disabled = !ok;
}


document.querySelectorAll('input[name="init-source"]').forEach(radio => {
    radio.addEventListener("change", () => {
        resetInitExcept(radio.value);
        updateInitUI();
    });
});


document.querySelectorAll(".init-picker").forEach(picker => {
    picker.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();

        const card = picker.closest(".init-card");
        const radio = card.querySelector('input[name="init-source"]');
        if (radio) radio.checked = true;

        let targetInput;
        if (picker.classList.contains("init-picker-frames")) {
            targetInput = card.querySelector('input[accept="image/*"]');
        } else {
            targetInput = card.querySelector('input[type="file"]:not([accept*="image"])');
        }
        if (targetInput) targetInput.click();

        updateInitUI();
    });
});


document.getElementById("file-ppr").addEventListener("change", (e) => {
    initPPRFile = e.target.files[0] || null;
    document.getElementById("file-ppr-name").textContent =
        initPPRFile ? initPPRFile.name : "Файл не выбран";
    if (initPPRFile) {
        resetInitExcept("ppr");
        document.querySelector('input[name="init-source"][value="ppr"]').checked = true;
    }
    updateInitUI();
});

document.getElementById("file-csv").addEventListener("change", (e) => {
    initCSVFile = e.target.files[0] || null;
    document.getElementById("file-csv-name").textContent =
        initCSVFile ? initCSVFile.name : "Файл не выбран";
    if (initCSVFile) {
        resetInitExcept("csv");
        document.querySelector('input[name="init-source"][value="csv"]').checked = true;
    }
    updateInitUI();
});

document.getElementById("file-csv-frames").addEventListener("change", (e) => {
    initCSVFramesFile = e.target.files[0] || null;
    document.getElementById("file-csv-frames-name").textContent =
        initCSVFramesFile ? initCSVFramesFile.name : "Файл не выбран";
    if (initCSVFramesFile) {
        resetInitExcept("csv+frames");
        document.querySelector('input[name="init-source"][value="csv+frames"]').checked = true;
    }
    updateInitUI();
});

document.getElementById("file-frames").addEventListener("change", (e) => {
    initFrames = Array.from(e.target.files);
    document.getElementById("file-frames-name").textContent =
        initFrames.length ? `Выбрано: ${initFrames.length}` : "Файлы не выбраны";
    updateInitUI();
});


btnInitialize.addEventListener("click", async () => {
    const val = document.querySelector('input[name="init-source"]:checked').value;

    const fd = new FormData();
    if (val === "ppr") {
        fd.append("ppr_file", initPPRFile);
    } else if (val === "csv") {
        fd.append("calendar_file", initCSVFile);
    } else if (val === "csv+frames") {
        fd.append("calendar_file", initCSVFramesFile);
        for (const f of initFrames) fd.append("frames", f);
    }

    btnInitialize.disabled = true;
    setInitStatus("Инициализация (может занять минуту)...", "loading");

    try {
        await API.createDocument(siteId, fd);
        setInitStatus("Готово", "success");
        setTimeout(() => {
            initSection.classList.add("hidden");
            showMainSections();
            renderStatusEmpty();
            loadProfile();
            loadDocuments();
            loadPPR();
        }, 500);
    } catch (err) {
        setInitStatus(`Ошибка: ${err.message}`, "error");
        btnInitialize.disabled = false;
    }
});


function setInitStatus(text, kind) {
    initStatus.textContent = text;
    initStatus.className = `create-status ${kind}`;
}


// ============================================================
// Статус
// ============================================================

function renderStatusEmpty() {
    const badge = document.getElementById("status-badge");
    badge.textContent = "нет данных";
    badge.className = "status-card-badge unknown";

    const ring = document.getElementById("ring-fill");
    if (ring) ring.style.strokeDashoffset = RING_CIRCUMFERENCE;

    const wrap = document.getElementById("status-ring-wrap");
    if (wrap) {
        wrap.classList.remove("health-green", "health-warning", "health-alert", "health-unknown");
        wrap.classList.add("health-unknown");
    }

    const rv = document.getElementById("ring-value");
    const rc = document.getElementById("ring-caption");
    if (rv) rv.textContent = "—";
    if (rc) rc.textContent = "нет данных";

    const bd = document.querySelector(".status-breakdown");
    if (bd) bd.innerHTML = `<div class="breakdown-label">Этапы ещё не рассчитаны</div>`;

    const meta = document.querySelector(".status-meta");
    if (meta) meta.innerHTML = "";

    const ip = document.querySelector(".status-inprogress");
    if (ip) ip.classList.add("hidden");
}


function renderStatus(dashboard) {
    const ps = dashboard.project_status;
    const stages = dashboard.stages || [];
    const health = (ps.global_health || "unknown").toLowerCase();

    const badge = document.getElementById("status-badge");
    badge.textContent = healthLabel(health);
    badge.className = `status-card-badge ${mapHealthClass(health)}`;

    const progress = clamp(ps.total_progress_percent ?? 0, 0, 100);
    const ring = document.getElementById("ring-fill");
    if (ring) ring.style.strokeDashoffset = RING_CIRCUMFERENCE * (1 - progress / 100);

    const wrap = document.getElementById("status-ring-wrap");
    if (wrap) {
        wrap.classList.remove("health-green", "health-warning", "health-alert", "health-unknown");
        wrap.classList.add(`health-${healthClassKey(health)}`);
    }

    const rv = document.getElementById("ring-value");
    const rc = document.getElementById("ring-caption");
    if (rv) rv.textContent = `${Math.round(progress)}%`;
    if (rc) rc.textContent = "готовность";

    const counts = { completed: 0, green: 0, warning: 0, red: 0, untracked: 0 };
    for (const s of stages) {
        const key = (s.status || "untracked").toLowerCase();
        if (key in counts) counts[key]++;
        else counts.untracked++;
    }
    const bd = document.querySelector(".status-breakdown");
    if (bd) {
        bd.innerHTML = `
            ${breakdownRow("completed", "Завершено", counts.completed)}
            ${breakdownRow("green",     "В графике", counts.green)}
            ${breakdownRow("warning",   "Отстают",  counts.warning)}
            ${breakdownRow("red",       "Критично", counts.red)}
            ${breakdownRow("untracked", "Не отслеживается", counts.untracked)}
        `;
    }

    const currentNames = (ps.current_stage_ids || [])
        .map(id => stages.find(s => String(s.id) === String(id))?.name)
        .filter(Boolean);

    const meta = document.querySelector(".status-meta");
    if (meta) {
        meta.innerHTML = `
            <div class="status-meta-row">
                <span class="status-meta-label">Дата последнего наблюдения</span>
                <span class="status-meta-value">${fmtDateTime(ps.last_observed_at)}</span>
            </div>
            <div class="status-meta-row">
                <span class="status-meta-label">Данные рассчитаны на</span>
                <span class="status-meta-value">${fmtDateTime(ps.analytics_as_of)}</span>
            </div>
        `;
    }

    const ip = document.querySelector(".status-inprogress");
    const ipv = document.querySelector(".status-inprogress-value");
    if (ip && ipv) {
        if (currentNames.length) {
            ip.classList.remove("hidden");
            ipv.textContent = currentNames.join(" · ");
        } else {
            ip.classList.add("hidden");
        }
    }
}


function breakdownRow(cls, label, value) {
    return `
        <div class="breakdown-row">
            <span class="breakdown-dot ${cls}"></span>
            <span class="breakdown-label">${escapeHtml(label)}</span>
            <span class="breakdown-value">${value}</span>
        </div>
    `;
}


function healthLabel(health) {
    if (health === "green" || health === "completed") return "по графику";
    if (health === "warning") return "отставание";
    if (health === "red") return "критическое отставание";
    return "нет данных";
}


function mapHealthClass(health) {
    if (health === "green" || health === "completed") return "ok";
    if (health === "warning") return "warning";
    if (health === "red") return "alert";
    return "unknown";
}


function healthClassKey(health) {
    if (health === "green" || health === "completed") return "green";
    if (health === "warning") return "warning";
    if (health === "red") return "alert";
    return "unknown";
}


function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
}


function fmtDateTime(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (isNaN(d.getTime())) return escapeHtml(value);

    const pad = (n) => String(n).padStart(2, "0");
    const date = `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
    const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    return `${date}, ${time}`;
}


// ============================================================
// Алерты
// ============================================================

function renderAlerts(alerts) {
    if (!alerts || !alerts.length) {
        alertsSection.classList.add("hidden");
        return;
    }
    alertsSection.classList.remove("hidden");
    alertsList.innerHTML = alerts.map(a => `
        <div class="alert-item alert-${escapeAttr(a.type)}">
            <div class="alert-type">${escapeHtml(a.type)}</div>
            <div class="alert-message">${escapeHtml(a.message)}</div>
            ${a.starts_at ? `<div class="alert-time">${fmtDateTime(a.starts_at)} → ${fmtDateTime(a.ends_at || "")}</div>` : ""}
        </div>
    `).join("");
}


// ============================================================
// Этапы
// ============================================================

function renderStages(stages) {
    if (!stages || !stages.length) {
        stagesSection.classList.add("hidden");
        return;
    }
    stagesSection.classList.remove("hidden");
    stagesList.innerHTML = stages.map(s => {
        const progress = s.progress_percent != null ? `${s.progress_percent}%` : "—";
        return `
            <div class="stage-card stage-${escapeAttr(s.status)}">
                <div class="stage-header">
                    <span class="stage-name">${escapeHtml(s.name)}</span>
                    <span class="status-badge ${stageBadgeClass(s.status)}">${escapeHtml(stageLabel(s.status))}</span>
                </div>
                <div class="stage-progress">${progress}</div>
                <div class="stage-metrics">
                    <div>План: ${s.metrics?.planned_hours ?? "—"}</div>
                    <div>Факт: ${s.metrics?.fact_hours ?? "—"}</div>
                    <div>Осталось: ${s.metrics?.remaining_hours ?? "—"}</div>
                </div>
                <div class="stage-insight">${escapeHtml(s.insight || "")}</div>
            </div>
        `;
    }).join("");
}


function stageBadgeClass(status) {
    if (status === "completed") return "ahead";
    if (status === "green") return "on_track";
    if (status === "warning") return "not_started";
    if (status === "red") return "behind";
    return "unknown";
}


function stageLabel(status) {
    if (status === "completed") return "завершено";
    if (status === "green") return "по графику";
    if (status === "warning") return "отставание";
    if (status === "red") return "критично";
    return "нет данных";
}


// ============================================================
// Нецелевая техника
// ============================================================

function renderUnplanned(items) {
    if (!items || !items.length) {
        unplannedSection.classList.add("hidden");
        return;
    }
    unplannedSection.classList.remove("hidden");
    unplannedList.innerHTML = items.map(u => `
        <div class="unplanned-item">
            <div class="unplanned-time">${fmtDateTime(u.time)}</div>
            <div class="unplanned-name">${escapeHtml(u.name)}</div>
            <div class="unplanned-hours">${u.machine_hours} маш.-ч</div>
            <div class="unplanned-message">${escapeHtml(u.message)}</div>
        </div>
    `).join("");
}


// ============================================================
// Профиль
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
    const p = profile || {};
    profileSourceBadge.textContent = "manual";
    profileSourceBadge.className = "badge badge-manual";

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
                ${profileInput("pit_depth_m", "Глубина, м", p.pit_depth_m)}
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
            await API.putProfile(siteId, data);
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
        const doc = await API.getDocument(siteId);
        renderDocuments(doc);
    } catch (e) {
        if (e.message.startsWith("HTTP 404")) {
            renderDocuments(null);
            return;
        }
        documentsSection.innerHTML = `
            <div class="error-box">
                <strong>Не удалось загрузить документы</strong>
                <code>${escapeHtml(e.message)}</code>
            </div>
        `;
    }
}


function renderDocuments(doc) {
    if (!doc) {
        documentsSection.innerHTML = `<div class="loading">Документ не загружен</div>`;
        return;
    }
    documentsSection.innerHTML = `
        <div class="document-item">
            <div class="document-icon">ППР</div>
            <div class="document-info">
                <div class="document-name">${escapeHtml(doc.name)}</div>
                <div class="document-meta">${escapeHtml(doc.document_type)} · ${doc.jobs?.length || 0} видов работ</div>
            </div>
        </div>
    `;
}


// ============================================================
// ППР
// ============================================================

async function loadPPR() {
    try {
        currentDocument = await API.getDocument(siteId);
        pprSection.classList.remove("hidden");
        sortJobs(currentDocument.jobs);
        renderPPRSectionMeta(currentDocument);
        renderPPR(currentDocument);
    } catch (e) {
        if (e.message.startsWith("HTTP 404")) {
            pprSection.classList.add("hidden");
            return;
        }
        pprContent.innerHTML = `
            <div class="error-box">
                <strong>Не удалось загрузить ППР</strong>
                <code>${escapeHtml(e.message)}</code>
            </div>
        `;
    }
}


function renderPPRSectionMeta(doc) {
    if (!doc.jobs || !doc.jobs.length) {
        pprSectionMeta.textContent = "ППР не инициализирован";
        return;
    }
    const jobs = doc.jobs.length;
    const tasks = doc.jobs.reduce((acc, j) => acc + (j.tasks?.length || 0), 0);
    pprSectionMeta.textContent = `${jobs} видов работ · ${tasks} операций`;
}


function sortJobs(jobs) {
    if (!jobs) return;
    jobs.sort((a, b) => {
        const da = a.start_datetime || "9999-12-31";
        const db = b.start_datetime || "9999-12-31";
        return da.localeCompare(db);
    });
}


function renderPPR(doc, preserveOpen = true) {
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

    if (!doc.jobs || !doc.jobs.length) {
        pprContent.innerHTML = `<div class="loading">ППР не инициализирован</div>`;
        return;
    }

    pprContent.innerHTML = doc.jobs.map((job, i) => renderJob(job, i)).join("");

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
// Аккордеоны / редактирование / CRUD
// ============================================================

function attachAccordionHandlers() {
    pprContent.querySelectorAll("[data-toggle]").forEach(header => {
        header.addEventListener("click", (e) => {
            if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "BUTTON") return;
            header.closest(".accordion").classList.toggle("open");
        });
    });
}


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
    element.querySelectorAll("input, select").forEach(input => input.disabled = false);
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
    element.querySelectorAll("input, select").forEach(input => input.disabled = true);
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
        const job = currentDocument.jobs[jobIndex];
        element.querySelector(".job-name").value = job.name || "";
        element.querySelector(".job-code").value = job.matched_catalog_code || "";
        setDateVal(element.querySelector(".job-start"), job.start_datetime);
        setDateVal(element.querySelector(".job-stop"), job.stop_datetime);
    } else {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.dataset.taskIndex);
        const task = currentDocument.jobs[jobIndex].tasks[taskIndex];
        element.querySelector(".task-name").value = task.name || "";
        element.querySelector(".task-volume").value = task.volume ?? "";
        element.querySelector(".task-unit").value = task.unit || "?";
        setDateVal(element.querySelector(".task-start"), task.start_datetime);
        setDateVal(element.querySelector(".task-stop"), task.stop_datetime);

        element.querySelectorAll(".allocation-row").forEach(allocEl => {
            const ai = parseInt(allocEl.dataset.allocIndex);
            const alloc = task.allocations[ai];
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
    if (ok) renderPPRSectionMeta(currentDocument);
}


function saveInline(element, kind) {
    if (kind === "job") {
        collectJobFromDom(element, parseInt(element.dataset.jobIndex));
    } else {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.dataset.taskIndex);
        collectTaskFromDom(element, jobIndex, taskIndex);
    }

    const title = element.querySelector(".accordion-title");
    const meta = element.querySelectorAll(".accordion-meta");

    if (kind === "job") {
        const job = currentDocument.jobs[parseInt(element.dataset.jobIndex)];
        title.textContent = job.name;
        meta[0].textContent = `${formatDate(job.start_datetime) || "—"} → ${formatDate(job.stop_datetime) || "—"}`;
    } else {
        const jobIndex = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const taskIndex = parseInt(element.dataset.taskIndex);
        const task = currentDocument.jobs[jobIndex].tasks[taskIndex];
        title.textContent = task.name;
        meta[0].textContent = `${task.volume ?? "—"} ${task.unit || ""}`;
        meta[1].textContent = `${formatDate(task.start_datetime) || "—"} → ${formatDate(task.stop_datetime) || "—"}`;
    }
}


function flushAllEdits() {
    pprContent.querySelectorAll(".accordion:not(.readonly)").forEach(accordion => {
        if (accordion.classList.contains("job-accordion")) {
            collectJobFromDom(accordion, parseInt(accordion.dataset.jobIndex));
        } else if (accordion.classList.contains("task-accordion")) {
            const jobIndex = parseInt(accordion.closest(".job-accordion").dataset.jobIndex);
            const taskIndex = parseInt(accordion.dataset.taskIndex);
            collectTaskFromDom(accordion, jobIndex, taskIndex);
        }
    });
}


function collectJobFromDom(element, jobIndex) {
    const job = currentDocument.jobs[jobIndex];
    if (!job) return;
    job.name = element.querySelector(".job-name").value;
    job.matched_catalog_code = element.querySelector(".job-code").value || null;

    let start = readDateInput(element.querySelector(".job-start"));
    let stop = readDateInput(element.querySelector(".job-stop"));
    if (start && stop && stop < start) {
        stop = start;
        const el = element.querySelector(".job-stop");
        if (el) el.value = formatDateRu(start);
    }
    job.start_datetime = start;
    job.stop_datetime = stop;
}


function collectTaskFromDom(element, jobIndex, taskIndex) {
    const task = currentDocument.jobs[jobIndex]?.tasks[taskIndex];
    if (!task) return;

    task.name = element.querySelector(".task-name").value;
    task.unit = element.querySelector(".task-unit").value;
    task.volume = parseFloat(element.querySelector(".task-volume").value) || null;

    let tStart = readDateInput(element.querySelector(".task-start"));
    let tStop = readDateInput(element.querySelector(".task-stop"));
    if (tStart && tStop && tStop < tStart) {
        tStop = tStart;
        const el = element.querySelector(".task-stop");
        if (el) el.value = formatDateRu(tStart);
    }
    task.start_datetime = tStart;
    task.stop_datetime = tStop;

    element.querySelectorAll(".allocation-row").forEach(allocEl => {
        const ai = parseInt(allocEl.dataset.allocIndex);
        const alloc = task.allocations[ai];
        if (!alloc) return;
        alloc.resource_name = allocEl.querySelector(".alloc-name").value;
        alloc.unit = allocEl.querySelector(".alloc-unit").value;
        alloc.quantity = parseFloat(allocEl.querySelector(".alloc-qty").value) || null;

        let aStart = readDateInput(allocEl.querySelector(".alloc-start"));
        let aStop = readDateInput(allocEl.querySelector(".alloc-stop"));
        if (aStart && aStop && aStop < aStart) {
            aStop = aStart;
            const el = allocEl.querySelector(".alloc-stop");
            if (el) el.value = formatDateRu(aStart);
        }
        alloc.start_datetime = aStart;
        alloc.stop_datetime = aStop;
    });
}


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


pprContent.addEventListener("input", (e) => {
    const el = e.target;
    if (!el.classList.contains("date-input") || el.disabled) return;
    let v = el.value.replace(/\D/g, "");
    if (v.length > 8) v = v.slice(0, 8);
    let out = "";
    if (v.length > 0) out += v.slice(0, 2);
    if (v.length > 2) out += "." + v.slice(2, 4);
    if (v.length > 4) out += "." + v.slice(4, 8);
    el.value = out;
});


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
        currentDocument.jobs.splice(parseInt(element.dataset.jobIndex), 1);
    } else if (kind === "task") {
        const ji = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const ti = parseInt(element.dataset.taskIndex);
        currentDocument.jobs[ji].tasks.splice(ti, 1);
    } else {
        const ji = parseInt(element.closest(".job-accordion").dataset.jobIndex);
        const ti = parseInt(element.closest(".task-accordion").dataset.taskIndex);
        const ai = parseInt(element.dataset.allocIndex);
        currentDocument.jobs[ji].tasks[ti].allocations.splice(ai, 1);
    }

    const ok = await persistPPR();
    if (ok) {
        renderPPR(currentDocument);
        renderPPRSectionMeta(currentDocument);
    }
}


function isoDay(d) {
    return d.toISOString().slice(0, 10) + "T00:00:00";
}


function attachAddHandlers() {
    const btnAddJob = document.getElementById("btn-add-job");
    if (btnAddJob) {
        btnAddJob.addEventListener("click", async () => {
            flushAllEdits();
            const today = new Date();
            const week = new Date(today.getTime() + 7 * 24 * 60 * 60 * 1000);
            currentDocument.jobs.push({
                name: "Новый вид работ",
                matched_catalog_code: null,
                start_datetime: isoDay(today),
                stop_datetime: isoDay(week),
                tasks: [],
            });
            const ok = await persistPPR();
            if (ok) {
                renderPPR(currentDocument);
                renderPPRSectionMeta(currentDocument);
            }
        });
    }

    pprContent.querySelectorAll(".btn-add-task").forEach(btn => {
        btn.addEventListener("click", async (e) => {
            e.stopPropagation();
            flushAllEdits();
            const jobIndex = parseInt(btn.closest(".job-accordion").dataset.jobIndex);
            const job = currentDocument.jobs[jobIndex];
            job.tasks.push({
                name: "Новая операция",
                unit: "м³",
                volume: null,
                start_datetime: job.start_datetime,
                stop_datetime: job.stop_datetime,
                allocations: [],
            });
            const ok = await persistPPR();
            if (ok) {
                renderPPR(currentDocument);
                renderPPRSectionMeta(currentDocument);
            }
        });
    });

    pprContent.querySelectorAll(".btn-add-alloc").forEach(btn => {
        btn.addEventListener("click", async (e) => {
            e.stopPropagation();
            flushAllEdits();
            const taskEl = btn.closest(".task-accordion");
            const ji = parseInt(taskEl.closest(".job-accordion").dataset.jobIndex);
            const ti = parseInt(taskEl.dataset.taskIndex);
            const task = currentDocument.jobs[ji].tasks[ti];
            task.allocations.push({
                resource_name: "Новый ресурс",
                resource_kind: "machinery",
                quantity: null,
                unit: "маш.-час",
                start_datetime: task.start_datetime,
                stop_datetime: task.stop_datetime,
            });
            const ok = await persistPPR();
            if (ok) {
                renderPPR(currentDocument);
                renderPPRSectionMeta(currentDocument);
            }
        });
    });
}


async function persistPPR() {
    try {
        await API.updateDocument(siteId, { jobs: currentDocument.jobs });
        return true;
    } catch (err) {
        alert(`Ошибка сохранения: ${err.message}`);
        return false;
    }
}


// ============================================================
// ППР-аккордеон
// ============================================================

if (pprSectionHeader) {
    pprSectionHeader.addEventListener("click", () => {
        pprSection.classList.toggle("open");
    });
}


// ============================================================
// Анализ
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
            const dashboard = await API.analyzeFrames(siteId, selectedAnalysisFiles);
            renderStatus(dashboard);
            renderAlerts(dashboard.project_alerts);
            renderStages(dashboard.stages);
            renderUnplanned(dashboard.unplanned_resources_log);
            analysisResult.innerHTML = "";
        } catch (err) {
            analysisResult.innerHTML = `<div class="loading">Ошибка: ${escapeHtml(err.message)}</div>`;
        } finally {
            btnAnalyze.disabled = false;
        }
    });
}


// ============================================================
// Развернуть / свернуть
// ============================================================

document.getElementById("btn-expand-all")?.addEventListener("click", () => {
    pprContent.querySelectorAll(".accordion").forEach(el => el.classList.add("open"));
});

document.getElementById("btn-collapse-all")?.addEventListener("click", () => {
    pprContent.querySelectorAll(".accordion").forEach(el => el.classList.remove("open"));
});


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

btnSettings?.addEventListener("click", openDrawer);
btnDrawerClose?.addEventListener("click", closeDrawer);
drawerOverlay?.addEventListener("click", closeDrawer);

document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !drawer.classList.contains("hidden")) closeDrawer();
});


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
    if (d.getFullYear() !== year || d.getMonth() !== month - 1 || d.getDate() !== day) return null;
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

async function bootstrap() {
    await loadSite();
    attachDrawerAccordions();

    //renderStatusEmpty();
    //loadProfile();
    //loadDocuments();
    //loadPPR();

    // === DEMO ===
    renderStatus(DEMO_DASHBOARD);
    renderAlerts(DEMO_DASHBOARD.project_alerts);
    renderStages(DEMO_DASHBOARD.stages);
    renderUnplanned(DEMO_DASHBOARD.unplanned_resources_log);
    statusCard.classList.remove("hidden");
    analysisHero.classList.remove("hidden");
    // === /DEMO ===

    try {
        await API.getDocument(siteId);
        initSection.classList.add("hidden");
        loadProfile();
        loadDocuments();
        loadPPR();
    } catch (e) {
        if (e.message.startsWith("HTTP 404")) {
            initSection.classList.remove("hidden");
            hideMainSections();
        } else {
            console.error("bootstrap error:", e);
        }
    }
}

bootstrap();