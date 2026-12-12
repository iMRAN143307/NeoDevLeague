"""
Persistence backends for Carryover.

The app keeps its whole state as one JSON document (see get_db/save_db in app.py).
This module decides *where* that document and uploaded files live:

* PostgresStore - used when a database URL is configured. Needed on Streamlit Community
  Cloud, whose filesystem is wiped on every restart/redeploy. Works with Supabase, Neon or
  any Postgres. Configure it in the app's Secrets:

      [database]
      url = "postgresql://user:***@host:5432/dbname"

  or with the CARRYOVER_DATABASE_URL / DATABASE_URL environment variables.

* FileStore - the original behaviour: carryover_data.json + carryover_uploads/ next to app.py.
  Used for local development when no database is configured.

Both expose the same small interface:
    load()            -> (json_text | None, token)
    token()           -> cheap change marker; differs after another session saves
    save(text)        -> new token
    put_file(pid, name, data) -> ref string stored in the db
    get_file(ref)     -> bytes | None
    reset()           -> wipe everything (Reset demo data)
"""
from __future__ import annotations

import os
from contextlib import contextmanager
import shutil
import threading
from pathlib import Path

DB_REF_PREFIX = "db:"


def database_url() -> str | None:
    """Env var first, then Streamlit secrets ([database] url, or a top-level DATABASE_URL)."""
    for var in ("CARRYOVER_DATABASE_URL", "DATABASE_URL"):
        if os.environ.get(var):
            return os.environ[var]
    try:
        import streamlit as st
        secrets = st.secrets
        if "database" in secrets and secrets["database"].get("url"):
            return str(secrets["database"]["url"])
        for key in ("CARRYOVER_DATABASE_URL", "DATABASE_URL"):
            if secrets.get(key):
                return str(secrets[key])
    except Exception:          # no secrets.toml at all -> local file mode
        pass
    return None


# ──────────────────────────────────────────────────────────── local files
class FileStore:
    kind = "file"

    def __init__(self, data_path: Path, upload_dir: Path):
        self.data_path, self.upload_dir = Path(data_path), Path(upload_dir)

    def token(self):
        try:
            # mtime alone can repeat for two quick writes; every save renames a new file into place,
            # so the inode changes too.
            st_ = self.data_path.stat()
            return (st_.st_ino, st_.st_mtime_ns, st_.st_size)
        except OSError:
            return None

    def load(self):
        tok = self.token()
        if tok is None:
            return None, None
        try:
            return self.data_path.read_text(encoding="utf-8"), tok
        except OSError:
            return None, None

    def save(self, text: str):
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        # Unique temp name per write: concurrent sessions sharing one ".tmp" used to clobber each other.
        tmp = self.data_path.with_name(f"{self.data_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.data_path)
        return self.token()

    def put_file(self, pid: str, name: str, data: bytes) -> str:
        dest = self.upload_dir / pid
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / name
        path.write_bytes(data)
        return str(path)

    def get_file(self, ref: str):
        if ref.startswith(DB_REF_PREFIX):
            return None
        try:
            return Path(ref).read_bytes()
        except OSError:
            return None

    @property
    def chat_path(self):
        return self.data_path.with_suffix('.chat.db')

    def chat_token(self):
        try:
            return self.chat_path.stat().st_mtime_ns
        except FileNotFoundError:
            return None

    def reset(self) -> None:
        self.chat_path.unlink(missing_ok=True)
        try:
            self.data_path.unlink(missing_ok=True)
        except OSError:
            pass
        shutil.rmtree(self.upload_dir, ignore_errors=True)


# ──────────────────────────────────────────────────────────── postgres
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS carryover_state (
    id         integer PRIMARY KEY,
    version    bigint  NOT NULL,
    data       text    NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS carryover_files (
    ref        text PRIMARY KEY,
    data       bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS carryover_chat (
    id bigserial PRIMARY KEY, application text NOT NULL, sender text NOT NULL,
    body text NOT NULL, sent text NOT NULL, seen integer NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS carryover_thread ON carryover_chat(application, id);
CREATE TABLE IF NOT EXISTS carryover_safety (
    application text NOT NULL, actor text NOT NULL, blocked integer DEFAULT 0,
    reported_at text, reported_message bigint, PRIMARY KEY (application, actor)
);
CREATE TABLE IF NOT EXISTS carryover_chat_version (id integer PRIMARY KEY, version bigint NOT NULL);
INSERT INTO carryover_chat_version(id, version) VALUES (1,0) ON CONFLICT DO NOTHING;
"""


class PostgresStore:
    """One shared connection per process, guarded by a lock; reconnects if it drops."""
    kind = "postgres"

    def __init__(self, url: str):
        self.url = url
        self._lock = threading.RLock()
        self._conn = None
        with self._lock:
            self._run(lambda cur: cur.execute(SCHEMA_SQL))

    def _connect(self):
        import psycopg
        # prepare_threshold=None keeps it compatible with PgBouncer / Supabase's transaction pooler.
        return psycopg.connect(self.url, autocommit=True, connect_timeout=10, prepare_threshold=None)

    def _run(self, fn):
        import psycopg
        with self._lock:
            for attempt in (1, 2):
                try:
                    if self._conn is None or self._conn.closed:
                        self._conn = self._connect()
                    with self._conn.cursor() as cur:
                        return fn(cur)
                except (psycopg.OperationalError, psycopg.InterfaceError):
                    try:
                        if self._conn is not None:
                            self._conn.close()
                    except Exception:
                        pass
                    self._conn = None
                    if attempt == 2:
                        raise

    def token(self):
        def q(cur):
            cur.execute("SELECT version FROM carryover_state WHERE id = 1")
            row = cur.fetchone()
            return row[0] if row else None
        return self._run(q)

    def load(self):
        def q(cur):
            cur.execute("SELECT data, version FROM carryover_state WHERE id = 1")
            row = cur.fetchone()
            return (row[0], row[1]) if row else (None, None)
        return self._run(q)

    def save(self, text: str):
        def q(cur):
            cur.execute(
                """INSERT INTO carryover_state (id, version, data) VALUES (1, 1, %s)
                   ON CONFLICT (id) DO UPDATE
                   SET data = EXCLUDED.data, version = carryover_state.version + 1, updated_at = now()
                   RETURNING version""", (text,))
            return cur.fetchone()[0]
        return self._run(q)

    def put_file(self, pid: str, name: str, data: bytes) -> str:
        ref = f"{DB_REF_PREFIX}{pid}/{name}"
        self._run(lambda cur: cur.execute(
            "INSERT INTO carryover_files (ref, data) VALUES (%s, %s) ON CONFLICT (ref) DO NOTHING", (ref, data)))
        return ref

    def get_file(self, ref: str):
        if not ref.startswith(DB_REF_PREFIX):
            return None          # a local path from an old file-mode upload; not available here

        def q(cur):
            cur.execute("SELECT data FROM carryover_files WHERE ref = %s", (ref,))
            row = cur.fetchone()
            return bytes(row[0]) if row else None
        return self._run(q)

    def chat_token(self):
        return self._run(lambda cur: cur.execute(
            'SELECT version FROM carryover_chat_version WHERE id=1').fetchone()[0])

    @contextmanager
    def chat_transaction(self):
        # The same connection serves all Streamlit sessions. Do not retry a
        # committed message if the connection drops while returning the result.
        from psycopg.rows import dict_row
        with self._lock:
            if self._conn is None or self._conn.closed:
                self._conn = self._connect()
            with self._conn.transaction(), self._conn.cursor(row_factory=dict_row) as cur:
                yield cur

    def reset(self) -> None:
        self._run(lambda cur: cur.execute(
            'DELETE FROM carryover_state; DELETE FROM carryover_files; DELETE FROM carryover_chat; '
            'DELETE FROM carryover_safety; UPDATE carryover_chat_version SET version=version+1 WHERE id=1;'))


_pg_stores: dict[str, PostgresStore] = {}
_pg_lock = threading.Lock()


def get_store(data_path: Path, upload_dir: Path):
    url = database_url()
    if not url:
        return FileStore(data_path, upload_dir)
    with _pg_lock:
        if url not in _pg_stores:
            _pg_stores[url] = PostgresStore(url)
        return _pg_stores[url]
