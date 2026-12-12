"""Workspace tests: keep private messages separate from application alerts."""
import json

import conversations
import storage

from test_app import click, db, env, new_session, ok, text


def test_bookmarks_alerts_and_global_search(env):
    at = new_session()
    click(at, 'demo_candidate')
    click(at, 'pin_ov_j1')
    click(at, 'mysaved')
    assert 'Logistics Coordinator' in text(at)
    click(at, 'nav_c_inbox')
    m = db(env)['messages'][0]
    assert not m['read']
    click(at, 'read_' + m['id'])
    assert db(env)['messages'][0]['read_at']
    click(at, 'read_' + m['id'])
    assert not db(env)['messages'][0]['read_at']
    click(at, 'all_read')
    assert db(env)['messages'][0]['read']
    at.text_input(key='f_q').input('Waterloo').run()
    ok(at)
    assert {b.key for b in at.button if b.key.startswith('opp_view_')} == {'opp_view_j5', 'opp_view_j7', 'opp_view_j9'}
    again = new_session()
    click(again, 'demo_candidate')
    click(again, 'mysaved')
    click(again, 'pin_saved_j1')
    assert not db(env)['users']['candidate@carryover.demo']['saved_jobs']


def setup_request(env):
    cand = new_session()
    click(cand, 'demo_candidate')
    click(cand, 'ov_view_j1')
    click(cand, 'apply_sprint_j1')
    # Isolate consent tests from sprint timing; test_full_carryover_story
    # exercises review and proof reuse through actual employer controls.
    data = db(env)
    app = data['applications'][data['participants'][cand.session_state['participant_id']]['application_id']]
    app['status'] = 'SHORTLISTED'
    storage.get_store(env / 'data.json', env / 'uploads').save(json.dumps(data))
    emp = new_session()
    click(emp, 'demo_employer')
    click(emp, 'nav_e_candidates')
    click(emp, 'reveal_' + app['id'])
    click(cand, 'nav_c_inbox')
    return cand, emp, app['id']


def test_chat_consent_unread_reply_and_withdrawal(env):
    cand, emp, aid = setup_request(env)
    click(emp, 'nav_e_messages')
    assert not emp.chat_input and not any(b.key == 'thread_' + aid for b in emp.button)
    click(cand, 'reveal_accept_' + aid)
    click(cand, 'nav_c_messages')
    click(cand, 'thread_' + aid)
    compose = 'compose_' + aid
    cand.chat_input(key=compose).set_value('<b>Hello</b>, can we meet Thursday?').run()
    ok(cand)
    emp.run()
    assert '**1**' in emp.button(key='nav_e_messages').label
    click(emp, 'thread_' + aid)
    assert '**1**' not in emp.button(key='nav_e_messages').label
    emp.chat_input(key=compose).set_value('Thursday works.').run()
    ok(emp)
    emp.selectbox(key='company_pick').select('c2').run()
    ok(emp)
    assert not emp.chat_input and not any(b.key == 'thread_' + aid for b in emp.button)
    cand.run()
    assert '**1**' not in cand.button(key='nav_c_messages').label
    click(cand, 'safetymenu')
    click(cand, 'block_chat')
    assert not cand.chat_input
    click(cand, 'safetymenu')
    click(cand, 'block_chat')
    assert cand.chat_input
    click(cand, 'safetymenu')
    click(cand, 'report_chat')
    assert not cand.chat_input
    click(cand, 'nav_c_applications')
    click(cand, 'withdraw_' + aid)
    click(cand, 'nav_c_messages')
    assert not cand.chat_input and not any(b.key == 'thread_' + aid for b in cand.button)
    emp.selectbox(key='company_pick').select('c1').run()
    assert not emp.chat_input and not any(b.key == 'thread_' + aid for b in emp.button)


def test_stale_request_does_not_revive_withdrawn_application(env):
    cand, emp, aid = setup_request(env)
    other = new_session()
    click(other, 'demo_candidate')
    click(other, 'myapps')
    click(other, 'withdraw_' + aid)
    click(cand, 'reveal_accept_' + aid)
    data = db(env)
    assert data['applications'][aid]['status'] == 'WITHDRAWN'
    assert data['reveals'][aid]['status'] == 'CANCELLED'
    assert not conversations.contacts(data, data['users']['employer@carryover.demo'], 'c1')


def test_server_side_chat_permissions_and_limits(env):
    cand, emp, aid = setup_request(env)
    source = storage.get_store(env / 'data.json', env / 'uploads')
    data = db(env)
    user = data['users']['candidate@carryover.demo']
    assert conversations.send(source, data, user, None, aid, 'not yet')
    assert not (env / 'data.chat.db').exists()
    click(cand, 'reveal_accept_' + aid)
    data = db(env)
    user = data['users']['candidate@carryover.demo']
    company = data['users']['employer@carryover.demo']
    assert conversations.send(source, data, company, 'c2', aid, 'wrong company')
    assert conversations.send(source, data, user, None, aid, '  ')
    assert conversations.send(source, data, user, None, aid, 'x' * (conversations.LIMIT + 1))
    for n in range(10):
        assert conversations.send(source, data, company, 'c1', aid, f'message {n}') is None
    assert 'limit' in conversations.send(source, data, company, 'c1', aid, 'eleven')
    stranger = dict(user, email='elsewhere@example.org')
    data['users'][stranger['email']] = stranger
    assert conversations.inbox(source, data, stranger, None, aid) == ({}, [])
    assert conversations.inbox(source, data, company, 'c2', aid) == ({}, [])
    assert conversations.inbox(source, data, user, None)[0][aid]['unread'] == 10
    threads, history = conversations.inbox(source, data, user, None, aid)
    assert threads[aid]['unread'] == 0 and all(m['seen'] for m in history)
    assert conversations.safety(source, data, user, None, aid, 'block')
    assert conversations.send(source, data, company, 'c1', aid, 'blocked')
    data['companies']['c1']['members'] = []
    assert conversations.inbox(source, data, company, 'c1', aid) == ({}, [])
    data['reveals'][aid]['employer_consent_at'] = None
    assert conversations.inbox(source, data, user, None, aid) == ({}, [])
