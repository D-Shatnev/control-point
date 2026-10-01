CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    address TEXT NOT NULL CHECK (length(trim(address)) > 0),
    working_day_start TEXT,
    working_day_end TEXT,
    timezone TEXT NOT NULL DEFAULT 'Europe/Moscow' CHECK (length(trim(timezone)) > 0),
    context_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (json_valid(context_json)),
    CHECK (
        (working_day_start IS NULL AND working_day_end IS NULL)
        OR (working_day_start IS NOT NULL AND working_day_end IS NOT NULL)
    ),
    CHECK (working_day_start IS NULL OR working_day_start <> working_day_end)
);

CREATE TABLE IF NOT EXISTS project_documents (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL UNIQUE REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    document_type TEXT NOT NULL,
    jobs TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(jobs) AND json_type(jobs) = 'array')
);

CREATE TABLE IF NOT EXISTS source_assets (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    document_id INTEGER REFERENCES project_documents(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('ppr', 'calendar', 'context_frame')),
    filename TEXT NOT NULL CHECK (length(trim(filename)) > 0),
    media_type TEXT NOT NULL CHECK (length(trim(media_type)) > 0),
    content BLOB NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS source_assets_project_id_idx ON source_assets(project_id, id);
CREATE INDEX IF NOT EXISTS source_assets_document_id_idx ON source_assets(document_id);

CREATE TABLE IF NOT EXISTS project_operations (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    document_id INTEGER REFERENCES project_documents(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('document_initialization', 'media_analysis')),
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    started_at TEXT,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS project_operations_project_id_idx ON project_operations(project_id, id DESC);

CREATE TABLE IF NOT EXISTS project_stages (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    planned_start_date TEXT NOT NULL,
    planned_end_date TEXT NOT NULL,
    CHECK (planned_start_date <= planned_end_date)
);

CREATE INDEX IF NOT EXISTS project_stages_project_id_idx ON project_stages(project_id);

CREATE TABLE IF NOT EXISTS stage_equipment_hours (
    stage_id INTEGER NOT NULL REFERENCES project_stages(id) ON DELETE CASCADE,
    equipment_name TEXT NOT NULL CHECK (length(trim(equipment_name)) > 0),
    machine_hours REAL NOT NULL CHECK (machine_hours > 0),
    PRIMARY KEY (stage_id, equipment_name)
);

CREATE TABLE IF NOT EXISTS stage_equipment_overrides (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    stage_name TEXT NOT NULL CHECK (length(trim(stage_name)) > 0),
    planned_start_date TEXT NOT NULL,
    planned_end_date TEXT NOT NULL,
    equipment_name TEXT NOT NULL CHECK (length(trim(equipment_name)) > 0),
    machine_hours REAL NOT NULL CHECK (machine_hours > 0),
    PRIMARY KEY (project_id, stage_name, planned_start_date, planned_end_date, equipment_name)
);

CREATE TABLE IF NOT EXISTS generated_stage_structure_overrides (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_name TEXT NOT NULL CHECK (length(trim(source_name)) > 0),
    source_start_date TEXT NOT NULL,
    source_end_date TEXT NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    planned_start_date TEXT NOT NULL,
    planned_end_date TEXT NOT NULL,
    PRIMARY KEY (project_id, source_name, source_start_date, source_end_date)
);

CREATE TABLE IF NOT EXISTS manual_project_stages (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    planned_start_date TEXT NOT NULL,
    planned_end_date TEXT NOT NULL,
    PRIMARY KEY (project_id, name, planned_start_date, planned_end_date)
);

CREATE TABLE IF NOT EXISTS manual_stage_equipment (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    stage_name TEXT NOT NULL CHECK (length(trim(stage_name)) > 0),
    planned_start_date TEXT NOT NULL,
    planned_end_date TEXT NOT NULL,
    equipment_name TEXT NOT NULL CHECK (length(trim(equipment_name)) > 0),
    machine_hours REAL NOT NULL CHECK (machine_hours > 0),
    PRIMARY KEY (project_id, stage_name, planned_start_date, planned_end_date, equipment_name)
);

CREATE TABLE IF NOT EXISTS suppressed_project_stages (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    planned_start_date TEXT NOT NULL,
    planned_end_date TEXT NOT NULL,
    PRIMARY KEY (project_id, name, planned_start_date, planned_end_date)
);

CREATE TABLE IF NOT EXISTS suppressed_stage_equipment (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    stage_name TEXT NOT NULL CHECK (length(trim(stage_name)) > 0),
    planned_start_date TEXT NOT NULL,
    planned_end_date TEXT NOT NULL,
    equipment_name TEXT NOT NULL CHECK (length(trim(equipment_name)) > 0),
    PRIMARY KEY (project_id, stage_name, planned_start_date, planned_end_date, equipment_name)
);

CREATE TABLE IF NOT EXISTS context_images (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    media_type TEXT NOT NULL CHECK (length(trim(media_type)) > 0),
    content BLOB NOT NULL
);

CREATE INDEX IF NOT EXISTS context_images_project_id_idx ON context_images(project_id);

CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    captured_at TEXT NOT NULL,
    media_type TEXT NOT NULL CHECK (length(trim(media_type)) > 0),
    image BLOB NOT NULL
);

CREATE INDEX IF NOT EXISTS facts_project_captured_at_idx ON facts(project_id, captured_at);

CREATE TABLE IF NOT EXISTS fact_detections (
    id INTEGER PRIMARY KEY,
    fact_id INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
    equipment_name TEXT NOT NULL CHECK (length(trim(equipment_name)) > 0),
    x_min REAL NOT NULL,
    y_min REAL NOT NULL,
    x_max REAL NOT NULL,
    y_max REAL NOT NULL,
    CHECK (x_min < x_max),
    CHECK (y_min < y_max)
);

CREATE INDEX IF NOT EXISTS fact_detections_fact_id_idx ON fact_detections(fact_id);
