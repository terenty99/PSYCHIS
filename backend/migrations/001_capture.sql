CREATE TABLE IF NOT EXISTS capture_events (
    seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    event_id uuid PRIMARY KEY,
    interaction_id uuid NOT NULL,
    origin text NOT NULL CHECK (origin IN ('client', 'server', 'reviewer')),
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    digest text NOT NULL CHECK (length(digest) = 64),
    body jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object')
);
CREATE INDEX IF NOT EXISTS capture_events_interaction ON capture_events(interaction_id, seq);
