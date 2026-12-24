"""The schema as its first version created it: migration 1 (core.migrations), never edited since."""

FIRST_SCHEMA = """
    PRAGMA application_id = 1330796850;

    CREATE TABLE projects (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT    NOT NULL,
        description TEXT    NOT NULL DEFAULT '',
        color       TEXT    NOT NULL DEFAULT 'indigo',
        version     INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT    NOT NULL,
        updated_at  TEXT    NOT NULL
    );
    CREATE UNIQUE INDEX idx_projects_name ON projects (name COLLATE NOCASE);

    CREATE TABLE project_statuses (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        name       TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 30),
        color      TEXT    NOT NULL,
        category   TEXT    NOT NULL CHECK (category IN ('open', 'in_progress', 'pending', 'done')),
        position   INTEGER NOT NULL
    );
    CREATE UNIQUE INDEX idx_project_statuses_name ON project_statuses (project_id, name COLLATE NOCASE);

    CREATE TABLE baselines (
        project_id INTEGER PRIMARY KEY REFERENCES projects (id) ON DELETE CASCADE,
        saved_at   TEXT    NOT NULL,
        tasks      TEXT    NOT NULL CHECK (json_valid(tasks) AND json_type(tasks) = 'object')
    );

    CREATE TABLE contents (
        id          TEXT PRIMARY KEY,
        kind        TEXT NOT NULL CHECK (kind IN ('task', 'template')),
        title       TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        tags        TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tags)),
        created_at  TEXT NOT NULL
    ) WITHOUT ROWID;

    CREATE TABLE schedules (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id  INTEGER REFERENCES projects (id) ON DELETE SET NULL,
        content_id  TEXT    NOT NULL REFERENCES contents (id),
        priority    TEXT    NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
        rule        TEXT    NOT NULL CHECK (json_valid(rule)),
        state       TEXT    NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'paused', 'ended')),
        next_run_at TEXT,
        version     INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT    NOT NULL,
        updated_at  TEXT    NOT NULL,
        deleted_at  TEXT,
        CHECK (state = 'active' OR next_run_at IS NULL)
    );
    CREATE INDEX idx_schedules_next ON schedules (next_run_at)
        WHERE next_run_at IS NOT NULL AND deleted_at IS NULL;
    -- Releasing a content (and the foreign key check of its deletion) asks whether a schedule still uses it.
    CREATE INDEX idx_schedules_content ON schedules (content_id);

    CREATE TABLE tasks (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        type             TEXT    NOT NULL CHECK (type IN ('normal', 'schedule', 'milestone')),
        project_id       INTEGER REFERENCES projects (id) ON DELETE SET NULL,
        status_id        INTEGER REFERENCES project_statuses (id) ON DELETE SET NULL,
        content_id       TEXT    NOT NULL REFERENCES contents (id),
        priority         TEXT    NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
        status           TEXT    NOT NULL DEFAULT 'open'
                                 CHECK (status IN ('open', 'in_progress', 'pending', 'done', 'missed', 'skipped')),
        completed_at     TEXT,
        start_date       TEXT,
        start_time       TEXT    CHECK (start_time GLOB '[0-2][0-9]:[0-5][0-9]' AND start_time < '24:00'),
        due              TEXT,
        due_time         TEXT    CHECK (due_time GLOB '[0-2][0-9]:[0-5][0-9]' AND due_time < '24:00'),
        due_at           TEXT,
        schedule_id      INTEGER REFERENCES schedules (id) ON DELETE CASCADE,
        run_no           INTEGER,
        position         INTEGER NOT NULL DEFAULT 0,
        resume_on        TEXT    CHECK (resume_on GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
        resume_status    TEXT    CHECK (resume_status IN ('open', 'in_progress')),
        resume_status_id INTEGER REFERENCES project_statuses (id) ON DELETE SET NULL,
        version          INTEGER NOT NULL DEFAULT 1,
        created_at       TEXT    NOT NULL,
        updated_at       TEXT    NOT NULL,
        deleted_at       TEXT,
        CHECK ((type = 'schedule') = (schedule_id IS NOT NULL AND run_no IS NOT NULL AND due IS NOT NULL)),
        CHECK (type = 'schedule' OR due_at IS NULL),
        CHECK (type <> 'schedule' OR (start_time IS NULL AND due_time IS NULL)),
        CHECK (type <> 'milestone' OR (due IS NOT NULL AND start_date IS NULL AND status IN ('open', 'done'))),
        CHECK (type = 'schedule' OR status IN ('open', 'in_progress', 'pending', 'done')),
        CHECK (type <> 'schedule' OR status <> 'pending'),
        CHECK ((status IN ('open', 'in_progress', 'pending')) = (completed_at IS NULL)),
        CHECK (status_id IS NULL OR (project_id IS NOT NULL AND status IN ('open', 'in_progress', 'pending', 'done'))),
        CHECK (status = 'pending' OR (resume_on IS NULL AND resume_status IS NULL AND resume_status_id IS NULL)),
        CHECK (start_time IS NULL OR start_date IS NOT NULL),
        CHECK (due_time IS NULL OR due IS NOT NULL),
        CHECK (start_date IS NULL OR due IS NULL OR start_date <= due),
        CHECK (start_date IS NULL OR due IS NULL OR start_date < due
               OR start_time IS NULL OR due_time IS NULL OR start_time < due_time)
    );
    CREATE UNIQUE INDEX idx_tasks_run           ON tasks (schedule_id, run_no) WHERE schedule_id IS NOT NULL;
    CREATE INDEX        idx_tasks_open          ON tasks (due)
        WHERE status IN ('open', 'in_progress', 'pending') AND deleted_at IS NULL;
    CREATE INDEX        idx_tasks_project       ON tasks (project_id, status) WHERE deleted_at IS NULL;
    CREATE INDEX        idx_tasks_position      ON tasks (project_id, position);
    CREATE INDEX        idx_tasks_status        ON tasks (status_id) WHERE status_id IS NOT NULL;
    CREATE INDEX        idx_tasks_trash         ON tasks (deleted_at) WHERE deleted_at IS NOT NULL;
    CREATE INDEX        idx_tasks_content       ON tasks (content_id);
    CREATE INDEX        idx_tasks_resume        ON tasks (resume_on) WHERE resume_on IS NOT NULL AND deleted_at IS NULL;
    CREATE INDEX        idx_tasks_resume_status ON tasks (resume_status_id) WHERE resume_status_id IS NOT NULL;

    CREATE TABLE task_dependencies (
        task_id       INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
        blocked_by_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
        created_at    TEXT    NOT NULL,
        PRIMARY KEY (task_id, blocked_by_id),
        CHECK (task_id <> blocked_by_id)
    );
    CREATE INDEX idx_task_dependencies_blocker ON task_dependencies (blocked_by_id);

    CREATE TABLE attachments (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id      INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
        filename     TEXT    NOT NULL,
        content_type TEXT    NOT NULL,
        size         INTEGER NOT NULL CHECK (size > 0),
        sha256       TEXT    NOT NULL,
        storage_key  TEXT    NOT NULL UNIQUE,
        created_at   TEXT    NOT NULL
    );
    CREATE INDEX idx_attachments_task ON attachments (task_id, id);

    CREATE TABLE events (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id     INTEGER REFERENCES tasks (id) ON DELETE CASCADE,
        schedule_id INTEGER REFERENCES schedules (id) ON DELETE CASCADE,
        type        TEXT    NOT NULL,
        changes     TEXT    NOT NULL DEFAULT '{}',
        via         TEXT,
        created_at  TEXT    NOT NULL,
        CHECK (NOT (task_id IS NOT NULL AND schedule_id IS NOT NULL)
               AND (task_id IS NOT NULL OR schedule_id IS NOT NULL OR type = 'settings_changed'))
    );
    CREATE INDEX idx_events_task     ON events (task_id, id)     WHERE task_id IS NOT NULL;
    CREATE INDEX idx_events_schedule ON events (schedule_id, id) WHERE schedule_id IS NOT NULL;

    CREATE TABLE org_settings (
        id                   INTEGER PRIMARY KEY CHECK (id = 1),
        timezone             TEXT    NOT NULL DEFAULT 'UTC' CHECK (length(timezone) BETWEEN 1 AND 64),
        week_start           INTEGER NOT NULL DEFAULT 0 CHECK (week_start IN (0, 6)),
        working_days         INTEGER NOT NULL DEFAULT 127 CHECK (working_days BETWEEN 1 AND 127),
        trash_retention_days INTEGER NOT NULL DEFAULT 30 CHECK (trash_retention_days BETWEEN 7 AND 90),
        confirmed_at         TEXT,
        version              INTEGER NOT NULL DEFAULT 1,
        updated_at           TEXT    NOT NULL
    );
    INSERT INTO org_settings (id, updated_at) VALUES (1, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'));

    CREATE TABLE org_holidays (
        id     INTEGER PRIMARY KEY AUTOINCREMENT,
        date   TEXT    NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
        name   TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 50),
        yearly INTEGER NOT NULL DEFAULT 0 CHECK (yearly IN (0, 1))
    );

    CREATE TABLE org_default_statuses (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        name     TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 30),
        color    TEXT    NOT NULL,
        category TEXT    NOT NULL CHECK (category IN ('open', 'in_progress', 'pending', 'done')),
        position INTEGER NOT NULL DEFAULT 0
    );
    INSERT INTO org_default_statuses (name, color, category) VALUES
        ('To do', 'slate', 'open'), ('In progress', 'blue', 'in_progress'),
        ('On hold', 'amber', 'pending'), ('Done', 'green', 'done');
    """
