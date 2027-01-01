CREATE TABLE tasks (
    id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL,
    actor varchar NOT NULL,
    payload jsonb NOT NULL,
    queue_name varchar NOT NULL,
    eta timestamptz NOT NULL,
    debounce_key varchar,
    debounce_deadline timestamptz
);

CREATE INDEX ix_tasks_eta ON tasks (eta);
CREATE INDEX ix_tasks_created_at ON tasks (created_at);
CREATE UNIQUE INDEX ix_tasks_debounce_key ON tasks (debounce_key) WHERE debounce_key IS NOT NULL;
