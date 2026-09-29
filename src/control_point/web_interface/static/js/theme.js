// static/js/theme.js

const THEME_KEY = "lct-theme";
const ICONS = {
    dark: "☾",
    light: "☀",
};

function getStoredTheme() {
    return localStorage.getItem(THEME_KEY);
}

function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_KEY, theme);

    const btn = document.getElementById("btn-theme");
    if (btn) {
        btn.textContent = ICONS[theme === "light" ? "dark" : "light"];
        btn.title = theme === "light" ? "Тёмная тема" : "Светлая тема";
    }
}

function initTheme() {
    const stored = getStoredTheme();
    const initial = stored || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    applyTheme(initial);

    const btn = document.getElementById("btn-theme");
    if (btn) {
        btn.addEventListener("click", () => {
            const current = document.documentElement.getAttribute("data-theme");
            applyTheme(current === "light" ? "dark" : "light");
        });
    }
}

initTheme();