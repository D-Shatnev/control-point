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
    // Projects
    // ============================================
    listSites() {
        return this.request("GET", "/api/projects/");
    },
    getSite(id) {
        return this.request("GET", `/api/projects/${id}`);
    },
    createSite(data) {
        return this.request("POST", "/api/projects/", data);
    },
    updateSite(id, data) {
        return this.request("PATCH", `/api/projects/${id}`, data);
    },
    deleteSite(id) {
        return this.request("DELETE", `/api/projects/${id}`);
    },

    // ============================================
    // Профиль объекта
    // ============================================
    getProfile(siteId) {
        return this.request("GET", `/api/projects/${siteId}/profile`);
    },
    putProfile(siteId, profile) {
        return this.request("PUT", `/api/projects/${siteId}/profile`, profile);
    },

    // ============================================
    // Документ (ППР)
    // ============================================
    getDocument(siteId) {
        return this.request("GET", `/api/projects/${siteId}/document`);
    },
    updateDocument(siteId, payload) {
        return this.request("PATCH", `/api/projects/${siteId}/document`, payload);
    },
    createDocument(siteId, formData) {
        return this.request("POST", `/api/projects/${siteId}/document`, formData, true);
    },

    // ============================================
    // Анализ
    // ============================================
    getAnalytics(siteId) {
        return this.request("GET", `/api/projects/${siteId}/analytics`);
    },
    analyzeFrames(siteId, files) {
        const fd = new FormData();
        for (const f of files) fd.append("frames", f);
        return this.request("POST", `/api/projects/${siteId}/analyze`, fd, true);
    },
};
