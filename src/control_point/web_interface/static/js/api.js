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
            let detail = "";
            try {
                const payload = await res.json();
                detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload);
            } catch (_) {
                detail = await res.text();
            }
            throw new Error(`HTTP ${res.status}: ${detail || "Request failed"}`);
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
    listSourceAssets(siteId) {
        return this.request("GET", `/api/projects/${siteId}/source-assets`);
    },
    deleteSourceAsset(siteId, assetId) {
        return this.request("DELETE", `/api/projects/${siteId}/source-assets/${assetId}`);
    },
    listOperations(siteId) {
        return this.request("GET", `/api/projects/${siteId}/operations`);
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
