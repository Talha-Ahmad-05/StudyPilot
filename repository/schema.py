"""SQLite DDL statements and migration definitions."""

SCHEMA_VERSION=3

REQUIRED_TABLES=(
    "schema_meta",
    "users",
    "courses",
    "topics",
    "topic_prerequisites",
    "questions",
    "events",
    "mastery_state",
    "model_versions",
    "schedule_items",
)

MIGRATION_V1=(
    """CREATE TABLE IF NOT EXISTS schema_meta(
        version INTEGER PRIMARY KEY,
        applied_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL,
        salt TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_login TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS courses(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        code TEXT NOT NULL,
        name TEXT NOT NULL,
        exam_date TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS topics(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        course_id INTEGER NOT NULL,
        parent_id INTEGER,
        name TEXT NOT NULL,
        weight REAL NOT NULL DEFAULT 1.0,
        sort_order INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE,
        FOREIGN KEY(parent_id) REFERENCES topics(id) ON DELETE SET NULL
    )""",
    """CREATE TABLE IF NOT EXISTS topic_prerequisites(
        topic_id INTEGER NOT NULL,
        prereq_id INTEGER NOT NULL,
        PRIMARY KEY(topic_id,prereq_id),
        CHECK(topic_id<>prereq_id),
        FOREIGN KEY(topic_id) REFERENCES topics(id) ON DELETE CASCADE,
        FOREIGN KEY(prereq_id) REFERENCES topics(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS questions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        topic_id INTEGER,
        course_code TEXT NOT NULL,
        topic_label TEXT NOT NULL,
        stem TEXT NOT NULL,
        options_json TEXT NOT NULL,
        correct_index INTEGER NOT NULL,
        difficulty REAL NOT NULL DEFAULT 0.5,
        explanation TEXT,
        source TEXT,
        FOREIGN KEY(topic_id) REFERENCES topics(id) ON DELETE SET NULL
    )""",
    """CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        topic_id INTEGER NOT NULL,
        question_id INTEGER,
        correct INTEGER NOT NULL CHECK(correct IN (0,1)),
        confidence REAL,
        response_ms INTEGER,
        ts TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(topic_id) REFERENCES topics(id) ON DELETE CASCADE,
        FOREIGN KEY(question_id) REFERENCES questions(id) ON DELETE SET NULL
    )""",
    """CREATE TRIGGER IF NOT EXISTS trg_events_no_update
        BEFORE UPDATE ON events
        BEGIN
            SELECT RAISE(ABORT,'events table is immutable');
        END""",
    """CREATE TRIGGER IF NOT EXISTS trg_events_no_delete
        BEFORE DELETE ON events
        BEGIN
            SELECT RAISE(ABORT,'events table is immutable');
        END""",
    """CREATE TABLE IF NOT EXISTS model_versions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        p_init REAL NOT NULL,
        p_learn REAL NOT NULL,
        p_guess REAL NOT NULL,
        p_slip REAL NOT NULL,
        auc REAL,
        logloss REAL,
        ece REAL,
        is_active INTEGER NOT NULL DEFAULT 0 CHECK(is_active IN (0,1)),
        notes TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS mastery_state(
        user_id INTEGER NOT NULL,
        topic_id INTEGER NOT NULL,
        p_known REAL NOT NULL,
        half_life_days REAL NOT NULL,
        last_seen TEXT,
        attempts INTEGER NOT NULL DEFAULT 0,
        model_version_id INTEGER,
        PRIMARY KEY(user_id,topic_id),
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(topic_id) REFERENCES topics(id) ON DELETE CASCADE,
        FOREIGN KEY(model_version_id) REFERENCES model_versions(id) ON DELETE SET NULL
    )""",
    """CREATE TABLE IF NOT EXISTS schedule_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        topic_id INTEGER NOT NULL,
        plan_date TEXT NOT NULL,
        minutes INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(topic_id) REFERENCES topics(id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS idx_courses_user ON courses(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_topics_course ON topics(course_id)",
    "CREATE INDEX IF NOT EXISTS idx_topics_parent ON topics(parent_id)",
    "CREATE INDEX IF NOT EXISTS idx_questions_topic ON questions(topic_id)",
    "CREATE INDEX IF NOT EXISTS idx_questions_course_code ON questions(course_code)",
    "CREATE INDEX IF NOT EXISTS idx_events_user_ts ON events(user_id,ts)",
    "CREATE INDEX IF NOT EXISTS idx_events_topic ON events(topic_id)",
    "CREATE INDEX IF NOT EXISTS idx_events_question ON events(question_id)",
    "CREATE INDEX IF NOT EXISTS idx_mastery_topic ON mastery_state(topic_id)",
    "CREATE INDEX IF NOT EXISTS idx_model_active ON model_versions(is_active)",
    "CREATE INDEX IF NOT EXISTS idx_schedule_user_date ON schedule_items(user_id,plan_date)",
)

MIGRATION_V2=(
    "ALTER TABLE events ADD COLUMN source TEXT NOT NULL DEFAULT 'practice'",
    "DROP TRIGGER IF EXISTS trg_events_no_delete",
    """CREATE TRIGGER IF NOT EXISTS trg_events_no_delete
        BEFORE DELETE ON events
        WHEN OLD.source<>'demo'
        BEGIN
            SELECT RAISE(ABORT,'events table is immutable');
        END""",
    "CREATE INDEX IF NOT EXISTS idx_events_source ON events(user_id,source)",
)

MIGRATION_V3=(
    "ALTER TABLE users ADD COLUMN recovery_salt TEXT",
    "ALTER TABLE users ADD COLUMN recovery_hash TEXT",
)

MIGRATIONS:dict[int,tuple[str,...]]={
    1:MIGRATION_V1,
    2:MIGRATION_V2,
    3:MIGRATION_V3,
}
