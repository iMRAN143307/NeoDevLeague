"""The public job board must stay in sync with the hiring workflow."""
from test_app import click, db, env, new_session, ok, text


def test_public_search_and_resume_after_signin(env):
    at = new_session()
    click(at, 'nav_explore')
    at.toggle(key='browse_paid').set_value(True).run()
    assert {b.key for b in at.button if b.key.startswith('ex_')} == {'ex_j1', 'ex_j5'}
    at.text_input(key='browse_q').input('route planning').run()
    assert 'Logistics Coordinator' in text(at)
    assert 'Customer Support Specialist' not in text(at)
    at.selectbox(key='browse_mode').select('Remote').run()
    assert not any(b.key.startswith('ex_') for b in at.button)
    at.selectbox(key='browse_mode').select('Hybrid').run()
    click(at, 'ex_j1')
    assert 'Logistics Coordinator' in text(at) and 'Driver B has called in sick' not in text(at)
    click(at, 'apply_public')
    click(at, 'si_demo_candidate')
    assert at.session_state['page'] == 'c_job' and at.session_state['job_id'] == 'j1'
    assert at.button(key='apply_sprint_j1')
    assert len(db(env)['applications']) == 1  # viewing a role does not submit an application


def test_closed_job_cannot_be_resumed(env):
    at = new_session()
    click(at, 'ex_j1')
    click(at, 'apply_public')
    other = new_session()
    click(other, 'demo_employer')
    click(other, 'nav_e_jobs')
    click(other, 'close_j1')
    click(at, 'si_demo_candidate')
    assert at.session_state['page'] == 'c_overview'
    click(at, 'nav_signout')
    assert 'Logistics Coordinator' not in text(at)


def test_employer_entry_and_dashboard_shortcut(env):
    at = new_session()
    click(at, 'hero_hire')
    assert at.selectbox(key='su_role').value == "I'm looking to hire"
    click(at, 'nav_landing')
    click(at, 'demo_candidate')
    click(at, 'browse_sprints')
    assert at.selectbox(key='f_match').value == 'Sprint Available'
    assert {b.key for b in at.button if b.key.startswith('opp_view_')} == {'opp_view_j1', 'opp_view_j5'}
    ok(at)
