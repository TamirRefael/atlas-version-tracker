-- Additive SQLite migration for Pod-aware OpenShift systems.
-- Existing process_systems rows are preserved. When an OpenShift parent has
-- no process_pod_selections rows, Atlas treats it as "all Pods".

PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS process_pod_selections (
    id INTEGER NOT NULL PRIMARY KEY,
    process_id INTEGER NOT NULL,
    system_id INTEGER NOT NULL,
    pod_name VARCHAR(255) NOT NULL,
    FOREIGN KEY(process_id) REFERENCES processes (id) ON DELETE CASCADE,
    FOREIGN KEY(system_id) REFERENCES systems (id) ON DELETE CASCADE,
    UNIQUE (process_id, system_id, pod_name)
);

CREATE INDEX IF NOT EXISTS ix_process_pod_selections_process_id
    ON process_pod_selections (process_id);
CREATE INDEX IF NOT EXISTS ix_process_pod_selections_system_id
    ON process_pod_selections (system_id);

CREATE TABLE IF NOT EXISTS pod_version_states (
    id INTEGER NOT NULL PRIMARY KEY,
    system_id INTEGER NOT NULL,
    pod_name VARCHAR(255) NOT NULL,
    version VARCHAR(255),
    status VARCHAR(20) NOT NULL DEFAULT 'not_checked',
    message TEXT NOT NULL DEFAULT '',
    is_changed BOOLEAN NOT NULL DEFAULT 0,
    last_checked_at DATETIME,
    FOREIGN KEY(system_id) REFERENCES systems (id) ON DELETE CASCADE,
    UNIQUE (system_id, pod_name)
);

CREATE INDEX IF NOT EXISTS ix_pod_version_states_system_id
    ON pod_version_states (system_id);
