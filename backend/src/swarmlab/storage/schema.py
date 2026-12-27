"""V1 SQLite migration statements for the local repository."""

SCHEMA_VERSION = 3

SCHEMA_V1 = (
    """CREATE TABLE experiments (
        ordinal INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        config TEXT NOT NULL,
        config_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL,
        seed TEXT NOT NULL,
        policy TEXT NOT NULL,
        population INTEGER NOT NULL,
        target_ticks INTEGER NOT NULL
    )""",
    """CREATE TABLE runs (
        ordinal INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        experiment_id TEXT NOT NULL REFERENCES experiments(id),
        seed TEXT NOT NULL,
        mode TEXT NOT NULL,
        checkpoint_id TEXT REFERENCES checkpoints(id),
        epsilon REAL,
        provenance TEXT NOT NULL,
        target_ticks INTEGER NOT NULL,
        status TEXT NOT NULL
            CHECK(status IN ('queued','running','completed','failed','cancelled')),
        last_committed_tick INTEGER,
        terminal_reason TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    "CREATE INDEX runs_by_status ON runs(status, ordinal)",
    """CREATE TABLE metric_samples (
        run_id TEXT NOT NULL REFERENCES runs(id),
        tick INTEGER NOT NULL CHECK(tick >= 0),
        metrics TEXT NOT NULL,
        PRIMARY KEY (run_id, tick)
    ) WITHOUT ROWID""",
    """CREATE TABLE artifacts (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK(kind IN ('snapshot','checkpoint')),
        relative_key TEXT NOT NULL UNIQUE,
        size INTEGER NOT NULL CHECK(size >= 0),
        sha256 TEXT NOT NULL,
        version INTEGER NOT NULL,
        run_id TEXT REFERENCES runs(id),
        tick INTEGER,
        published_at TEXT NOT NULL,
        CHECK((kind = 'snapshot' AND run_id IS NOT NULL
               AND tick IS NOT NULL AND tick >= -1)
              OR (kind = 'checkpoint' AND run_id IS NULL AND tick IS NULL)),
        UNIQUE(run_id, tick)
    )""",
    """CREATE TABLE checkpoints (
        ordinal INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        artifact_id TEXT NOT NULL UNIQUE REFERENCES artifacts(id),
        population INTEGER NOT NULL,
        versions TEXT NOT NULL,
        provenance TEXT NOT NULL,
        completed_episodes INTEGER NOT NULL,
        table_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
)

SCHEMA_V2 = (
    "ALTER TABLE experiments ADD COLUMN library_id TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE experiments ADD COLUMN catalog_state TEXT NOT NULL DEFAULT 'active' "
    "CHECK(catalog_state IN ('active','archived','superseded','run_variant'))",
    "UPDATE experiments SET library_id=id",
    "CREATE INDEX experiments_library ON experiments(library_id)",
    "CREATE INDEX experiments_catalog ON experiments(catalog_state, ordinal)",
    "CREATE UNIQUE INDEX experiments_head ON experiments(library_id) "
    "WHERE catalog_state IN ('active','archived')",
    "CREATE INDEX runs_by_experiment ON runs(experiment_id, status)",
)

SCHEMA_V3 = (
    """CREATE TABLE decision_traces (
        run_id TEXT PRIMARY KEY REFERENCES runs(id),
        plan TEXT NOT NULL,
        plan_checksum TEXT NOT NULL,
        records INTEGER NOT NULL DEFAULT 0 CHECK(records BETWEEN 0 AND 10000),
        size INTEGER NOT NULL DEFAULT 0 CHECK(size BETWEEN 0 AND 16777216),
        last_tick INTEGER,
        limited INTEGER NOT NULL DEFAULT 0,
        deleted INTEGER NOT NULL DEFAULT 0
    ) WITHOUT ROWID""",
    """CREATE TABLE decision_frames (
        run_id TEXT NOT NULL REFERENCES decision_traces(run_id),
        tick INTEGER NOT NULL,
        payload BLOB NOT NULL CHECK(length(payload)<=131072),
        checksum TEXT NOT NULL,
        records INTEGER NOT NULL CHECK(records BETWEEN 0 AND 50),
        size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 131072),
        PRIMARY KEY(run_id,tick)
    ) WITHOUT ROWID""",
)
