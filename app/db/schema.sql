-- NRW / Leak Prioritization Command Platform: SQLite schema (ARCHITECTURE.md §9).
-- Idempotent: every statement uses IF NOT EXISTS, so applying it twice is safe.
-- Timestamps are ISO-8601 UTC strings ending in "Z". JSON columns hold arrays/objects as text.
-- Extensions beyond Data_Pack/schemas/*.json are listed in docs/DATA_NOTE.md (A-25).

-- ---------------------------------------------------------------- system
CREATE TABLE IF NOT EXISTS system_state (
    key   TEXT PRIMARY KEY,          -- e.g. as_of, toggles, seed_version, schema_version
    value TEXT NOT NULL
);

-- ---------------------------------------------------------------- reference data
CREATE TABLE IF NOT EXISTS dma (
    dma_id         TEXT PRIMARY KEY CHECK (dma_id GLOB 'DMA-[A-Z][A-Z][A-Z]-[0-9][0-9][0-9]'),
    name           TEXT NOT NULL,
    zone_code      TEXT NOT NULL,
    centroid_lat   REAL NOT NULL,
    centroid_lon   REAL NOT NULL,
    population_est INTEGER CHECK (population_est IS NULL OR population_est >= 0),
    pipe_km_est    REAL    CHECK (pipe_km_est IS NULL OR pipe_km_est >= 0),
    parent_dma_id  TEXT,
    geom_json      TEXT              -- GeoJSON geometry from dma_boundaries.geojson (GUL-014, MDP-007)
);

CREATE TABLE IF NOT EXISTS critical_site (
    site_id   TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    site_type TEXT NOT NULL CHECK (site_type IN ('school', 'clinic', 'hospital', 'other')),
    dma_id    TEXT NOT NULL REFERENCES dma(dma_id),
    lat       REAL NOT NULL,
    lon       REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS crew (
    crew_id            TEXT PRIMARY KEY,
    crew_name          TEXT NOT NULL,
    crew_type          TEXT NOT NULL CHECK (crew_type IN ('acoustic_survey', 'excavation_repair', 'pressure_survey', 'meter_audit')),
    assignee_role      TEXT,
    shift              TEXT NOT NULL CHECK (shift IN ('day', 'night')),
    shift_start        TEXT NOT NULL,
    shift_end          TEXT NOT NULL,
    status             TEXT NOT NULL CHECK (status IN ('available', 'busy', 'off_shift')),
    base_zone_code     TEXT,
    max_jobs_per_shift INTEGER NOT NULL DEFAULT 1 CHECK (max_jobs_per_shift >= 1)
);

CREATE TABLE IF NOT EXISTS landmark (
    landmark_id TEXT PRIMARY KEY,
    landmark    TEXT NOT NULL,
    aliases     TEXT NOT NULL,        -- pipe-separated, as in the CSV
    dma_id      TEXT NOT NULL REFERENCES dma(dma_id),
    lat         REAL NOT NULL,
    lon         REAL NOT NULL
);

-- ---------------------------------------------------------------- ingest bookkeeping
CREATE TABLE IF NOT EXISTS ingest_run (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file        TEXT NOT NULL,
    entity      TEXT,                 -- NULL when detection failed
    source      TEXT NOT NULL,        -- sample | generated | upload | scenario_<x> | holdout
    started_at  TEXT NOT NULL,        -- wall clock
    finished_at TEXT,
    accepted    INTEGER NOT NULL DEFAULT 0,
    unchanged   INTEGER NOT NULL DEFAULT 0,
    rejected    INTEGER NOT NULL DEFAULT 0,
    warnings    TEXT NOT NULL DEFAULT '[]',   -- JSON array
    error       TEXT
);

CREATE TABLE IF NOT EXISTS ingest_reject (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ingest_id INTEGER NOT NULL REFERENCES ingest_run(id) ON DELETE CASCADE,
    row_no    INTEGER NOT NULL,       -- data row number, header excluded
    field     TEXT,
    reason    TEXT NOT NULL,          -- reason code (ARCHITECTURE.md §5.4)
    message   TEXT NOT NULL,
    raw       TEXT                    -- PII-redacted raw row
);

-- ---------------------------------------------------------------- time series + status
CREATE TABLE IF NOT EXISTS dma_metric (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id                 TEXT NOT NULL REFERENCES dma(dma_id),
    ts                     TEXT NOT NULL,
    metered_consumption_kl REAL NOT NULL CHECK (metered_consumption_kl >= 0),
    night_flow_kl_h        REAL NOT NULL CHECK (night_flow_kl_h >= 0),
    inflow_kl              REAL CHECK (inflow_kl IS NULL OR inflow_kl >= 0),
    flags                  TEXT NOT NULL DEFAULT '["ok"]',   -- JSON array
    source                 TEXT NOT NULL,
    generator_version      TEXT,     -- set on source='generated'
    ingest_id              INTEGER REFERENCES ingest_run(id),
    UNIQUE (dma_id, ts, source)
);
CREATE INDEX IF NOT EXISTS ix_dma_metric_dma_ts ON dma_metric (dma_id, ts);

CREATE TABLE IF NOT EXISTS dma_status (           -- flag-only overlays (Scenario C)
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id    TEXT NOT NULL REFERENCES dma(dma_id),
    ts        TEXT NOT NULL,                       -- when the flags apply
    flags     TEXT NOT NULL,                       -- JSON array
    source    TEXT NOT NULL,
    ingest_id INTEGER REFERENCES ingest_run(id),
    UNIQUE (dma_id, ts, source)
);

CREATE TABLE IF NOT EXISTS sensor_feed (
    sensor_id    TEXT PRIMARY KEY,
    dma_id       TEXT NOT NULL REFERENCES dma(dma_id),
    feed_status  TEXT NOT NULL CHECK (feed_status IN ('live', 'stale', 'offline')),
    last_live_at TEXT,
    source       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pressure_event (
    event_id     TEXT PRIMARY KEY,
    dma_id       TEXT NOT NULL REFERENCES dma(dma_id),
    ts_start     TEXT NOT NULL,
    ts_end       TEXT,
    severity     TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
    pressure_kpa REAL NOT NULL,
    sensor_id    TEXT,
    feed_status  TEXT CHECK (feed_status IS NULL OR feed_status IN ('live', 'stale', 'offline')),
    source       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pressure_event_dma ON pressure_event (dma_id);

CREATE TABLE IF NOT EXISTS citizen_report (
    report_id         TEXT PRIMARY KEY,
    ts                TEXT NOT NULL,
    channel           TEXT NOT NULL CHECK (channel IN ('app', 'call_center', 'social', 'ward_booth')),
    text              TEXT NOT NULL,
    language_raw      TEXT,           -- label as received
    language_detected TEXT CHECK (language_detected IS NULL OR language_detected IN ('bn', 'mixed', 'bn_latn', 'en')),
    landmark          TEXT,
    dma_id_hint       TEXT,
    dma_id            TEXT REFERENCES dma(dma_id),   -- resolved DMA (NULL = needs review)
    dma_source        TEXT CHECK (dma_source IS NULL OR dma_source IN ('hint', 'landmark', 'text', 'none')),
    lat               REAL,
    lon               REAL,
    duplicate_of      TEXT,
    cluster_id        TEXT,
    needs_review      INTEGER NOT NULL DEFAULT 0 CHECK (needs_review IN (0, 1)),
    source            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_citizen_report_ts ON citizen_report (ts);
CREATE INDEX IF NOT EXISTS ix_citizen_report_dma ON citizen_report (dma_id);

CREATE TABLE IF NOT EXISTS work_order (
    wo_id               TEXT PRIMARY KEY,
    dma_id              TEXT NOT NULL REFERENCES dma(dma_id),
    opened_at           TEXT NOT NULL,
    type                TEXT NOT NULL CHECK (type IN ('suspected_leak', 'meter_audit', 'pressure_survey', 'illegal_connection_review')),
    status              TEXT NOT NULL CHECK (status IN ('open', 'assigned', 'in_progress', 'closed', 'escalated')),
    priority_hint       TEXT CHECK (priority_hint IS NULL OR priority_hint IN ('low', 'medium', 'high')),
    sla_hours_remaining REAL,
    assignee_role       TEXT,         -- literal "null" in the CSV is stored as NULL
    closed_at           TEXT,
    resolution_code     TEXT,
    notes               TEXT,
    source              TEXT NOT NULL
);

-- Validation only (ARCHITECTURE.md §5.2): never read by roles, fusion or ranking.
CREATE TABLE IF NOT EXISTS metrics_eval (
    dma_id           TEXT NOT NULL,
    ts               TEXT NOT NULL,
    ground_truth_tag TEXT NOT NULL,
    source           TEXT NOT NULL,
    PRIMARY KEY (dma_id, ts, source)
);

-- ---------------------------------------------------------------- snapshots + fusion log
CREATE TABLE IF NOT EXISTS queue_snapshot (
    version        INTEGER PRIMARY KEY,
    as_of          TEXT NOT NULL,
    generated_at   TEXT NOT NULL,
    mode           TEXT NOT NULL CHECK (mode IN ('normal', 'fallback')),
    policy_version TEXT NOT NULL,
    payload        TEXT NOT NULL      -- QueueSnapshot JSON + per-DMA detail
);

CREATE TABLE IF NOT EXISTS fusion_event (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_version INTEGER NOT NULL,
    dma_id           TEXT NOT NULL,
    rules_fired      TEXT NOT NULL,   -- JSON array, e.g. ["F4","F5","F8"]
    inputs           TEXT NOT NULL    -- JSON object
);

-- ---------------------------------------------------------------- cases (spec: ARCHITECTURE.md §8; written by B-05)
-- Named "cases" (not "case", an SQL keyword) — see TASKS.md Contract log.
CREATE TABLE IF NOT EXISTS cases (
    case_id    TEXT PRIMARY KEY,      -- CASE-<wo_id> or CASE-<dma_id>-<n>
    dma_id     TEXT NOT NULL REFERENCES dma(dma_id),
    wo_id      TEXT REFERENCES work_order(wo_id),
    state      TEXT NOT NULL CHECK (state IN ('new', 'assigned', 'acknowledged', 'in_progress', 'resolved', 'closed', 'escalated')),
    owner      TEXT NOT NULL,         -- role that owns the case
    assignee   TEXT,                  -- crew it was sent to
    next_step  TEXT,
    opened_at  TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
-- At most one open case per DMA (ARCHITECTURE.md §8.2).
CREATE UNIQUE INDEX IF NOT EXISTS ux_cases_one_open_per_dma
    ON cases (dma_id) WHERE state NOT IN ('resolved', 'closed');

CREATE TABLE IF NOT EXISTS case_audit (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id          TEXT NOT NULL REFERENCES cases(case_id),
    ts               TEXT NOT NULL,
    actor            TEXT NOT NULL,
    actor_role       TEXT NOT NULL CHECK (actor_role IN ('coordinator', 'crew_lead', 'nrw_analyst', 'system')),
    from_state       TEXT,            -- NULL on the creation row
    to_state         TEXT NOT NULL,
    note             TEXT,
    resolution_code  TEXT CHECK (resolution_code IS NULL OR resolution_code IN
                       ('leak_repaired', 'no_leak_found', 'false_positive_reports', 'data_artifact', 'demand_surge', 'referred')),
    snapshot_version INTEGER
);
CREATE INDEX IF NOT EXISTS ix_case_audit_case ON case_audit (case_id);
