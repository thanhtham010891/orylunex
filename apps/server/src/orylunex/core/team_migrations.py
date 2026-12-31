"""The migrations of the team that forms itself, from 29 on, in their order: the end of the list of migrations.py."""

TEAM_MIGRATIONS: list[str] = [
    # 29: the PM of a project forms its team. A membership says what a teammate is for and the model it runs on; two
    # more roles, and at most one deputy per project. The table is rebuilt, as a CHECK cannot be altered. An actor knows
    # the project whose PM made it, and a project how many teammates it may have at once, on which models, and how many
    # were ever made there.
    """
    CREATE TABLE actor_projects_new (
        actor_id   INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        role       TEXT    NOT NULL CHECK (role IN ('pm', 'deputy', 'teammate', 'developer', 'tester', 'viewer')),
        specialty  TEXT    CHECK (specialty IS NULL OR length(specialty) BETWEEN 1 AND 20),
        about      TEXT    NOT NULL DEFAULT '' CHECK (length(about) <= 500),
        model      TEXT    CHECK (model IS NULL OR length(model) BETWEEN 1 AND 20),
        PRIMARY KEY (actor_id, project_id)
    ) WITHOUT ROWID;
    INSERT INTO actor_projects_new (actor_id, project_id, role, specialty)
        SELECT actor_id, project_id, role, specialty FROM actor_projects;
    DROP TABLE actor_projects; ALTER TABLE actor_projects_new RENAME TO actor_projects;
    CREATE INDEX idx_actor_projects_project ON actor_projects (project_id);
    CREATE UNIQUE INDEX idx_actor_projects_one_pm ON actor_projects (project_id) WHERE role = 'pm';
    CREATE UNIQUE INDEX idx_actor_projects_one_deputy ON actor_projects (project_id) WHERE role = 'deputy';

    ALTER TABLE actors ADD COLUMN made_by_project INTEGER REFERENCES projects (id) ON DELETE SET NULL;

    ALTER TABLE projects ADD COLUMN max_teammates INTEGER NOT NULL DEFAULT 4 CHECK (max_teammates BETWEEN 1 AND 20);
    ALTER TABLE projects ADD COLUMN team_models TEXT NOT NULL DEFAULT '["sonnet","haiku"]'
        CHECK (json_valid(team_models));
    ALTER TABLE projects ADD COLUMN teammates_made INTEGER NOT NULL DEFAULT 0;
    """,
    # 30: the proposals: a call of a PM that waits to be agreed, with what it was going to change (`basis`), both
    # removed some time after its end. The states of a review by a second PM are allowed already. And what the server
    # knows of the work on a task: its code (a commit, none, or not reported yet) and the last text that was agreed.
    """
    CREATE TABLE proposals (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id  INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        proposer_id INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        chain_id    INTEGER REFERENCES proposals (id) ON DELETE SET NULL,
        tool        TEXT    NOT NULL CHECK (length(tool) BETWEEN 1 AND 40),
        why         TEXT    NOT NULL CHECK (length(why) BETWEEN 1 AND 2000),
        call        TEXT    CHECK (call IS NULL OR json_valid(call)),
        basis       TEXT    CHECK (basis IS NULL OR json_valid(basis)),
        commit_sha  TEXT,
        state       TEXT    NOT NULL CHECK (state IN ('waits_pm', 'waits_person', 'waits_merge', 'applied', 'objected',
                                                      'sent_back', 'void', 'replaced')),
        created_at  TEXT    NOT NULL,
        decided_by  INTEGER REFERENCES actors (id) ON DELETE SET NULL,
        decided_at  TEXT,
        reason      TEXT    NOT NULL DEFAULT '',
        CHECK ((state IN ('waits_pm', 'waits_person', 'waits_merge')) = (decided_at IS NULL))
    );
    CREATE INDEX idx_proposals_project ON proposals (project_id, id);
    CREATE INDEX idx_proposals_waiting ON proposals (project_id, id) WHERE decided_at IS NULL;
    CREATE INDEX idx_proposals_proposer ON proposals (proposer_id, decided_at);
    CREATE INDEX idx_proposals_chain ON proposals (chain_id);
    CREATE INDEX idx_proposals_decided_by ON proposals (decided_by);
    CREATE INDEX idx_proposals_kept_calls ON proposals (decided_at) WHERE call IS NOT NULL AND decided_at IS NOT NULL;

    CREATE TABLE task_work (
        task_id     INTEGER PRIMARY KEY REFERENCES tasks (id) ON DELETE CASCADE,
        code        TEXT    NOT NULL DEFAULT 'none' CHECK (code IN ('none', 'unreported', 'commit')),
        commit_sha  TEXT,
        agreed_text TEXT,
        CHECK ((code = 'commit') = (commit_sha IS NOT NULL))
    );
    """,
    # 31: the tokens of a runner's sessions, each for one agent in one project (and one task), gone with the membership
    # of the agent or of the PM that opened it. The changes of a day are counted per project, no longer per agent. A
    # proposal gets a rising number when it is decided (`turn`), and a time until which its code is being merged.
    """
    CREATE TABLE session_tokens (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        token_hash TEXT    NOT NULL UNIQUE,
        actor_id   INTEGER NOT NULL,
        project_id INTEGER NOT NULL,
        kind       TEXT    NOT NULL CHECK (kind IN ('lead', 'deputy', 'work')),
        task_id    INTEGER REFERENCES tasks (id) ON DELETE CASCADE,
        opened_by  INTEGER NOT NULL,
        created_at TEXT    NOT NULL,
        expires_at TEXT    NOT NULL,
        changes    INTEGER NOT NULL DEFAULT 0,
        CHECK ((kind = 'work') = (task_id IS NOT NULL)),
        FOREIGN KEY (actor_id, project_id) REFERENCES actor_projects (actor_id, project_id) ON DELETE CASCADE,
        FOREIGN KEY (opened_by, project_id) REFERENCES actor_projects (actor_id, project_id) ON DELETE CASCADE
    );
    CREATE INDEX idx_session_tokens_actor ON session_tokens (actor_id, project_id);
    CREATE INDEX idx_session_tokens_opened_by ON session_tokens (opened_by, project_id);
    CREATE INDEX idx_session_tokens_task ON session_tokens (task_id);
    CREATE INDEX idx_session_tokens_expires ON session_tokens (expires_at);

    DROP TABLE agent_changes;
    CREATE TABLE project_changes (
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        day        TEXT    NOT NULL,
        count      INTEGER NOT NULL,
        PRIMARY KEY (project_id, day)
    ) WITHOUT ROWID;

    ALTER TABLE proposals ADD COLUMN turn INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE proposals ADD COLUMN merging_until TEXT;
    UPDATE proposals SET turn = id WHERE decided_at IS NOT NULL;
    """,
    # 32: a session is of the PM or of a teammate on a task, no longer a step of a task (`deputy` is allowed already).
    # The table is made again, as a CHECK cannot be altered; its rows were what the runner of before said last.
    """
    DROP TABLE agent_sessions;
    CREATE TABLE agent_sessions (
        id         TEXT    NOT NULL PRIMARY KEY,
        actor_id   INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        task_id    INTEGER REFERENCES tasks (id) ON DELETE CASCADE,
        step       TEXT    NOT NULL CHECK (step IN ('lead', 'deputy', 'work')),
        state      TEXT    NOT NULL CHECK (state IN ('running', 'ended', 'failed', 'stuck')),
        started_at TEXT    NOT NULL,
        seen_at    TEXT    NOT NULL,
        steps      TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(steps)),
        CHECK ((step = 'work') = (task_id IS NOT NULL))
    );
    CREATE UNIQUE INDEX idx_agent_sessions_place ON agent_sessions (actor_id, project_id, COALESCE(task_id, 0));
    CREATE INDEX idx_agent_sessions_task ON agent_sessions (task_id) WHERE task_id IS NOT NULL;
    CREATE INDEX idx_agent_sessions_project ON agent_sessions (project_id);
    """,
    # 33: the roles an admin gave besides the PM's end. A developer or a tester is a teammate now, with its specialty; a
    # viewer is no longer a member. A project that has more of them at work than a PM may have at once keeps them: its
    # limit is raised. The table is rebuilt, as a CHECK cannot be altered. A session left open by an agent
    # that became a viewer goes with its membership: nothing cascades while the tables are being changed.
    """
    CREATE TABLE actor_projects_new (
        actor_id   INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        role       TEXT    NOT NULL CHECK (role IN ('pm', 'deputy', 'teammate')),
        specialty  TEXT    CHECK (specialty IS NULL OR length(specialty) BETWEEN 1 AND 20),
        about      TEXT    NOT NULL DEFAULT '' CHECK (length(about) <= 500),
        model      TEXT    CHECK (model IS NULL OR length(model) BETWEEN 1 AND 20),
        PRIMARY KEY (actor_id, project_id)
    ) WITHOUT ROWID;
    INSERT INTO actor_projects_new (actor_id, project_id, role, specialty, about, model)
        SELECT actor_id, project_id, CASE WHEN role IN ('developer', 'tester') THEN 'teammate' ELSE role END,
               CASE WHEN role = 'pm' THEN NULL ELSE specialty END, about,
               CASE WHEN role IN ('developer', 'tester') THEN 'sonnet' ELSE model END
        FROM actor_projects WHERE role <> 'viewer';
    DROP TABLE actor_projects; ALTER TABLE actor_projects_new RENAME TO actor_projects;
    CREATE INDEX idx_actor_projects_project ON actor_projects (project_id);
    CREATE UNIQUE INDEX idx_actor_projects_one_pm ON actor_projects (project_id) WHERE role = 'pm';
    CREATE UNIQUE INDEX idx_actor_projects_one_deputy ON actor_projects (project_id) WHERE role = 'deputy';

    UPDATE projects SET max_teammates = MIN(20, MAX(max_teammates, (
        SELECT COUNT(*) FROM actor_projects m JOIN actors a ON a.id = m.actor_id
        WHERE m.project_id = projects.id AND m.role = 'teammate' AND a.disabled_at IS NULL)));

    DELETE FROM session_tokens WHERE
        NOT EXISTS (SELECT 1 FROM actor_projects m WHERE m.actor_id = session_tokens.actor_id
                    AND m.project_id = session_tokens.project_id)
        OR NOT EXISTS (SELECT 1 FROM actor_projects m WHERE m.actor_id = session_tokens.opened_by
                       AND m.project_id = session_tokens.project_id);
    DELETE FROM agent_seen WHERE role = 'viewer';
    UPDATE agent_seen SET role = 'teammate' WHERE role IN ('developer', 'tester');
    """,
    # 34: the configuration of a project's orbit, word for word as an admin wrote it, with a version. Who changes it,
    # and who starts and stops orbit, are events of the project: `events` is rebuilt once for all of them, as in 26.
    """
    CREATE TABLE orbit_configurations (
        project_id INTEGER PRIMARY KEY REFERENCES projects (id) ON DELETE CASCADE,
        text       TEXT    NOT NULL,
        version    INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT    NOT NULL,
        updated_by INTEGER REFERENCES actors (id) ON DELETE SET NULL
    );

    CREATE TABLE events_new (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id     INTEGER REFERENCES tasks (id) ON DELETE CASCADE,
        schedule_id INTEGER REFERENCES schedules (id) ON DELETE CASCADE,
        project_id  INTEGER REFERENCES projects (id) ON DELETE CASCADE,
        type        TEXT    NOT NULL,
        changes     TEXT    NOT NULL DEFAULT '{}',
        via         TEXT,
        created_at  TEXT    NOT NULL,
        actor_id    INTEGER REFERENCES actors (id),
        CHECK ((task_id IS NOT NULL) + (schedule_id IS NOT NULL) + (project_id IS NOT NULL) <= 1
               AND (type IN ('brief_changed', 'agents_paused', 'agents_resumed', 'orbit_configured',
                             'orbit_started', 'orbit_stopped', 'orbit_force_stopped')) = (project_id IS NOT NULL)
               AND (COALESCE(task_id, schedule_id, project_id) IS NOT NULL OR type = 'settings_changed'))
    );
    INSERT INTO events_new (id, task_id, schedule_id, project_id, type, changes, via, created_at, actor_id)
        SELECT id, task_id, schedule_id, project_id, type, changes, via, created_at, actor_id FROM events;
    -- Ids are never reused: the new table goes on from the old one's last id, not from its newest row's.
    DELETE FROM sqlite_sequence WHERE name = 'events_new';
    INSERT INTO sqlite_sequence (name, seq) SELECT 'events_new', seq FROM sqlite_sequence WHERE name = 'events';
    DROP TABLE events; ALTER TABLE events_new RENAME TO events;

    CREATE INDEX idx_events_task     ON events (task_id, id)     WHERE task_id IS NOT NULL;
    CREATE INDEX idx_events_schedule ON events (schedule_id, id) WHERE schedule_id IS NOT NULL;
    CREATE INDEX idx_events_project  ON events (project_id, id)  WHERE project_id IS NOT NULL;
    CREATE INDEX idx_events_created ON events (created_at);
    CREATE INDEX idx_events_actor ON events (actor_id, id, task_id);
    CREATE INDEX idx_events_talk ON events (id) WHERE task_id IS NOT NULL AND type IN ('commented','asked','answered');
    CREATE INDEX idx_events_status ON events (id) WHERE task_id IS NOT NULL AND type = 'updated'
        AND (json_type(changes, '$.status') IS NOT NULL OR (json_type(changes, '$.status_name') IS NOT NULL
             AND json_type(changes, '$.project.from') IS NOT 'null'));
    CREATE INDEX idx_events_assigned ON events (id)
        WHERE task_id IS NOT NULL AND type = 'updated' AND json_type(changes, '$.assignee') IS NOT NULL;
    """,
    # 35: whether a project's orbit is wanted on, with what it was started, and why it stopped by itself; and the token
    # it asks with. That is no token of its PM, who may be connected elsewhere, and ends with orbit, as do the sessions
    # that were opened with it.
    """
    CREATE TABLE orbits (
        project_id INTEGER PRIMARY KEY REFERENCES projects (id) ON DELETE CASCADE,
        copy       TEXT    NOT NULL,
        wanted     INTEGER NOT NULL CHECK (wanted IN (0, 1)),
        text       TEXT    NOT NULL,
        version    INTEGER NOT NULL,
        reason     TEXT    NOT NULL DEFAULT '',
        about      TEXT    NOT NULL DEFAULT '{}',
        changed_at TEXT    NOT NULL,
        changed_by INTEGER REFERENCES actors (id) ON DELETE SET NULL
    );
    CREATE TABLE orbit_tokens (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        token_hash TEXT    NOT NULL UNIQUE,
        actor_id   INTEGER NOT NULL,
        project_id INTEGER NOT NULL UNIQUE,
        created_at TEXT    NOT NULL,
        FOREIGN KEY (actor_id, project_id) REFERENCES actor_projects (actor_id, project_id) ON DELETE CASCADE
    );
    ALTER TABLE session_tokens ADD COLUMN orbit_id INTEGER REFERENCES orbit_tokens (id) ON DELETE CASCADE;
    CREATE INDEX idx_session_tokens_orbit ON session_tokens (orbit_id) WHERE orbit_id IS NOT NULL;
    """,
    # 36: what orbit asks the admins, each content by its key, and their answers. `settled`: the team took the answer,
    # or asks no more. The same may be asked again after that.
    """
    CREATE TABLE orbit_questions (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        key        TEXT    NOT NULL,
        title      TEXT    NOT NULL,
        about      TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(about)),
        tasks      TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(tasks)),
        waits      INTEGER NOT NULL CHECK (waits IN (0, 1)),
        state      TEXT    NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'allowed', 'refused', 'withdrawn')),
        asked_at   TEXT    NOT NULL,
        closed_at  TEXT,
        closed_by  INTEGER REFERENCES actors (id) ON DELETE SET NULL,
        settled    INTEGER NOT NULL DEFAULT 0 CHECK (settled IN (0, 1))
    );
    CREATE UNIQUE INDEX idx_orbit_questions_unsettled ON orbit_questions (project_id, key) WHERE settled = 0;
    CREATE INDEX idx_orbit_questions_project ON orbit_questions (project_id);
    """,
]
