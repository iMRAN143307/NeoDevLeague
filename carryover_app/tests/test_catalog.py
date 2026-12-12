"""Courses & certifications catalogue: every sector covered, providers linked, tied to job postings."""
import catalog

from test_app import click, env, new_session, text  # noqa: F401 (env is a fixture)


def test_catalog_covers_every_sector_and_links_providers():
    covered = {s for c in catalog.CATALOG.values() for s in c["sectors"]}
    assert set(catalog.SECTORS) <= covered
    for c in catalog.CATALOG.values():
        assert c["url"].startswith("https://") and c["provider_url"].startswith("https://")
        assert c["kind"] in ("Course", "Certification") and c["subject"] and c["skills"]
        assert set(c["skills"]) <= set(catalog.ALL_SKILLS)
    stat = catalog.CATALOG["harvard-stat110"]
    assert stat["issuer"] == "Harvard University" and stat["subject"] == "Mathematics"


def test_certifications_page_filters_and_links_to_jobs(env):
    at = new_session()
    click(at, "demo_candidate")
    at.session_state["page"] = "c_certs"
    at.run()
    at.selectbox(key="cert_sector").select("Healthcare").run()
    keys = {b.key for b in at.button if b.key and b.key.startswith("cert_pick_")}
    assert "cert_pick_first-aid" in keys and "cert_pick_cs50x" not in keys
    click(at, "cert_pick_first-aid")
    page = text(at)
    assert "Canadian Red Cross" in page and "redcross.ca" in page
    assert "certjob_first-aid_j8" in {b.key for b in at.button}      # PSW posting requires it
    at.selectbox(key="cert_sector").select("All").run()
    at.text_input(key="cert_q").input("Probability").run()
    click(at, "cert_pick_harvard-stat110")
    assert "Harvard University" in text(at) and "Mathematics" in text(at)


def test_job_page_suggests_courses(env):
    at = new_session()
    click(at, "demo_candidate")
    at.session_state["job_id"] = "j7"
    at.session_state["page"] = "c_job"
    at.run()
    assert "Courses that build these skills" in text(at)
    assert any(b.key.startswith("jobcourse_j7_") for b in at.button if b.key)
