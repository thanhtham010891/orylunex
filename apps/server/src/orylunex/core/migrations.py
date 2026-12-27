"""Database schema, one migration per version."""

__all__ = ["APPLICATION_ID", "MIGRATIONS", "SCHEMA_VERSION"]

from orylunex.core.schema import FIRST_SCHEMA
from orylunex.core.team_migrations import TEAM_MIGRATIONS

# Marks a database file as using this schema line (PRAGMA application_id, "ORY2"; migration 1 sets it). Files from
# earlier development versions do not carry it and are refused (see core.db.Database).
APPLICATION_ID = 0x4F525932

# Each entry upgrades the schema by one version. Never edit a released migration;
# append a new one instead. The applied version is stored in PRAGMA user_version.
MIGRATIONS: list[str] = [
    FIRST_SCHEMA,  # 1: the whole schema (core.schema).
    # 2: the text keyword search reads, folded once when written (core.text.search_key), so a search runs no Python
    # per task.
    """
    ALTER TABLE contents ADD COLUMN search_text TEXT NOT NULL DEFAULT '';
    UPDATE contents SET search_text = search_key(title) || char(10) || search_key(description);
    """,
    # 3: the keys of the attachments deleted with their task (a cascade), so that their files, and only those, are
    # deleted after the transaction (AttachmentService.remove_deleted), without listing the folder.
    """
    CREATE TABLE deleted_files (storage_key TEXT PRIMARY KEY) WITHOUT ROWID;
    CREATE TRIGGER attachments_deleted AFTER DELETE ON attachments BEGIN
        INSERT OR IGNORE INTO deleted_files (storage_key) VALUES (old.storage_key);
    END;
    """,
    # 4: the tasks each text mentions as `#12` (core.text.mentioned_ids), read back from both ends: what a task
    # mentions and where it is mentioned. Written with the text (contents.repository); task_id has no foreign key, as
    # a text may name a task not made yet, and ids are never reused (AUTOINCREMENT).
    """
    CREATE TABLE content_mentions (
        content_id TEXT    NOT NULL REFERENCES contents (id) ON DELETE CASCADE,
        task_id    INTEGER NOT NULL,
        PRIMARY KEY (content_id, task_id)
    ) WITHOUT ROWID;
    CREATE INDEX idx_content_mentions_task ON content_mentions (task_id);
    INSERT INTO content_mentions (content_id, task_id)
        SELECT c.id, j.value FROM contents c, json_each(mentions_json(c.description)) j;
    """,
    # 5: who works on the tasks: the person, made here, and the AI agents, which name
    # themselves when they connect. Each event records who made it (NULL: the person, or an assistant that did not
    # name itself) and each task whom it is assigned to. Actors are never deleted: their names stay in the history.
    """
    CREATE TABLE actors (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
        kind       TEXT    NOT NULL CHECK (kind IN ('human', 'agent')),
        role       TEXT    NOT NULL DEFAULT '' CHECK (length(role) <= 40),
        created_at TEXT    NOT NULL
    );
    CREATE UNIQUE INDEX idx_actors_name ON actors (name COLLATE NOCASE);
    INSERT INTO actors (name, kind, created_at) VALUES ('Me', 'human', strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'));

    ALTER TABLE events ADD COLUMN actor_id INTEGER REFERENCES actors (id);
    ALTER TABLE tasks ADD COLUMN assignee_id INTEGER REFERENCES actors (id);
    CREATE INDEX idx_tasks_assignee ON tasks (assignee_id) WHERE assignee_id IS NOT NULL AND deleted_at IS NULL;
    """,
    # 6: questions an agent asks the person about a task, and their answers. The
    # open ones are the person's "Waiting for you" list; an agent reads the answers to its own.
    """
    CREATE TABLE questions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id     INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
        asked_by    INTEGER REFERENCES actors (id),
        question    TEXT    NOT NULL CHECK (length(question) BETWEEN 1 AND 2000),
        answer      TEXT    CHECK (answer IS NULL OR length(answer) BETWEEN 1 AND 10000),
        asked_at    TEXT    NOT NULL,
        answered_at TEXT,
        CHECK ((answer IS NULL) = (answered_at IS NULL))
    );
    CREATE INDEX idx_questions_open  ON questions (id) WHERE answer IS NULL;
    CREATE INDEX idx_questions_task  ON questions (task_id, id);
    CREATE INDEX idx_questions_asker ON questions (asked_by, answered_at) WHERE asked_by IS NOT NULL;
    """,
    # 7: the events of the last hours (an agent's `recent_activity`) are found by their time, not by walking the whole
    # history back from the newest.
    """
    CREATE INDEX idx_events_created ON events (created_at);
    """,
    # 8: what each actor did, newest first (the Activity page and the activity feed filtered by who): the events of one
    # agent, and those of the person (no actor), without walking the whole history.
    """
    CREATE INDEX idx_events_actor ON events (actor_id, id);
    """,
    # 9: the activity feed of one kind of event (the Activity page's quick filters), newest first, without walking every
    # other event: each index holds only its kind. The conditions are those of history.repository.FEED_KINDS.
    """
    CREATE INDEX idx_events_talk ON events (id)
        WHERE task_id IS NOT NULL AND type IN ('commented', 'asked', 'answered');
    CREATE INDEX idx_events_status ON events (id)
        WHERE task_id IS NOT NULL AND type = 'updated'
        AND (json_type(changes, '$.status') IS NOT NULL
             OR (json_type(changes, '$.status_name') IS NOT NULL
                 AND json_type(changes, '$.project.from') IS NOT 'null'));
    CREATE INDEX idx_events_assigned ON events (id)
        WHERE task_id IS NOT NULL AND type = 'updated' AND json_type(changes, '$.assignee') IS NOT NULL;
    """,
    # 10: an agent is made by the person (`orylunex actor add`), not by connecting: it connects with its id and its
    # token (`orylunex mcp --as ID`, ORYLUNEX_TOKEN). Only the token's SHA-256 is kept. Its role, one of a fixed list,
    # and the one project it may work on (none: every project) are the person's to set. The agents made before get an
    # id but no token: each needs one (`orylunex actor token`) before it connects again; their free roles become the
    # one that gives them the same tools, but "viewer" stays one. `project_id` is no foreign key: deleting the project
    # must not widen what the agent may reach; a connection to a project that is gone is refused.
    """
    ALTER TABLE actors ADD COLUMN public_id   TEXT;
    ALTER TABLE actors ADD COLUMN token_hash  TEXT;
    ALTER TABLE actors ADD COLUMN project_id  INTEGER;
    ALTER TABLE actors ADD COLUMN disabled_at TEXT;
    UPDATE actors SET public_id = 'act_' || lower(hex(randomblob(4))) WHERE kind = 'agent';
    UPDATE actors
        SET role = CASE WHEN lower(role) IN ('developer', 'tester', 'viewer') THEN lower(role) ELSE 'pm' END
        WHERE kind = 'agent';
    CREATE UNIQUE INDEX idx_actors_public_id ON actors (public_id) WHERE public_id IS NOT NULL;
    """,
    # 11: an agent has a role in each project the person gives it, which wins there over its role in the organization;
    # an agent without that one ('') reaches only these projects. An agent kept to one project keeps its role there
    # only (one kept to a project that is gone reaches nothing). Deleting a project takes its roles with it: an agent
    # loses nothing it could still reach.
    """
    CREATE TABLE actor_projects (
        actor_id   INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        role       TEXT    NOT NULL CHECK (role IN ('pm', 'developer', 'tester', 'viewer')),
        PRIMARY KEY (actor_id, project_id)
    ) WITHOUT ROWID;
    CREATE INDEX idx_actor_projects_project ON actor_projects (project_id);
    INSERT INTO actor_projects (actor_id, project_id, role)
        SELECT id, project_id, role FROM actors
        WHERE kind = 'agent' AND project_id IN (SELECT id FROM projects);
    UPDATE actors SET role = '' WHERE kind = 'agent' AND project_id IS NOT NULL;
    ALTER TABLE actors DROP COLUMN project_id;
    """,
    # 12: an agent has a version, which each change of it (roles, token, disabled) moves on, so that an edit made on
    # what someone else changed meanwhile is refused. Whether an actor is named on any task, in the trash too (before
    # removing an agent), is found by an index, as are the schedules of a project being deleted (its foreign key
    # action): neither reads every row.
    """
    ALTER TABLE actors ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
    DROP INDEX idx_tasks_assignee;
    CREATE INDEX idx_tasks_assignee ON tasks (assignee_id, deleted_at) WHERE assignee_id IS NOT NULL;
    CREATE INDEX idx_schedules_project ON schedules (project_id) WHERE project_id IS NOT NULL;
    """,
    # 13: an agent reaches only the projects it is a member of: its role in the
    # organization goes, the person's had none. Every project has a code, unique in any case, by which agents name it:
    # the projects made before get P<id>, which the person may change. SQLite cannot add NOT NULL to a column without
    # rebuilding the table: the projects service gives every new project a code.
    """
    ALTER TABLE actors DROP COLUMN role;
    ALTER TABLE projects ADD COLUMN code TEXT;
    UPDATE projects SET code = 'P' || id;
    CREATE UNIQUE INDEX idx_projects_code ON projects (code COLLATE NOCASE);
    """,
    # 14: an agent team runs a project. A question waits for its
    # recipient (NULL: the person) and records who answered it (NULL: the person); `escalated_at` is set when the PM
    # passes it on, or its tenure ends. A project has at most one PM: the extras become developers, keeping an enabled
    # one before a disabled one, then the lowest id. A project knows when its Brief (its description) last changed and
    # whether its agents are paused. Each agent's changes of an org day are counted per token, whose generation a new
    # token moves on.
    """
    ALTER TABLE questions ADD COLUMN recipient_id INTEGER REFERENCES actors (id);
    ALTER TABLE questions ADD COLUMN answered_by  INTEGER REFERENCES actors (id);
    ALTER TABLE questions ADD COLUMN escalated_at TEXT;
    CREATE INDEX idx_questions_waiting ON questions (recipient_id, asked_at) WHERE answer IS NULL;

    UPDATE actor_projects SET role = 'developer'
        WHERE role = 'pm' AND actor_id <> (SELECT x.actor_id FROM actor_projects x JOIN actors a ON a.id = x.actor_id
                                           WHERE x.project_id = actor_projects.project_id AND x.role = 'pm'
                                           ORDER BY a.disabled_at IS NOT NULL, x.actor_id LIMIT 1);
    CREATE UNIQUE INDEX idx_actor_projects_one_pm ON actor_projects (project_id) WHERE role = 'pm';

    ALTER TABLE projects ADD COLUMN description_updated_at TEXT;
    ALTER TABLE projects ADD COLUMN agents_paused_at TEXT;
    UPDATE projects SET description_updated_at = updated_at;

    ALTER TABLE actors ADD COLUMN token_generation INTEGER NOT NULL DEFAULT 1;
    CREATE TABLE agent_changes (
        actor_id         INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        token_generation INTEGER NOT NULL,
        day              TEXT    NOT NULL,
        count            INTEGER NOT NULL,
        PRIMARY KEY (actor_id, token_generation, day)
    ) WITHOUT ROWID;
    """,
    # 15: what an agent team shows. The PM of a project posts reports to
    # the person, kept with the project. A membership may name the agent's specialty there. An agent mentioned in a
    # comment (`@7`) finds it in its work: one row per comment and agent mentioned.
    """
    CREATE TABLE project_reports (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        author_id  INTEGER REFERENCES actors (id),
        title      TEXT    NOT NULL CHECK (length(title) BETWEEN 1 AND 100),
        body       TEXT    NOT NULL CHECK (length(body) BETWEEN 1 AND 20000),
        created_at TEXT    NOT NULL
    );
    CREATE INDEX idx_project_reports_project ON project_reports (project_id, id);

    ALTER TABLE actor_projects ADD COLUMN specialty TEXT
        CHECK (specialty IS NULL OR length(specialty) BETWEEN 1 AND 20);

    CREATE TABLE actor_mentions (
        event_id INTEGER NOT NULL REFERENCES events (id) ON DELETE CASCADE,
        actor_id INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        PRIMARY KEY (event_id, actor_id)
    ) WITHOUT ROWID;
    CREATE INDEX idx_actor_mentions_actor ON actor_mentions (actor_id, event_id);
    """,
    # 16: what an agent's loop asks. A seen mark per agent and member project: the newest history
    # event, the Brief's hash and the role its last `my_work` covered there. Presence per agent: when it last called,
    # asked whether it has work (and how often it says it asks), began a cycle and called a tool. Neither moves
    # `actors.version`; `event_id` has no foreign key, as a mark outlives the events of a purged task.
    """
    CREATE TABLE agent_seen (
        actor_id   INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        event_id   INTEGER NOT NULL,
        brief_hash TEXT    NOT NULL,
        role       TEXT    NOT NULL,
        seen_at    TEXT    NOT NULL,
        PRIMARY KEY (actor_id, project_id)
    ) WITHOUT ROWID;

    CREATE TABLE agent_presence (
        actor_id    INTEGER PRIMARY KEY REFERENCES actors (id) ON DELETE CASCADE,
        called_at   TEXT NOT NULL,
        has_work_at TEXT,
        every_s     INTEGER CHECK (every_s IS NULL OR every_s BETWEEN 60 AND 86400),
        cycle_at    TEXT,
        tool_at     TEXT
    );
    """,
    # 17: people sign in. A person has an access (admin or member; agents none) and, once set, a
    # password. A session is a cookie and a sign-in key, both stored as SHA-256; so are the secrets of invite and reset
    # links. `org.cookie` names this database's cookie, so that two orgs on one machine keep their sessions apart. The
    # person made by migration 5 becomes the admin; no other data changes.
    """
    ALTER TABLE actors ADD COLUMN access TEXT CHECK (access IN ('admin', 'member'));
    UPDATE actors SET access = 'admin' WHERE kind = 'human';

    CREATE TABLE org (
        id     INTEGER PRIMARY KEY CHECK (id = 1),
        cookie TEXT    NOT NULL                -- 'orylunex_' || 12 hex characters
    );
    INSERT INTO org (id, cookie) VALUES (1, 'orylunex_' || lower(hex(randomblob(6))));

    CREATE TABLE credentials (
        actor_id      INTEGER PRIMARY KEY REFERENCES actors (id) ON DELETE CASCADE,
        password_hash TEXT NOT NULL,          -- "scrypt$<log2 n>$<r>$<p>$<salt b64>$<hash b64>"
        changed_at    TEXT NOT NULL
    );

    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,          -- SHA-256 hex of the cookie's value
        key_hash   TEXT NOT NULL,             -- SHA-256 hex of the sign-in key
        actor_id   INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    ) WITHOUT ROWID;
    CREATE INDEX idx_sessions_actor ON sessions (actor_id);
    CREATE INDEX idx_sessions_expiry ON sessions (expires_at);

    CREATE TABLE links (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        secret_hash  TEXT    NOT NULL UNIQUE, -- SHA-256 hex of the secret after '#'
        kind         TEXT    NOT NULL CHECK (kind IN ('invite', 'reset')),
        actor_id     INTEGER REFERENCES actors (id) ON DELETE CASCADE,  -- reset: whose password; invite: NULL
        made_by      INTEGER NOT NULL REFERENCES actors (id),
        created_at   TEXT    NOT NULL,
        expires_at   TEXT    NOT NULL,
        used_at      TEXT,
        withdrawn_at TEXT,
        CHECK ((kind = 'reset') = (actor_id IS NOT NULL))
    );
    """,
    # 18: who changed a project's description, and when: a `brief_changed` event of the project. The table is rebuilt,
    # as a CHECK cannot be altered; its rows, ids and indexes stay as they were.
    """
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
               AND (type = 'brief_changed') = (project_id IS NOT NULL)
               AND (COALESCE(task_id, schedule_id, project_id) IS NOT NULL OR type = 'settings_changed'))
    );
    INSERT INTO events_new (id, task_id, schedule_id, type, changes, via, created_at, actor_id)
        SELECT id, task_id, schedule_id, type, changes, via, created_at, actor_id FROM events;
    -- Ids are never reused: the new table goes on from the old one's last id, not from its newest row's.
    DELETE FROM sqlite_sequence WHERE name = 'events_new';
    INSERT INTO sqlite_sequence (name, seq) SELECT 'events_new', seq FROM sqlite_sequence WHERE name = 'events';
    DROP TABLE events; ALTER TABLE events_new RENAME TO events;

    CREATE INDEX idx_events_task     ON events (task_id, id)     WHERE task_id IS NOT NULL;
    CREATE INDEX idx_events_schedule ON events (schedule_id, id) WHERE schedule_id IS NOT NULL;
    CREATE INDEX idx_events_project  ON events (project_id, id)  WHERE project_id IS NOT NULL;
    CREATE INDEX idx_events_created ON events (created_at); CREATE INDEX idx_events_actor ON events (actor_id, id);
    CREATE INDEX idx_events_talk ON events (id) WHERE task_id IS NOT NULL AND type IN ('commented','asked','answered');
    CREATE INDEX idx_events_status ON events (id) WHERE task_id IS NOT NULL AND type = 'updated'
        AND (json_type(changes, '$.status') IS NOT NULL OR (json_type(changes, '$.status_name') IS NOT NULL
             AND json_type(changes, '$.project.from') IS NOT 'null'));
    CREATE INDEX idx_events_assigned ON events (id)
        WHERE task_id IS NOT NULL AND type = 'updated' AND json_type(changes, '$.assignee') IS NOT NULL;
    """,
    # 19: sorting by title and filtering by tag read keys stored with the text (contents.repository), so they run no
    # Python per task: `title_key` is the title casefolded, `content_tags` the tags folded as search_key folds them.
    """
    ALTER TABLE contents ADD COLUMN title_key TEXT NOT NULL DEFAULT '';
    UPDATE contents SET title_key = casefold(title);
    CREATE TABLE content_tags (
        tag_key    TEXT NOT NULL,
        content_id TEXT NOT NULL REFERENCES contents (id) ON DELETE CASCADE,
        PRIMARY KEY (tag_key, content_id)
    ) WITHOUT ROWID;
    CREATE INDEX idx_content_tags_content ON content_tags (content_id);
    INSERT OR IGNORE INTO content_tags (tag_key, content_id)
        SELECT search_key(j.value), c.id FROM contents c, json_each(c.tags) j;
    """,
    # 20: `contents` becomes a rowid table with its long texts last, so that a list or a sort by title reads short rows
    # and no page of a description. Without a rowid, the texts sat in the tree of the key and every lookup went by
    # them. The table is rebuilt; its rows and what refers to them stay as they were.
    """
    CREATE TABLE contents_new (
        id          TEXT NOT NULL PRIMARY KEY,
        kind        TEXT NOT NULL CHECK (kind IN ('task', 'template')),
        title       TEXT NOT NULL,
        title_key   TEXT NOT NULL DEFAULT '',
        tags        TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tags)),
        created_at  TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        search_text TEXT NOT NULL DEFAULT ''
    );
    INSERT INTO contents_new (id, kind, title, title_key, tags, created_at, description, search_text)
        SELECT id, kind, title, title_key, tags, created_at, description, search_text FROM contents ORDER BY created_at;
    DROP TABLE contents; ALTER TABLE contents_new RENAME TO contents;
    """,
    # 21: the last event of each actor in one project walks the events of that actor until one of a task of the project:
    # with the task in the index, the walk reads no row of the table.
    """
    DROP INDEX idx_events_actor; CREATE INDEX idx_events_actor ON events (actor_id, id, task_id);
    """,
    # 22: the open runs of a schedule, read inside the write that creates each run: without its closed ones, maybe
    # thousands.
    """
    CREATE INDEX idx_tasks_open_runs ON tasks (schedule_id, run_no)
        WHERE schedule_id IS NOT NULL AND status IN ('open', 'in_progress', 'pending');
    """,
    # 23: what the sessions of a runner are doing, as it says it: the newest per agent and task, and per agent and
    # project for its PM (no task).
    """
    CREATE TABLE agent_sessions (
        id         TEXT    NOT NULL PRIMARY KEY,
        actor_id   INTEGER NOT NULL REFERENCES actors (id) ON DELETE CASCADE,
        project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
        task_id    INTEGER REFERENCES tasks (id) ON DELETE CASCADE,
        step       TEXT    NOT NULL CHECK (step IN ('develop', 'review', 'test', 'merge', 'plan')),
        state      TEXT    NOT NULL CHECK (state IN ('running', 'ended', 'failed', 'stuck')),
        started_at TEXT    NOT NULL,
        seen_at    TEXT    NOT NULL
    );
    CREATE UNIQUE INDEX idx_agent_sessions_place ON agent_sessions (actor_id, project_id, COALESCE(task_id, 0));
    CREATE INDEX idx_agent_sessions_task ON agent_sessions (task_id) WHERE task_id IS NOT NULL;
    CREATE INDEX idx_agent_sessions_project ON agent_sessions (project_id);
    """,
    # 24: no agent runs in a loop any more. Of its presence, the start of its cycle and how often it says it asks go,
    # and `asked_at` is when its runner last asked what it may start.
    """
    ALTER TABLE agent_presence DROP COLUMN every_s;
    ALTER TABLE agent_presence DROP COLUMN cycle_at;
    ALTER TABLE agent_presence RENAME COLUMN has_work_at TO asked_at;
    """,
    # 25: the last steps of a session at work, [[seconds since 1970, state, text], ...], as its runner says them.
    """
    ALTER TABLE agent_sessions ADD COLUMN steps TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(steps));
    """,
    # 26: who paused a project's agents and who let them work again: two more events of a project. The table is rebuilt,
    # as a CHECK cannot be altered; its rows, ids and indexes stay as they were.
    """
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
               AND (type IN ('brief_changed', 'agents_paused', 'agents_resumed')) = (project_id IS NOT NULL)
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
    # 27: the counts of each schedule's runs, for the list of schedules, from the index alone: closed runs pile up.
    """
    CREATE INDEX idx_tasks_runs ON tasks (schedule_id, status, run_no, due) WHERE schedule_id IS NOT NULL;
    """,
    # 28: the zone the time of a run was set in, once its schedule moved to another (empty: the schedule's).
    """
    ALTER TABLE tasks ADD COLUMN due_zone TEXT;
    """,
    *TEAM_MIGRATIONS,
]

SCHEMA_VERSION = len(MIGRATIONS)
