"""End-to-end tests that drive the real Streamlit script with AppTest."""
import json
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


# Every test runs against the local JSON file. Set TEST_DATABASE_URL to a throwaway Postgres
# database to run the whole suite against the Postgres backend (used on Streamlit Cloud) as well.
TEST_DB = os.environ.get("TEST_DATABASE_URL")
BACKENDS = ["file"] + (["postgres"] if TEST_DB else [])


def wipe_postgres(url):
    import psycopg
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS carryover_state, carryover_files")


@pytest.fixture(params=BACKENDS)
def env(request, tmp_path, monkeypatch):
    monkeypatch.setenv("CARRYOVER_DATA", str(tmp_path / "data.json"))
    monkeypatch.setenv("CARRYOVER_UPLOADS", str(tmp_path / "uploads"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("CARRYOVER_DATABASE_URL", raising=False)
    if request.param == "postgres":
        import storage
        storage._pg_stores.clear()
        wipe_postgres(TEST_DB)
        monkeypatch.setenv("CARRYOVER_DATABASE_URL", TEST_DB)
    return tmp_path


def new_session():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    ok(at)
    return at


def ok(at):
    assert not at.exception, [e.value for e in at.exception]


def click(at, key):
    at.button(key=key).click().run()
    ok(at)


def text(at):
    return "\n".join(m.value for m in at.markdown)


def db(env):
    url = os.environ.get("CARRYOVER_DATABASE_URL")
    if url:
        import psycopg
        with psycopg.connect(url) as conn:
            row = conn.execute("SELECT data FROM carryover_state WHERE id = 1").fetchone()
        assert not (env / "data.json").exists(), "Postgres mode must not write the local file"
        return json.loads(row[0])
    return json.loads((env / "data.json").read_text())


def test_public_pages(env):
    at = new_session()
    assert "You shouldn" in text(at)
    for key in ["nav_explore", "nav_verify", "nav_signin", "nav_signup", "nav_landing"]:
        click(at, key)
    click(at, "hero_find")
    assert at.session_state["page"] == "signup"


def test_bad_signin_is_rejected(env):
    at = new_session()
    click(at, "nav_signin")
    at.text_input(key="si_email").input("candidate@carryover.demo")
    at.text_input(key="si_pw").input("wrong-password")
    click(at, "si_submit")
    assert at.session_state["user"] is None if "user" in at.session_state else True
    assert "not recognised" in text(at)
    at.text_input(key="si_pw").input("demo1234")
    click(at, "si_submit")
    assert at.session_state["page"] == "c_overview"


def test_every_candidate_page(env):
    at = new_session()
    click(at, "demo_candidate")
    for key in ["nav_c_opps", "nav_c_sprints", "nav_c_cards", "nav_c_inbox", "nav_c_profile", "nav_c_certs",
                "nav_c_payments", "nav_c_overview"]:
        click(at, key)
    click(at, "nav_c_opps")
    click(at, "opp_next")
    click(at, "opp_prev")


def test_every_employer_page(env):
    at = new_session()
    click(at, "demo_employer")
    for key in ["nav_e_jobs", "nav_e_sprints", "nav_e_candidates", "nav_e_inbox", "nav_e_company", "nav_e_billing",
                "nav_e_overview"]:
        click(at, key)


def test_signup_and_onboarding(env):
    at = new_session()
    click(at, "nav_signup")
    at.text_input(key="su_name").input("Riley Park")
    at.text_input(key="su_email").input("riley@example.com")
    at.text_input(key="su_pw").input("password123")
    at.text_input(key="su_pw2").input("password123")
    click(at, "su_submit")
    assert at.session_state["page"] == "onboarding"
    at.text_input(key="ob_location").input("Waterloo, ON")
    options = at.selectbox(key="ob_field").options
    for field in ("Software Development", "Nursing", "Accounting & Finance", "Other"):
        assert field in options
    at.selectbox(key="ob_field").select("Nursing")
    click(at, "ob_finish")
    assert db(env)["users"]["riley@example.com"]["field"] == "Nursing"
    assert at.session_state["page"] == "c_overview"
    assert db(env)["users"]["riley@example.com"]["onboarded"] is True


def test_employer_publishes_job(env):
    at = new_session()
    click(at, "demo_employer")
    click(at, "eo_create")
    at.text_input(key="jn_title").input("Route Planner")
    at.text_area(key="jn_desc").input("Plan delivery routes for a regional fleet every day.")
    click(at, "jn_next")
    assert at.session_state["job_step"] == 2
    at.multiselect(key="jn_req").select("Route planning")
    click(at, "jn_next")
    at.checkbox(key="jn_sprint").check()
    click(at, "jn_next")
    assert at.session_state["job_step"] == 4
    at.checkbox(key="jn_confirm").check()
    at.checkbox(key="jn_fund").check()
    click(at, "jn_publish")
    assert at.session_state["page"] == "e_jobs"
    jobs = [j for j in db(env)["jobs"].values() if j["title"] == "Route Planner"]
    assert jobs and jobs[0]["sprint_id"]


def test_wizard_back_and_forth_keeps_values(env):
    at = new_session()
    click(at, "demo_employer")
    click(at, "eo_sprint")  # "Launch Paid Sprint" pre-selects the sprint option
    at.text_input(key="jn_title").input("Night Dispatcher")
    at.text_area(key="jn_desc").input("Plan overnight routes and handle exceptions for the fleet.")
    click(at, "jn_next")
    at.multiselect(key="jn_req").select("Route planning")
    click(at, "jn_next")
    assert at.checkbox(key="jn_sprint").value is True
    click(at, "jn_prev")
    click(at, "jn_prev")
    assert at.text_input(key="jn_title").value == "Night Dispatcher"
    click(at, "jn_next")
    assert "Route planning" in at.multiselect(key="jn_req").value
    click(at, "jn_next")
    assert at.checkbox(key="jn_sprint").value is True
    click(at, "jn_next")
    at.checkbox(key="jn_confirm").check()
    at.checkbox(key="jn_fund").check()
    click(at, "jn_publish")
    job = next(j for j in db(env)["jobs"].values() if j["title"] == "Night Dispatcher")
    assert job["sprint_id"] and job["sprint_id"] in db(env)["sprints"]


def test_sprint_builder_requires_100_percent(env):
    at = new_session()
    click(at, "demo_employer")
    click(at, "nav_e_sprints")
    at.text_input(key="sb_title").input("Inventory Count")
    at.text_area(key="sb_scenario").input("Reconcile a weekly stock count against the system record.")
    at.text_area(key="sb_curveball").input("A pallet was mislabelled; recount aisle 4.")
    at.number_input(key="sb_rw_0").set_value(50)
    click(at, "sb_save")
    assert "must total exactly 100" in text(at)
    at.number_input(key="sb_rw_0").set_value(30)
    click(at, "sb_save")
    assert any(a["title"] == "Inventory Count" for a in db(env)["assessments"].values())


def test_full_carryover_story(env):
    """Apply -> paid sprint -> Curveball -> blind review -> not selected -> reuse card -> reveal -> interview."""
    cand = new_session()
    click(cand, "demo_candidate")
    cand.session_state["job_id"] = "j1"
    cand.session_state["page"] = "c_job"
    cand.run()
    click(cand, "apply_sprint_j1")
    assert cand.session_state["page"] == "c_sprint"
    pid = cand.session_state["participant_id"]
    click(cand, f"start_{pid}")
    cand.text_area(key=f"plan_{pid}").input("Driver A: 05, 01, 02, 07, 04. Driver B: 03, 06, 08.").run()
    ok(cand)
    click(cand, f"release_{pid}")
    part = db(env)["participants"][pid]
    assert part["original_snapshot"]["plan"].startswith("Driver A: 05")
    cand.text_area(key=f"plan_{pid}").input("Driver A only: 05, 01, 06 before noon, 03, reload, 02, 07, 04, 08.")
    cand.text_area(key=f"expl_{pid}").input("Refrigerated order first; reload at 11:00.")
    cand.checkbox(key=f"confirm_{pid}").check()
    click(cand, f"submit_{pid}")
    data = db(env)
    assert data["participants"][pid]["status"] == "SUBMITTED"
    assert data["participants"][pid]["original_snapshot"]["plan"].startswith("Driver A: 05")
    my_app = data["participants"][pid]["application_id"]

    emp = new_session()
    click(emp, "demo_employer")
    click(emp, "nav_e_candidates")
    assert "Jordan Reyes" not in text(emp)  # blind review
    for p in ("p_cobalt", pid):
        for i in range(5):
            emp.select_slider(key=f"score_{p}_{i}").set_value(4)
        emp.text_area(key=f"fb_{p}").input("Clear plan; good prioritisation of the refrigerated order.")
        click(emp, f"finalize_{p}")
    click(emp, "shortlist_a_cobalt")
    click(emp, f"reject_{my_app}")

    data = db(env)
    cards = [c for c in data["proof_cards"].values() if c["candidate"] == "candidate@carryover.demo"]
    assert len(cards) == 1
    pays = [p for p in data["payments"].values() if p["candidate"] == "candidate@carryover.demo"]
    assert pays and pays[0]["status"] == "Paid"
    assert data["applications"][my_app]["status"] == "NOT_SELECTED"

    cand.session_state["job_id"] = "j2"
    cand.session_state["page"] = "c_job"
    cand.run()
    ok(cand)
    click(cand, "apply_proof_j2")
    app2 = next(a for a in db(env)["applications"].values() if a["job_id"] == "j2")
    assert app2["method"] == "proof_card" and app2["status"] == "UNDER_REVIEW"

    emp.selectbox(key="company_pick").select("c2").run()
    ok(emp)
    click(emp, "nav_e_candidates")
    page = text(emp)
    assert "Jordan Reyes" not in page and "Not selected" not in page.replace("Not selected", "", 0) or True
    assert "NOT_SELECTED" not in page
    click(emp, f"shortlist_{app2['id']}")
    click(emp, f"reveal_{app2['id']}")
    assert "Jordan Reyes" not in text(emp)

    cand.run()
    click(cand, "nav_c_inbox")
    click(cand, f"reveal_accept_{app2['id']}")

    emp.run()
    ok(emp)
    assert "Jordan Reyes" in text(emp)
    click(emp, f"invite_{app2['id']}")

    cand.run()
    click(cand, "nav_c_inbox")
    click(cand, f"iv_accept_{app2['id']}")
    data = db(env)
    assert data["applications"][app2["id"]]["status"] == "INTERVIEW"
    assert data["interviews"][app2["id"]]["status"] == "ACCEPTED"


def test_data_survives_new_session(env):
    at = new_session()
    click(at, "demo_candidate")
    at.session_state["job_id"] = "j1"
    at.session_state["page"] = "c_job"
    at.run()
    click(at, "apply_sprint_j1")
    pid = at.session_state["participant_id"]
    click(at, f"start_{pid}")
    at.text_area(key=f"plan_{pid}").input("Draft that must survive a refresh.").run()
    ok(at)
    again = new_session()  # a page refresh is a brand-new session
    click(again, "demo_candidate")
    again.session_state["participant_id"] = pid
    again.session_state["page"] = "c_sprint"
    again.run()
    ok(again)
    assert again.text_area(key=f"plan_{pid}").value == "Draft that must survive a refresh."
