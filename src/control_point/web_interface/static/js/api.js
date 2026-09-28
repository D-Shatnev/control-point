// static/js/api.js

const API = {
    async request(method, url, body = null, isForm = false) {
        const options = { method, headers: {} };

        if (body) {
            if (isForm) {
                options.body = body;
            } else {
                options.headers["Content-Type"] = "application/json";
                options.body = JSON.stringify(body);
            }
        }

        const res = await fetch(url, options);

        if (!res.ok) {
            const text = await res.text();
            throw new Error(`HTTP ${res.status}: ${text}`);
        }

        if (res.status === 204) return null;
        return res.json();
    },

    // ============================================
    // Sites
    // ============================================
    listSites() {
        return this.request("GET", "/api/sites/");
    },
    getSite(id) {
        return this.request("GET", `/api/sites/${id}`);
    },
    createSite(data) {
        return this.request("POST", "/api/sites/", data);
    },
    updateSite(id, data) {
        return this.request("PATCH", `/api/sites/${id}`, data);
    },
    deleteSite(id) {
        return this.request("DELETE", `/api/sites/${id}`);
    },

    // ============================================
    // Профиль объекта
    // ============================================
    getProfile(siteId) {
        return this.request("GET", `/api/sites/${siteId}/profile`);
    },
    putProfile(siteId, profile) {
        return this.request("PUT", `/api/sites/${siteId}/profile`, profile);
    },
    patchProfile(siteId, patch) {
        return this.request("PATCH", `/api/sites/${siteId}/profile`, patch);
    },
    analyzeSitePhotos(siteId) {
        return this.request("POST", `/api/sites/${siteId}/analyze-photos`);
    },

    // ============================================
    // PPR
    // ============================================
    getPPR(siteId) {
        return this.request("GET", `/api/sites/${siteId}/ppr/`);
    },
    updatePPR(siteId, data) {
        return this.request("PATCH", `/api/sites/${siteId}/ppr/`, data);
    },
    uploadPPR(siteId, file) {
        const fd = new FormData();
        fd.append("file", file);
        return this.request("POST", `/api/sites/${siteId}/ppr/upload/ppr`, fd, true);
    },
    uploadCalendar(siteId, file) {
        const fd = new FormData();
        fd.append("file", file);
        return this.request("POST", `/api/sites/${siteId}/ppr/upload/calendar`, fd, true);
    },
    uploadFrames(siteId, files) {
        const fd = new FormData();
        for (const f of files) fd.append("files", f);
        return this.request("POST", `/api/sites/${siteId}/ppr/upload/frames`, fd, true);
    },
    deleteFrame(siteId, frameIndex) {
        return this.request("DELETE", `/api/sites/${siteId}/ppr/frames/${frameIndex}`);
    },
    initializePPR(siteId) {
        return this.request("POST", `/api/sites/${siteId}/ppr/initialize`);
    },

    // ============================================
    // Скачивание документов
    // ============================================
    downloadPPRUrl(siteId) {
        return `/api/sites/${siteId}/ppr/download/ppr`;
    },
    downloadCalendarUrl(siteId) {
        return `/api/sites/${siteId}/ppr/download/calendar`;
    },

    // ============================================
    // Analysis
    // ============================================
    analyzeFrames(siteId, files) {
        const fd = new FormData();
        for (const f of files) fd.append("files", f);
        return this.request("POST", `/api/sites/${siteId}/analysis/frames`, fd, true);
    },
};