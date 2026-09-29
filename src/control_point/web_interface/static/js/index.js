// static/js/index.js

const sitesList = document.getElementById("sites-list");
const modal = document.getElementById("modal-create");
const formCreate = document.getElementById("form-create");
const createStatus = document.getElementById("create-status");
const btnSubmit = document.getElementById("btn-submit-create");

const workHoursFields = document.getElementById("work-hours-fields");
const inputStart = document.getElementById("create-start");
const inputEnd = document.getElementById("create-end");

const CLIENT_TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Moscow";


// ============================================================
// Список строек
// ============================================================

async function loadSites() {
    try {
        const sites = await API.listSites();
        renderSites(sites);
    } catch (e) {
        sitesList.innerHTML = `<div class="loading">Ошибка: ${e.message}</div>`;
    }
}


function renderSites(sites) {
    if (!sites.length) {
        sitesList.innerHTML = `<div class="loading">Нет строек. Создайте первую.</div>`;
        return;
    }

    sitesList.innerHTML = sites.map(site => `
        <div class="site-card" data-id="${site.id}">
            <h3>${escapeHtml(site.name)}</h3>
            ${site.address ? `<div class="address">${escapeHtml(site.address)}</div>` : ""}
            <div class="badges">
                <span class="badge">${escapeHtml(site.timezone || "")}</span>
            </div>
            <div class="actions">
                <button class="btn btn-danger btn-delete" data-id="${site.id}">Удалить</button>
            </div>
        </div>
    `).join("");

    sitesList.querySelectorAll(".site-card").forEach(card => {
        card.addEventListener("click", (e) => {
            if (e.target.closest("button")) return;
            window.location.href = `/site/${card.dataset.id}`;
        });
    });

    sitesList.querySelectorAll(".btn-delete").forEach(btn => {
        btn.addEventListener("click", async (e) => {
            e.stopPropagation();
            if (!confirm("Удалить стройку?")) return;
            await API.deleteSite(btn.dataset.id);
            loadSites();
        });
    });
}


// ============================================================
// Модалка
// ============================================================

function openCreateModal() {
    formCreate.reset();
    workHoursFields.classList.add("hidden");
    createStatus.textContent = "";
    createStatus.className = "create-status";
    modal.classList.remove("hidden");
    updateWorkModeUI();
}

function closeCreateModal() {
    modal.classList.add("hidden");
}


document.querySelectorAll('input[name="workmode"]').forEach(radio => {
    radio.addEventListener("change", updateWorkModeUI);
});


function updateWorkModeUI() {
    const val = document.querySelector('input[name="workmode"]:checked').value;
    workHoursFields.classList.toggle("hidden", val !== "custom");

    document.querySelectorAll(".radio-card").forEach(card => {
        const input = card.querySelector('input[type="radio"]');
        card.classList.toggle("active", input.checked);
    });

    if (val === "round") {
        inputStart.value = "";
        inputEnd.value = "";
    }
}


// Маска HH:MM
function attachTimeMask(input) {
    input.addEventListener("input", () => {
        let v = input.value.replace(/\D/g, "").slice(0, 4);
        if (v.length > 2) v = v.slice(0, 2) + ":" + v.slice(2);
        input.value = v;
    });
}

attachTimeMask(inputStart);
attachTimeMask(inputEnd);


function isValidTime(str) {
    if (!/^\d{2}:\d{2}$/.test(str)) return false;
    const [h, m] = str.split(":").map(Number);
    return h >= 0 && h <= 23 && m >= 0 && m <= 59;
}


// ============================================================
// Сбор данных формы
// ============================================================

function collectProfile() {
    const profile = {};
    let hasAny = false;
    document.querySelectorAll("[data-profile-field]").forEach(input => {
        const key = input.dataset.profileField;
        const val = input.value.trim();
        if (val !== "") {
            profile[key] = parseFloat(val);
            hasAny = true;
        }
    });
    return hasAny ? profile : null;
}


function collectWorkingHours() {
    const mode = document.querySelector('input[name="workmode"]:checked').value;
    if (mode === "round") {
        return { start: null, end: null };
    }
    return { start: inputStart.value, end: inputEnd.value };
}


// ============================================================
// Сабмит
// ============================================================

formCreate.addEventListener("submit", async (e) => {
    e.preventDefault();

    const name = document.getElementById("create-name").value.trim();
    const address = document.getElementById("create-address").value.trim();

    if (!name) return setStatus("Введите название", "error");
    if (!address) return setStatus("Введите адрес", "error");

    const mode = document.querySelector('input[name="workmode"]:checked').value;
    let workingHours;

    if (mode === "round") {
        workingHours = { start: null, end: null };
    } else {
        if (!isValidTime(inputStart.value)) return setStatus("Начало смены: HH:MM", "error");
        if (!isValidTime(inputEnd.value)) return setStatus("Конец смены: HH:MM", "error");
        if (inputStart.value >= inputEnd.value) return setStatus("Начало должно быть раньше конца", "error");
        workingHours = { start: inputStart.value, end: inputEnd.value };
    }

    const profile = collectProfile();

    const payload = {
        name,
        address,
        timezone: CLIENT_TIMEZONE,
        working_hours: workingHours,
    };
    if (profile) payload.profile = profile;

    btnSubmit.disabled = true;

    try {
        setStatus("Создание...", "loading");
        const site = await API.createSite(payload);
        setStatus("Готово", "success");
        setTimeout(() => {
            window.location.href = `/site/${site.id}`;
        }, 500);
    } catch (err) {
        setStatus(`Ошибка: ${err.message}`, "error");
        btnSubmit.disabled = false;
    }
});


function setStatus(text, kind) {
    createStatus.textContent = text;
    createStatus.className = `create-status ${kind}`;
}

function updateWorkModeUI() {
    const val = document.querySelector('input[name="workmode"]:checked').value;
    const isCustom = val === "custom";

    workHoursFields.classList.toggle("hidden", !isCustom);
    inputStart.disabled = !isCustom;
    inputEnd.disabled = !isCustom;

    document.querySelectorAll(".radio-card").forEach(card => {
        const input = card.querySelector('input[type="radio"]');
        card.classList.toggle("active", input.checked);
    });

    if (!isCustom) {
        inputStart.value = "";
        inputEnd.value = "";
    }
}


// ============================================================
// Утилиты
// ============================================================

function escapeHtml(str) {
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}


// ============================================================
// Запуск
// ============================================================

document.getElementById("btn-create-site").addEventListener("click", openCreateModal);
document.getElementById("btn-cancel-create").addEventListener("click", closeCreateModal);
modal.addEventListener("click", (e) => {
    if (e.target === modal) closeCreateModal();
});

loadSites();