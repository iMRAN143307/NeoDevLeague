"""Unit tests for the persistence backends (file always; Postgres when TEST_DATABASE_URL is set)."""
import os
import threading

import pytest

import storage

TEST_DB = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(params=["file"] + (["postgres"] if TEST_DB else []))
def store(request, tmp_path):
    if request.param == "file":
        return storage.FileStore(tmp_path / "data.json", tmp_path / "uploads")
    import psycopg
    with psycopg.connect(TEST_DB, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS carryover_state, carryover_files")
    return storage.PostgresStore(TEST_DB)


def test_empty_then_roundtrip(store):
    assert store.load() == (None, None)
    t1 = store.save('{"schema": 1, "n": 1}')
    assert store.load() == ('{"schema": 1, "n": 1}', t1)
    assert store.token() == t1


def test_token_changes_on_every_save(store):
    t1 = store.save('{"n": 1}')
    t2 = store.save('{"n": 2}')
    assert t1 != t2 and store.token() == t2


def test_files_roundtrip_and_reset(store):
    blob = bytes(range(256)) * 100
    ref = store.put_file("p1", "abc.pdf", blob)
    assert store.get_file(ref) == blob
    assert store.get_file("db:p1/missing.pdf") is None
    store.save("{}")
    store.reset()
    assert store.load() == (None, None)
    assert store.get_file(ref) is None


def test_concurrent_saves_from_threads(store):
    """Streamlit serves every browser session on its own thread, all sharing one store."""
    errors = []

    def worker(i):
        try:
            for j in range(20):
                store.save(f'{{"t": {i}, "j": {j}}}')
                store.token()
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert store.load()[0] is not None


def test_database_url_from_env(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("CARRYOVER_DATABASE_URL", "postgresql://x@y/z")
    assert storage.database_url() == "postgresql://x@y/z"


@pytest.mark.skipif(not TEST_DB, reason="needs TEST_DATABASE_URL")
def test_reconnects_after_connection_drop():
    s = storage.PostgresStore(TEST_DB)
    s.save('{"a": 1}')
    import psycopg
    pid = s._conn.info.backend_pid
    with psycopg.connect(TEST_DB, autocommit=True) as admin:   # server kills our idle connection
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    assert s.load()[0] == '{"a": 1}'
    assert s._conn.info.backend_pid != pid


@pytest.mark.skipif(not TEST_DB, reason="needs TEST_DATABASE_URL")
def test_app_reads_database_url_from_streamlit_secrets(tmp_path, monkeypatch):
    """The Community Cloud path: URL only in st.secrets, no env vars, no local data file written."""
    from streamlit.testing.v1 import AppTest
    import psycopg
    from test_app import APP
    for var in ("DATABASE_URL", "CARRYOVER_DATABASE_URL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("CARRYOVER_DATA", str(tmp_path / "data.json"))
    with psycopg.connect(TEST_DB, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS carryover_state, carryover_files")
    storage._pg_stores.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["database"] = {"url": TEST_DB}
    at.run()
    assert not at.exception
    at.button(key="demo_candidate").click().run()
    assert not at.exception
    assert not (tmp_path / "data.json").exists()
    with psycopg.connect(TEST_DB) as conn:
        row = conn.execute("SELECT version, data FROM carryover_state WHERE id = 1").fetchone()
    assert row and '"candidate@carryover.demo"' in row[1]


def test_bad_database_url_stops_with_error(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from test_app import APP
    monkeypatch.setenv("CARRYOVER_DATABASE_URL", "postgresql://nobody:x@127.0.0.1:1/nope?connect_timeout=2")
    monkeypatch.setenv("CARRYOVER_DATA", str(tmp_path / "data.json"))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert any("Could not connect to the database" in e.value for e in at.error)
    assert not (tmp_path / "data.json").exists()
