// static/js/index.js

const sitesList = document.getElementById("sites-list");
const modal = document.getElementById("modal-create");
const formCreate = document.getElementById("form-create");
const createStatus = document.getElementById("create-status");
const btnSubmit = document.getElementById("btn-submit-create");

let selectedPPR = null;
let selectedCSV = null;
let selectedFrames = [];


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
                ${site.has_ppr
                    ? `<span class="badge badge-success">ППР готов</span>`
                    : `<span class="badge">ППР не инициализирован</span>`}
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
// Модалка создания
// ============================================================

function openCreateModal() {
    formCreate.reset();
    selectedPPR = null;
    selectedCSV = null;
    selectedFrames = [];

    document.getElementById("file-ppr-name").textContent = "Файл не выбран";
    document.getElementById("file-csv-name").textContent = "Файл не выбран";
    document.getElementById("frames-hint").textContent = "Файлы не выбраны";

    createStatus.textContent = "";
    createStatus.className = "create-status";

    // радио: ppr по умолчанию
    document.querySelector('input[name="source"][value="ppr"]').checked = true;
    updateSourceUI();

    modal.classList.remove("hidden");
}


function closeCreateModal() {
    modal.classList.add("hidden");
}


// ============================================================
// Выбор источника (радио)
// ============================================================

function updateSourceUI() {
    const val = document.querySelector('input[name="source"]:checked').value;

    document.querySelectorAll(".radio-card").forEach(card => {
        const input = card.querySelector('input[type="radio"]');
        card.classList.toggle("active", input.checked);
    });

    const framesInside = document.getElementById("frames-inside");
    if (framesInside) {
        framesInside.style.display = val === "csv" ? "" : "none";
    }

    // сброс кадров при PDF
    if (val === "ppr") {
        selectedFrames = [];
        document.getElementById("frames-hint").textContent = "Файлы не выбраны";
    }
}


document.querySelectorAll('input[name="source"]').forEach(radio => {
    radio.addEventListener("change", updateSourceUI);
});


// ============================================================
// Выбор файлов
// ============================================================

document.getElementById("create-ppr").addEventListener("change", (e) => {
    selectedPPR = e.target.files[0] || null;
    document.getElementById("file-ppr-name").textContent =
        selectedPPR ? selectedPPR.name : "Файл не выбран";
});

document.getElementById("create-csv").addEventListener("change", (e) => {
    selectedCSV = e.target.files[0] || null;
    document.getElementById("file-csv-name").textContent =
        selectedCSV ? selectedCSV.name : "Файл не выбран";
});

document.getElementById("create-frames").addEventListener("change", (e) => {
    selectedFrames = Array.from(e.target.files);
    document.getElementById("frames-hint").textContent =
        selectedFrames.length
            ? `Выбрано файлов: ${selectedFrames.length}`
            : "Файлы не выбраны";
});


// Клик по file-picker → открывает скрытый input
document.querySelectorAll(".file-picker").forEach(picker => {
    picker.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const targetId = picker.dataset.target;
        document.getElementById(targetId).click();
    });
});


// ============================================================
// Сабмит
// ============================================================

formCreate.addEventListener("submit", async (e) => {
    e.preventDefault();

    const name = document.getElementById("create-name").value.trim();
    const address = document.getElementById("create-address").value.trim() || null;
    const description = document.getElementById("create-description").value.trim() || null;
    const objectType = document.getElementById("create-object-type").value || null;
    const source = document.querySelector('input[name="source"]:checked').value;

    if (!name) {
        setStatus("Введите название стройки", "error");
        return;
    }

    if (source === "ppr" && !selectedPPR) {
        setStatus("Выберите PDF-файл ППР", "error");
        return;
    }

    if (source === "csv" && !selectedCSV) {
        setStatus("Выберите CSV/XLSX-файл календарного плана", "error");
        return;
    }

    btnSubmit.disabled = true;

    try {
        // 1. Создаём стройку
        setStatus("Создание стройки...", "loading");
        const site = await API.createSite({ name, address, description });

        // 2. Загружаем кадры (только для CSV)
        if (source === "csv" && selectedFrames.length) {
            setStatus("Загрузка кадров...", "loading");
            await API.uploadFrames(site.id, selectedFrames);
        }

        // 3. Загружаем источник плана
        if (source === "ppr") {
            setStatus("Загрузка ППР...", "loading");
            await API.uploadPPR(site.id, selectedPPR);
        } else {
            setStatus("Загрузка календарного плана...", "loading");
            await API.uploadCalendar(site.id, selectedCSV);
        }

        // 4. Сохраняем тип объекта
        if (objectType) {
            await API.updatePPR(site.id, { object_type: objectType });
        }

        // 5. Инициализация
        setStatus("Инициализация ППР (может занять минуту)...", "loading");
        await API.initializePPR(site.id);

        setStatus("Готово. Переход...", "success");
        setTimeout(() => {
            window.location.href = `/site/${site.id}`;
        }, 800);

    } catch (err) {
        setStatus(`Ошибка: ${err.message}`, "error");
        btnSubmit.disabled = false;
    }
});


function setStatus(text, kind) {
    createStatus.textContent = text;
    createStatus.className = `create-status ${kind}`;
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