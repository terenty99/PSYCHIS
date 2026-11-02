import hashlib
import json
import re
import argparse
import os
from pathlib import Path
from datetime import datetime, timezone
from uuid import UUID

KINDS = frozenset({
    "interaction.started", "interaction.failed", "interaction.cancelled",
    "model.request", "model.response", "model.error",
    "tool.request", "tool.result", "tool.error",
    "graph.proposed", "graph.applied", "quality.reviewed",
    "research.started", "research.completed", "research.failed", "synthesis.result",
    "interaction.request",
})
SECRET_FIELDS = {"apikey", "authorization", "accesstoken", "refreshtoken", "clientsecret", "password", "cookie"}
MAX_BYTES = 2 * 1024 * 1024

def utc_now():
    return datetime.now(timezone.utc).isoformat()

def scrub(value, secrets=()):
    if isinstance(value, dict):
        return {k: "[REDACTED]" if re.sub(r"[^a-z0-9]", "", k.lower()) in SECRET_FIELDS else scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(item, secrets) for item in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[REDACTED]")
    return value

def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def validate_event(event):
    required = {"schema_version", "event_id", "interaction_id", "request_id", "kind", "occurred_at", "payload"}
    if not isinstance(event, dict) or set(event) != required:
        raise ValueError("Invalid event envelope")
    if type(event["schema_version"]) is not int or event["schema_version"] != 1:
        raise ValueError("Unsupported schema version")
    for key in ("event_id", "interaction_id", "request_id"):
        if not isinstance(event[key], str):
            raise ValueError("IDs must be UUID strings")
        if str(UUID(event[key])) != event[key]:
            raise ValueError("IDs must be canonical UUIDs")
    if not isinstance(event["kind"], str) or event["kind"] not in KINDS or not isinstance(event["payload"], dict):
        raise ValueError("Invalid event kind or payload")
    if not isinstance(event["occurred_at"], str):
        raise ValueError("Timestamp must be a string")
    moment = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError("Timestamp needs timezone")
    if len(encode(event).encode("utf-8")) > MAX_BYTES:
        raise ValueError("Event exceeds 2 MiB")

class EventConflict(ValueError):
    pass

class CaptureStore:
    def __init__(self, dsn, secrets=()):
        if not dsn:
            raise ValueError("DATABASE_URL is required for capture")
        self.dsn = dsn
        self.secrets = tuple(secret for secret in secrets if secret)

    def append(self, event, origin):
        import psycopg
        from psycopg.types.json import Jsonb

        validate_event(event)
        if origin not in {"client", "server", "reviewer"}:
            raise ValueError("Invalid origin")
        safe = scrub(event, self.secrets)
        body = encode(safe)
        digest = hashlib.sha256((origin + "\n" + body).encode("utf-8")).hexdigest()
        with psycopg.connect(self.dsn, connect_timeout=5) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            db.execute("SET LOCAL synchronous_commit = on")
            db.execute("SET LOCAL statement_timeout = '10s'")
            inserted = db.execute("INSERT INTO capture_events(event_id, interaction_id, origin, digest, body) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (event_id) DO NOTHING RETURNING event_id", (safe["event_id"], safe["interaction_id"], origin, digest, Jsonb(safe))).fetchone()
            previous = db.execute("SELECT digest FROM capture_events WHERE event_id = %s", (safe["event_id"],)).fetchone()
            if previous is None or previous[0] != digest:
                raise EventConflict("Event ID already has different content")
        return {"persisted": True, "event_id": safe["event_id"], "duplicate": inserted is None}

    def rows(self):
        import psycopg

        with psycopg.connect(self.dsn, connect_timeout=5) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            with db.cursor(name="capture_export") as cursor:
                cursor.execute("SELECT origin, body FROM capture_events ORDER BY seq")
                for origin, body in cursor:
                    yield {"origin": origin, **body}

    def migrate(self):
        import psycopg

        sql = (Path(__file__).parent / "migrations" / "001_capture.sql").read_text(encoding="utf-8")
        with psycopg.connect(self.dsn, connect_timeout=5) as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext('psychis.capture.v1'))")
            db.execute(sql, prepare=False)
            db.execute("SELECT seq, event_id, interaction_id, origin, received_at, digest, body FROM capture_events LIMIT 0")

    def stats(self):
        import psycopg

        with psycopg.connect(self.dsn, connect_timeout=5) as db:
            db.execute("SET LOCAL statement_timeout = '5s'")
            total = db.execute("SELECT count(*) FROM capture_events").fetchone()[0]
            kinds = dict(db.execute("SELECT body->>'kind', count(*) FROM capture_events GROUP BY body->>'kind'").fetchall())
        return {"total_events": total, "kinds": kinds}


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("migrate", "stats"))
    args = parser.parse_args()
    store = CaptureStore(os.environ.get("DATABASE_URL", ""))
    if args.command == "migrate":
        store.migrate()
        print("Capture schema ready")
    else:
        print(encode(store.stats()))
