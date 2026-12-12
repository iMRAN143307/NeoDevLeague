"""Application-scoped hiring chat. Never expose an open user directory."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone, timedelta
import sqlite3


LIMIT = 2000


def contacts(db, user, company_id):
    """Resolve both the people and the scope afresh, including on each send."""
    if not user or db['users'].get(user['email']) != user:
        return {}
    candidate = user['role'] == 'candidate'
    if not candidate:
        company = db['companies'].get(company_id, {})
        if (user['role'] != 'employer' or company_id not in user.get('companies', [])
                or user['email'] not in company.get('members', [])):
            return {}
    allowed = {}
    for aid, app in db['applications'].items():
        reveal = db['reveals'].get(aid, {})
        if (app['status'] not in {'REVEALED', 'INTERVIEW', 'OFFERED', 'HIRED'}
                or reveal.get('status') != 'REVEALED' or reveal.get('application_id') != aid
                or not reveal.get('candidate_consent_at') or not reveal.get('employer_consent_at')):
            continue
        job = db['jobs'][app['job_id']]
        person = db['users'].get(app['candidate'])
        if not person:  # The synthetic blind-review example has no inbox.
            continue
        if candidate and app['candidate'] == user['email']:
            name = db['companies'][job['company_id']]['name']
        elif not candidate and job['company_id'] == company_id:
            name = person['name']
        else:
            continue
        allowed[aid] = (name, job['title'])
    return allowed


class _Postgres:
    """Convert the fixed SQLite parameter markers, never the bound values."""
    def __init__(self, cursor):
        self.cursor = cursor
        self.changed = False

    def execute(self, query, params=()):
        result = self.cursor.execute(query.replace('?', '%s'), params)
        if query.startswith(('INSERT', 'UPDATE')) and result.rowcount:
            self.changed = True
        return result


@contextmanager
def _store(source, lock=None):
    if source.kind == 'postgres':
        with source.chat_transaction() as cursor:
            if lock:
                cursor.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (lock,))
            adapter = _Postgres(cursor)
            yield adapter
            if adapter.changed:
                cursor.execute('UPDATE carryover_chat_version SET version=version+1 WHERE id=1')
        return
    # Independent short transactions: simultaneous replies cannot replace each
    # other, nor cause a stale copy of the application's JSON to be saved.
    with closing(sqlite3.connect(source.chat_path, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('''CREATE TABLE IF NOT EXISTS carryover_chat (
            id INTEGER PRIMARY KEY, application TEXT NOT NULL, sender TEXT NOT NULL,
            body TEXT NOT NULL, sent TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0)''')
        db.execute('CREATE INDEX IF NOT EXISTS thread ON carryover_chat(application, id)')
        db.execute('''CREATE TABLE IF NOT EXISTS carryover_safety (
            application TEXT NOT NULL, actor TEXT NOT NULL, blocked INTEGER DEFAULT 0,
            reported_at TEXT, reported_message INTEGER, PRIMARY KEY (application, actor))''')
        if lock:
            db.execute('BEGIN IMMEDIATE')
        yield db


def safety(source, db, user, company_id, aid, action):
    if aid not in contacts(db, user, company_id) or action not in {'block', 'unblock', 'report'}:
        return False
    with _store(source, aid) as sql:
        actor = user['role']
        sql.execute('INSERT INTO carryover_safety(application, actor) VALUES (?,?) ON CONFLICT DO NOTHING', (aid, actor))
        if action == 'report':
            last = sql.execute('SELECT max(id) AS last_id FROM carryover_chat WHERE application=? AND sender!=?', (aid, actor)).fetchone()['last_id']
            if not last:
                return False
            sql.execute('UPDATE carryover_safety SET reported_at=?, reported_message=?, blocked=1 WHERE application=? AND actor=?',
                        (datetime.now(timezone.utc).isoformat(), last, aid, actor))
        else:
            sql.execute('UPDATE carryover_safety SET blocked=? WHERE application=? AND actor=?', (int(action == 'block'), aid, actor))
    return True


def _blocks(sql, aid):
    return {row['actor'] for row in sql.execute('SELECT actor FROM carryover_safety WHERE application=? AND blocked=1', (aid,))}


def send(source, db, user, company_id, aid, text):
    text = text.strip()
    if not 0 < len(text) <= LIMIT or aid not in contacts(db, user, company_id):
        return 'Message not sent. Check the text and whether the conversation is still open.'
    with _store(source, aid) as sql:
        if _blocks(sql, aid):
            return 'Messaging is paused for this application.'
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        if sql.execute('SELECT count(*) AS total FROM carryover_chat WHERE application=? AND sender=? AND sent>?',
                       (aid, user['role'], cutoff)).fetchone()['total'] >= 10:
            return 'Message limit reached. Please wait a minute.'
        sql.execute('INSERT INTO carryover_chat(application, sender, body, sent) VALUES (?,?,?,?)',
                    (aid, user['role'], text, datetime.now(timezone.utc).isoformat()))
    return None


def inbox(source, db, user, company_id, opened=None):
    """Return authorized previews and, only for the open thread, message history."""
    allowed = contacts(db, user, company_id)
    threads, history = {}, []
    if not allowed:
        return threads, history
    with _store(source) as sql:
        if opened in allowed:
            sql.execute('UPDATE carryover_chat SET seen=1 WHERE application=? AND sender!=? AND seen=0',
                        (opened, user['role']))
            history = [dict(m) for m in sql.execute(
                'SELECT * FROM carryover_chat WHERE application=? ORDER BY id', (opened,))]
        for aid, (name, job) in allowed.items():
            last = sql.execute('SELECT * FROM carryover_chat WHERE application=? ORDER BY id DESC LIMIT 1', (aid,)).fetchone()
            unread = sql.execute('SELECT count(*) AS total FROM carryover_chat WHERE application=? AND sender!=? AND seen=0',
                                 (aid, user['role'])).fetchone()['total']
            threads[aid] = dict(name=name, job=job, blocks=_blocks(sql, aid), last=dict(last) if last else {}, unread=unread)
    return dict(sorted(threads.items(), key=lambda x: -x[1]['last'].get('id', 0))), history
