CREATE TABLE tasks (
    id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL,
    actor varchar NOT NULL,
    payload jsonb NOT NULL,
    delay_milliseconds bigint,
    debounce_key varchar
);

CREATE INDEX ix_outbox_tasks_eta ON tasks (
    date_add(created_at, COALESCE(delay_milliseconds, 0) * INTERVAL '1 millisecond', 'UTC')
);
CREATE INDEX ix_tasks_created_at ON tasks (created_at);
CREATE UNIQUE INDEX ix_tasks_debounce_key ON tasks (debounce_key) WHERE debounce_key IS NOT NULL;
