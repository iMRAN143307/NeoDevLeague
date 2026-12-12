"""
Carryover — desktop prototype
One paid audition. More than one shot.

Run locally:
    pip install -r requirements.txt
    streamlit run app.py

Everything in this prototype is fictional: companies, candidates and payments.
No real money moves. Postgres when configured, otherwise local JSON and SQLite.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import streamlit as st

import storage
import conversations
import catalog
from identity import ASSETS, CHECK, company_mark, job_heading, styles

st.set_page_config(page_title="Carryover · Work-first hiring", page_icon=str(ASSETS / "mark.svg"), layout="wide", initial_sidebar_state="auto")

# ──────────────────────────────────────────────────────────── constants

APP_DIR = Path(__file__).resolve().parent
DATA_PATH = Path(os.environ.get("CARRYOVER_DATA", str(APP_DIR / "carryover_data.json")))
UPLOAD_DIR = Path(os.environ.get("CARRYOVER_UPLOADS", str(APP_DIR / "carryover_uploads")))
SCHEMA = 1
DEMO_SECONDS_PER_MINUTE = 2      # accelerated demo: one sprint hour = two real minutes
PAGE_SIZE = 4
PLATFORM_FEE_PER_SEAT = 30       # proposed pilot hosting fee (CAD) per sprint seat
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

ALIASES = ["Cobalt", "Ochre", "Umber", "Slate", "Juniper", "Sienna", "Indigo", "Linen",
           "Basalt", "Fennel", "Garnet", "Pewter", "Russet", "Flint", "Moss", "Birch"]

STATUS_LABEL = {
    "APPLIED": "Applied", "ASSESSMENT_PENDING": "Assessment pending", "UNDER_REVIEW": "Under review",
    "SHORTLISTED": "Shortlisted", "REVEAL_PENDING": "Reveal requested", "REVEALED": "Identities revealed",
    "INTERVIEW": "Interview", "OFFERED": "Offer extended", "HIRED": "Hired",
    "NOT_SELECTED": "Not selected", "WITHDRAWN": "Withdrawn", "EXPIRED": "Expired",
}
ACTIVE_APP = {"APPLIED", "ASSESSMENT_PENDING", "UNDER_REVIEW", "SHORTLISTED", "REVEAL_PENDING",
              "REVEALED", "INTERVIEW", "OFFERED"}
PIPELINE = ["SHORTLISTED", "REVEAL_PENDING", "REVEALED", "INTERVIEW", "OFFERED", "HIRED"]
P_STATUS = {"ENROLLED": "Enrolled — not started", "STARTED": "In progress", "SUBMITTED": "Submitted",
            "EXPIRED": "Expired", "WITHDRAWN": "Withdrawn"}
LABELS = {"READY_TO_APPLY": "Ready to Apply", "PARTIAL_MATCH": "Partial Match",
          "SPRINT_REQUIRED": "Sprint Available", "CERTIFICATION_REQUIRED": "Certification Required"}
SKILL_CATALOG = sorted(set(catalog.ALL_SKILLS) | {
    "Route planning", "Time management", "Customer communication", "Operational prioritization",
    "Spreadsheet modelling", "Inventory control", "Data analysis", "Written clarity", "Prioritization",
    "Problem-solving", "Customer service", "Scheduling", "Safety compliance", "Team leadership", "SQL",
})
FIELDS = [
    # Technology
    "Software Development", "Web & Mobile Development", "Data & Analytics", "AI & Machine Learning",
    "Cybersecurity", "IT Support & Networking", "Cloud & DevOps", "UX / UI Design", "Product Management",
    # Medical & health
    "Nursing", "Medicine & Physician Assistance", "Pharmacy", "Dental", "Medical Laboratory",
    "Allied Health (Physio, OT, Respiratory)", "Personal Support & Home Care", "Mental Health & Social Work",
    "Health Administration",
    # Business
    "Accounting & Finance", "Banking & Insurance", "Business Analysis", "Consulting", "Marketing & Communications",
    "Sales & Business Development", "Human Resources", "Administration", "Project Management",
    "Entrepreneurship & Small Business",
    # Operations, trades and services
    "Operations & Logistics", "Warehousing", "Supply Chain & Procurement", "Manufacturing", "Engineering",
    "Skilled Trades (Electrical, Plumbing, HVAC)", "Construction", "Automotive", "Customer Support",
    "Retail", "Hospitality & Food Service",
    # Public sector, education and creative
    "Education & Teaching", "Early Childhood Education", "Legal", "Government & Public Service",
    "Science & Research", "Environment & Sustainability", "Media & Journalism", "Arts & Design",
    "Other",
]
CATEGORIES = ["Technology", "Healthcare", "Business & Finance", "Sales & Marketing", "Logistics", "Operations",
              "Warehousing", "Customer Support", "Data", "Administration", "Engineering", "Skilled Trades",
              "Education", "Hospitality", "Retail", "Creative", "Public Sector", "Science & Research"]
EMPLOYMENT = ["Full-time", "Part-time", "Contract"]
WORK_MODES = ["Remote", "Hybrid", "On-site"]
INDUSTRIES = ["Logistics", "Customer operations", "Retail", "Manufacturing", "Technology", "Other"]
SIZES = ["1–10", "11–50", "51–200", "201–1,000", "1,000+"]


# ──────────────────────────────────────────────────────────── small helpers
def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def esc_multiline(v) -> str:
    return esc(v).replace("\n", "<br>") if v else "<span class='co-muted'>—</span>"


def md(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


def money(v, cur: str = "CAD") -> str:
    return f"${v:,.0f} {cur}"


def salary(job) -> str:
    return f"${job['salary_min']:,} – ${job['salary_max']:,} {job['currency']}"


def fmt_dt(dt) -> str:
    return dt.astimezone().strftime("%b %d, %Y · %H:%M") if isinstance(dt, datetime) else "—"


def fmt_d(d) -> str:
    if isinstance(d, datetime):
        d = d.astimezone().date()
    return d.strftime("%b %d, %Y") if isinstance(d, date) else "—"


def sha256(data) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def hash_pw(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 60_000).hex()


def rule() -> None:
    md('<div class="co-rule"></div>')


def hair() -> None:
    md('<div class="co-hair"></div>')


def header(title: str, sub: str | None = None, eyebrow: str | None = None) -> None:
    kicker = f'<div class="co-eyebrow">{esc(eyebrow)}</div>' if eyebrow else ''
    description = f'<p class="co-sub">{esc(sub)}</p>' if sub else ''
    md(f'<div class="page-head">{kicker}<h1 class="co-h">{esc(title)}</h1>{description}</div>')


def label(text: str, ok: bool = True) -> str:
    return f'<span class="co-label {"co-ok" if ok else "co-warn"}">{esc(text)}</span>'


# ──────────────────────────────────────────────────────────── persistence
def _enc(o):
    if isinstance(o, datetime):
        return {"__dt__": o.isoformat()}
    if isinstance(o, date):
        return {"__d__": o.isoformat()}
    raise TypeError(f"Cannot serialise {type(o)}")


def _dec(d):
    if len(d) == 1 and "__dt__" in d:
        return datetime.fromisoformat(d["__dt__"])
    if len(d) == 1 and "__d__" in d:
        return date.fromisoformat(d["__d__"])
    return d


def store():
    """Postgres when a database URL is configured (Streamlit Cloud), else the local JSON file."""
    try:
        return storage.get_store(DATA_PATH, UPLOAD_DIR)
    except Exception as e:  # misconfigured database: fail loudly rather than silently losing data
        st.error(f"Could not connect to the database configured in secrets: {type(e).__name__}. "
                 "Check the [database] url in your app's Secrets.")
        st.stop()


def sync_catalog(db) -> None:
    """Add new catalogue entries and refresh provider details in previously saved data."""
    certs = db.setdefault("certifications", {})
    for cid, entry in catalog.CATALOG.items():
        certs[cid] = {**certs.get(cid, {}), **entry}


def courses_for(db, skills, exclude=()):
    """Catalogue entries that build any of the given skills, best overlap first."""
    want = set(skills)
    hits = [(len(want & set(c.get("skills", []))), c) for c in db["certifications"].values()
            if c["id"] not in exclude and want & set(c.get("skills", []))]
    return [c for _, c in sorted(hits, key=lambda h: (-h[0], h[1]["name"]))]


def provider_badge(c, size=22) -> str:
    domain = c.get("provider_domain")
    icon = (f'<img class="prov-logo" src="{esc(catalog.logo_url(domain))}" alt="" width="{size}" height="{size}">'
            if domain else "")
    href = esc(c.get("provider_url") or c.get("url") or "#")
    return f'<a class="prov" href="{href}" target="_blank" rel="noopener">{icon}<span>{esc(c["issuer"])}</span></a>'


def get_db() -> dict:
    """Shared store. Reloads when another session has saved newer data."""
    ss = st.session_state
    s = store()
    try:
        token = s.token()
    except Exception:
        token = ss.get("_db_mtime")
    if "_db" not in ss or (token is not None and token != ss.get("_db_mtime")):
        db, raw = None, None
        try:
            raw, token = s.load()
            if raw is not None:
                db = json.loads(raw, object_hook=_dec)
                if db.get("schema") != SCHEMA:
                    db, raw = None, None
        except Exception:
            db, raw = None, None
        if db is None:
            db = seed()
        sync_catalog(db)
        ss["_db"], ss["_db_mtime"], ss["_db_saved"] = db, token, raw
    return ss["_db"]


def save_db() -> None:
    ss = st.session_state
    text = json.dumps(ss["_db"], default=_enc, indent=1)
    if text == ss.get("_db_saved"):
        return
    try:
        token = store().save(text)
        ss["_db_saved"], ss["_db_mtime"] = text, token
    except Exception:
        pass


# ──────────────────────────────────────────────────────────── seed data (fictional)
DISPATCH_ORDERS = """order,customer,area,window,notes
01,Grand River Bakery,Downtown Kitchener,08:00-10:00,
02,Laurier Print Shop,Uptown Waterloo,09:00-12:00,
03,Bridgeport Pharmacy,Bridgeport,10:00-12:00,Signature required
04,Doon Hardware,Doon,12:00-15:00,
05,Victoria Park Cafe,Victoria Park,08:00-11:00,
06,Fairway Grocers,Fairway,13:00-16:00,Refrigerated goods
07,Westmount Dental,Westmount,11:00-14:00,
08,Lakeshore Florist,Lakeshore,14:00-17:00,Fragile
"""
FLEET_NOTES = """Fleet notes (fictional scenario)
- Two vans. Each van carries up to five orders per load.
- Driver A and Driver B. Shifts run 08:00-17:00 from the Kitchener depot.
- Allow 15 minutes per stop and 15-25 minutes between neighbourhoods.
- Returning to the depot to reload takes 30 minutes.
"""
SUPPORT_TICKETS = """ticket,tier,opened,summary
T-101,Standard,08:05,Cannot reset password
T-102,Business,08:12,Invoice charged twice
T-103,Standard,08:20,How do I export my data?
T-104,Business,08:31,Team member locked out before payroll run
T-105,Standard,08:40,Feature request: dark mode
T-106,Standard,08:44,Order arrived damaged
"""


def seed() -> dict:
    today, now = date.today(), utcnow()
    salt = "carryover-demo"
    db: dict = {k: {} for k in ("users", "people", "companies", "assessments", "jobs", "sprints",
                                "applications", "participants", "evaluations", "proof_cards", "shares",
                                "payments", "reveals", "interviews", "certifications")}
    db.update(schema=SCHEMA, messages=[], cand_certs=[], corrections=[])

    db["certifications"] = {k: dict(v) for k, v in catalog.CATALOG.items()}

    db["assessments"] = {
        "dispatch-v1": {
            "id": "dispatch-v1", "title": "Dispatch Sprint", "version": "v1", "industry": "Logistics",
            "card_title": "Logistics & Dispatch Planning",
            "scenario": ("You are the evening dispatcher for a regional delivery company in Kitchener–Waterloo. "
                         "Tomorrow you have two drivers, two vans and eight customer orders. Build the delivery "
                         "schedule and explain your reasoning."),
            "requirements": ["Assign every order to a driver with a planned arrival time.",
                             "Explain how you sequenced each route.",
                             "Draft one message to any customer whose delivery window is at risk."],
            "resources": [{"name": "orders.csv", "content": DISPATCH_ORDERS, "mime": "text/csv"},
                          {"name": "fleet-notes.txt", "content": FLEET_NOTES, "mime": "text/plain"}],
            "duration_min": 240, "curveball_offset_min": 120,
            "curveball": ("Driver B has called in sick. Order 06 contains refrigerated goods and must now arrive "
                           "before 12:00. Revise your schedule and explain your priorities."),
            "allowed_tools": "Spreadsheets, maps and calculators.",
            "ai_policy": ("AI assistants may be used to draft text. Your plan and reasoning must be your own and "
                          "explained in your own words."),
            "rubric": [
                {"name": "Problem-solving", "weight": 30, "description": "Produces a workable schedule that respects the constraints."},
                {"name": "Accuracy", "weight": 25, "description": "Times, capacities and windows are calculated correctly."},
                {"name": "Adaptability", "weight": 20, "description": "Revises sensibly after the Curveball."},
                {"name": "Communication", "weight": 15, "description": "Customer message is clear, honest and specific."},
                {"name": "Time management", "weight": 10, "description": "Delivers within the sprint window."},
            ],
            "skills": ["Route planning", "Time management", "Customer communication", "Operational prioritization"],
            "created_by": "carryover", "locked_at": now,
        },
        "support-v1": {
            "id": "support-v1", "title": "Customer Support Sprint", "version": "v1", "industry": "Customer operations",
            "card_title": "Customer Support Triage",
            "scenario": ("You are first on shift for a small software company's support queue. Six tickets are "
                         "waiting. Triage them, draft replies to the two most urgent, and explain your order."),
            "requirements": ["Rank all six tickets and justify the order.",
                             "Draft complete replies to the two most urgent tickets.",
                             "Note anything that should be escalated."],
            "resources": [{"name": "tickets.csv", "content": SUPPORT_TICKETS, "mime": "text/csv"}],
            "duration_min": 180, "curveball_offset_min": 90,
            "curveball": ("A payment-provider outage has just been announced. Four new customers report failed "
                           "payments. Revise your triage and draft one status message for all affected customers."),
            "allowed_tools": "Any text editor.",
            "ai_policy": "AI drafting tools are permitted. Explain the decisions you made.",
            "rubric": [
                {"name": "Empathy", "weight": 25, "description": "Replies acknowledge the customer's situation."},
                {"name": "Accuracy", "weight": 25, "description": "Information given is correct and actionable."},
                {"name": "Prioritization", "weight": 20, "description": "Urgent and high-impact issues come first."},
                {"name": "Adaptability", "weight": 20, "description": "Re-plans sensibly after the outage."},
                {"name": "Clarity", "weight": 10, "description": "Writing is concise and easy to follow."},
            ],
            "skills": ["Customer communication", "Prioritization", "Written clarity", "Problem-solving"],
            "created_by": "carryover", "locked_at": now,
        },
    }

    def company(cid, name, industry, city, size, desc):
        return {"id": cid, "name": name, "industry": industry, "location": city, "size": size,
                "website": name.lower().replace(" ", "-").replace(".", "") + ".example",
                "description": desc, "verified": True, "verified_at": now, "registration": "Demo company",
                "decisions": 0, "on_time": 0, "members": ["employer@carryover.demo"]}

    for c in (
        company("c1", "Northbound Freight Co.", "Logistics", "Kitchener, ON", "51–200", "Regional same-day and next-day freight."),
        company("c2", "Harbourline Distribution", "Logistics", "Cambridge, ON", "201–1,000", "Distribution for grocery and pharmacy retailers."),
        company("c3", "Maple Route Supply", "Logistics", "Guelph, ON", "51–200", "Industrial supply and warehousing."),
        company("c4", "Fieldstone Services", "Customer operations", "Waterloo, ON", "11–50", "Outsourced customer support for software companies."),
        company("c5", "Lakeview Community Health", "Healthcare", "Kitchener, ON", "201–1,000", "Home care and community health services."),
        company("c6", "Northstar Analytics", "Technology", "Waterloo, ON", "11–50", "Data and IT services for small businesses."),
    ):
        db["companies"][c["id"]] = c

    def job(jid, cid, title, loc, mode, etype, smin, smax, desc, resp, req, pref, certs, pcerts, accepted,
            sprint_id=None, app_days=8, posted_days=3):
        posted = today - timedelta(days=posted_days)
        return {"id": jid, "company_id": cid, "title": title, "location": loc, "work_mode": mode,
                "employment_type": etype, "salary_min": smin, "salary_max": smax, "currency": "CAD",
                "description": desc, "responsibilities": resp, "required_skills": req, "preferred_skills": pref,
                "required_certs": certs, "preferred_certs": pcerts, "accepted_assessments": accepted,
                "sprint_id": sprint_id, "application_deadline": today + timedelta(days=app_days),
                "decision_deadline": today + timedelta(days=app_days + 7), "posted": posted,
                "expires_at": posted + timedelta(days=14), "status": "Published", "hiring_owner": "Avery Chen",
                "blind": True}

    for j in (
        job("j1", "c1", "Logistics Coordinator", "Kitchener, ON", "Hybrid", "Full-time", 52000, 62000,
            "Coordinate daily routes for a twelve-van fleet and keep customers informed when plans change.",
            ["Build next-day route plans", "Re-plan around absences and delays", "Update customers on changes"],
            ["Route planning", "Time management"], ["Spreadsheet modelling"], [], ["first-aid"], ["dispatch-v1"],
            sprint_id="s1", app_days=8),
        job("j2", "c2", "Operations Coordinator", "Kitchener, ON", "Hybrid", "Full-time", 55000, 68000,
            "Support the operations lead in scheduling, carrier coordination and exception handling.",
            ["Schedule outbound loads", "Resolve delivery exceptions", "Report weekly on-time performance"],
            ["Route planning", "Customer communication"], ["Spreadsheet modelling"], [], [], ["dispatch-v1"],
            app_days=8),
        job("j3", "c3", "Dispatch Planner", "Guelph, ON", "On-site", "Full-time", 50000, 60000,
            "Plan regulated and general freight across southern Ontario.",
            ["Plan daily dispatch", "Prepare shipping documents", "Coordinate with warehouse leads"],
            ["Route planning"], ["Safety compliance"], ["tdg"], [], ["dispatch-v1"], app_days=10),
        job("j4", "c3", "Warehouse Team Lead", "Guelph, ON", "On-site", "Full-time", 48000, 56000,
            "Lead a six-person evening shift in a regional warehouse.",
            ["Run shift handover", "Assign picking and loading tasks", "Maintain safety standards"],
            ["Team leadership"], ["Inventory control"], ["forklift"], ["whmis"], [], app_days=12),
        job("j5", "c4", "Customer Support Specialist", "Waterloo, ON", "Remote", "Part-time", 38000, 44000,
            "Answer customer questions for software clients by email and chat.",
            ["Resolve tickets within agreed times", "Escalate incidents", "Write help-centre updates"],
            ["Customer communication", "Written clarity"], ["Prioritization"], [], [], ["support-v1"],
            sprint_id="s2", app_days=9),
        job("j6", "c2", "Fleet Operations Analyst", "Cambridge, ON", "Hybrid", "Contract", 60000, 72000,
            "Six-month contract analysing route performance and fleet utilisation.",
            ["Analyse route data", "Recommend schedule changes", "Present findings to operations"],
            ["Route planning", "Operational prioritization"], ["Data analysis"], [], [], ["dispatch-v1"], app_days=11),
        job("j7", "c6", "Junior Data Analyst", "Waterloo, ON", "Hybrid", "Full-time", 58000, 70000,
            "Turn client sales and operations data into weekly reports and dashboards.",
            ["Clean and query client data", "Build weekly dashboards", "Explain findings to non-technical clients"],
            ["Data analysis", "SQL"], ["Data visualisation", "Statistics", "Excel"], [], ["google-data"], [], app_days=12),
        job("j8", "c5", "Personal Support Worker", "Kitchener, ON", "On-site", "Part-time", 40000, 46000,
            "Provide personal care and companionship to clients living at home.",
            ["Assist with daily living activities", "Record care notes", "Follow infection-control procedures"],
            ["Patient care", "Infection control"], ["Mental health support"], ["first-aid"], ["psw", "mhfa"], [],
            app_days=10),
        job("j9", "c6", "IT Support Technician", "Waterloo, ON", "On-site", "Full-time", 48000, 58000,
            "First-line support for laptops, accounts and office networks at client sites.",
            ["Resolve help-desk tickets", "Set up devices and accounts", "Escalate network issues"],
            ["IT troubleshooting", "Customer service"], ["Networking", "Cybersecurity"], [], ["google-it"], [],
            app_days=12),
    ):
        db["jobs"][j["id"]] = j

    for s in (
        {"id": "s1", "job_id": "j1", "company_id": "c1", "assessment_id": "dispatch-v1", "stipend": 100,
         "currency": "CAD", "participant_limit": 5, "funding": "FUNDED", "funded_at": now, "created": now,
         "ai_policy": None},
        {"id": "s2", "job_id": "j5", "company_id": "c4", "assessment_id": "support-v1", "stipend": 80,
         "currency": "CAD", "participant_limit": 5, "funding": "FUNDED", "funded_at": now, "created": now,
         "ai_policy": None},
    ):
        db["sprints"][s["id"]] = s

    db["users"]["candidate@carryover.demo"] = {
        "email": "candidate@carryover.demo", "role": "candidate", "name": "Jordan Reyes", "salt": salt,
        "pw": hash_pw("demo1234", salt), "onboarded": True, "created": now,
        "location": "Kitchener, ON", "field": "Operations & Logistics",
        "summary": "Business student looking for a first operations role. Organised, calm under pressure.",
        "skills": [{"name": "Spreadsheet modelling", "label": "Self-declared"},
                   {"name": "Customer service", "label": "Self-declared"}],
        "projects": [{"id": "pr1", "title": "Campus food bank delivery rota", "type": "Case study", "url": "",
                      "contribution": "Built the weekly volunteer driver rota for 40 households.",
                      "label": "Self-declared"}],
        "prefs": {"categories": ["Logistics", "Operations"], "employment": ["Full-time", "Part-time"],
                  "salary_min": 45000, "salary_max": 65000, "availability": "Two weeks", "portfolio": ""},
    }
    db["users"]["employer@carryover.demo"] = {
        "email": "employer@carryover.demo", "role": "employer", "name": "Avery Chen", "salt": salt,
        "pw": hash_pw("demo1234", salt), "onboarded": True, "created": now, "title": "Hiring Manager",
        "companies": ["c1", "c2", "c3", "c4", "c5", "c6"],
    }
    # A second (seeded, fictional) participant so blind review has two submissions to compare.
    db["people"]["seed:cobalt"] = {"name": "Sam Okafor", "email": "sam.okafor@example.com", "location": "Waterloo, ON"}
    db["applications"]["a_cobalt"] = {"id": "a_cobalt", "job_id": "j1", "candidate": "seed:cobalt", "alias": "Cobalt",
                                      "method": "sprint", "status": "UNDER_REVIEW", "applied_at": now - timedelta(days=2),
                                      "decision_at": None, "proof_card_id": None, "share_id": None}
    db["participants"]["p_cobalt"] = {
        "id": "p_cobalt", "sprint_id": "s1", "application_id": "a_cobalt", "candidate": "seed:cobalt",
        "alias": "Cobalt", "status": "SUBMITTED", "enrolled_at": now - timedelta(days=2),
        "started_at": now - timedelta(days=1, hours=4), "expires_at": now - timedelta(days=1),
        "curveball_at": now - timedelta(days=1, hours=2), "curveball_released_at": now - timedelta(days=1, hours=2),
        "demo": False, "draft_plan": "", "draft_expl": "", "draft_links": "", "saved_at": None,
        "original_snapshot": {"plan": ("Driver A: 05 (08:15), 01 (08:50), 02 (09:45), 07 (11:05), 04 (12:20)\n"
                                        "Driver B: 03 (10:15), 06 (13:20), 08 (14:40)\n"
                                        "Grouped by neighbourhood. Bakery and cafe first because of early windows."),
                               "explanation": "", "captured_at": now - timedelta(days=1, hours=2)},
        "final_plan": ("Driver A only (Driver B absent):\n08:15 05 Victoria Park Cafe\n08:50 01 Grand River Bakery\n"
                       "09:40 06 Fairway Grocers (refrigerated, moved up)\n10:35 03 Bridgeport Pharmacy (signature)\n"
                       "11:00 Back to depot, reload 02, 07, 04, 08\n12:05 02 Laurier Print Shop (late, customer told)\n"
                       "12:45 07 Westmount Dental\n13:40 04 Doon Hardware\n15:00 08 Lakeshore Florist"),
        "explanation": ("The refrigerated order is the only constraint that cannot slip, so it moves to third. "
                        "One driver cannot carry eight orders in one load, so I reload at 11:00. Order 02 will miss "
                        "its window; I would call them tonight and offer 12:00–12:30."),
        "links": "", "files": [], "submitted_at": now - timedelta(days=1, hours=1),
        "hash": sha256("cobalt-seed"), "receipt_id": "RC-SEED0001",
    }
    db["payments"]["PAY-SEED0001"] = {"id": "PAY-SEED0001", "candidate": "seed:cobalt", "participant_id": "p_cobalt",
                                      "sprint_id": "s1", "company_id": "c1", "amount": 100, "currency": "CAD",
                                      "status": "Authorized", "simulated": True, "created": now - timedelta(days=1),
                                      "paid_at": None, "description": "Dispatch Sprint v1 stipend"}
    notify(db, "candidate@carryover.demo", "Welcome to Carryover",
           "Your work counts here even when you are not selected. Start with a paid sprint under Opportunities.")
    return db


# ──────────────────────────────────────────────────────────── domain logic
def notify(db, to, subject, body, kind="info", ref=None, sender="Carryover"):
    db["messages"].append({"id": new_id("msg"), "to": to, "from": sender, "subject": subject, "body": body,
                           "kind": kind, "ref": ref, "created": utcnow(), "read": False, "read_at": None})


def flash(msg: str, kind: str = "ok") -> None:
    st.session_state["flash"] = {"msg": msg, "kind": kind}


def show_flash() -> None:
    f = st.session_state.pop("flash", None)
    if f:
        md(f'<div class="co-flash {"err" if f["kind"] == "err" else ""}">{esc(f["msg"])}</div>')


def go(page: str, **state) -> None:
    st.session_state.show_safety = False
    if st.session_state.get('me'):
        st.session_state.me = False
    if page not in {'c_opps', 'e_jobs', 'c_job'} and st.session_state.get('f_q'):
        st.session_state.f_q = ''
    if page.endswith('_messages'):
        st.session_state.dock_open = False
        st.session_state.thread = None
    if st.session_state.get("mobilemenu"):
        st.session_state["mobilemenu"] = False
    if page not in {"signin", "signup", "onboarding"}:
        st.session_state.pop("requested_job", None)
    st.session_state["page"] = page
    for k, v in state.items():
        st.session_state[k] = v


def current_user(db):
    email = st.session_state.get("user")
    return db["users"].get(email) if email else None


def company_name(db, cid) -> str:
    c = db["companies"].get(cid)
    return c["name"] if c else "Unknown company"


def employer_badge(c) -> str:
    parts = ["Verified employer" if c["verified"] else "Verification pending"]
    if c["decisions"] == 0:
        parts.append("New employer")
    return " · ".join(parts)


def response_history(c) -> str:
    if c["decisions"] == 0:
        return "New employer — no response history yet."
    return f"Decided by the promised deadline on {c['on_time']} of {c['decisions']} applications."


def active_jobs(db):
    today = date.today()
    return [j for j in db["jobs"].values()
            if j["status"] == "Published" and j["application_deadline"] >= today and j["expires_at"] >= today]


def my_cards(db, email):
    now = utcnow()
    return [c for c in db["proof_cards"].values()
            if c["candidate"] == email and not c.get("revoked_at") and (c["expires_at"] is None or c["expires_at"] > now)]


def sprint_seats_left(db, sprint) -> int:
    taken = sum(1 for p in db["participants"].values()
                if p["sprint_id"] == sprint["id"] and p["status"] != "WITHDRAWN")
    return max(0, sprint["participant_limit"] - taken)


def existing_app(db, job_id, email):
    for a in db["applications"].values():
        if a["job_id"] == job_id and a["candidate"] == email and a["status"] != "WITHDRAWN":
            return a
    return None


def compatibility(db, job, email) -> dict:
    """Explainable matching against the listing's published requirements."""
    u = db["users"].get(email, {})
    cards = my_cards(db, email)
    by_assessment = {c["assessment_id"]: c for c in cards}
    held = {cc["cert_id"] for cc in db["cand_certs"] if cc["candidate"] == email and cc["status"] == "Verified"}
    evidenced = {s["name"] for s in u.get("skills", [])}
    for c in cards:
        evidenced.update(c["skills"])
    met, missing, missing_certs = [], [], []
    for cid in job["required_certs"]:
        name = db["certifications"][cid]["name"]
        if cid in held:
            met.append(f"Certification held: {name}")
        else:
            missing.append(f"Certification required: {name}")
            missing_certs.append(cid)
    matched = [by_assessment[a] for a in job["accepted_assessments"] if a in by_assessment]
    for c in matched:
        met.append(f"Accepts your {c['title']} Proof Card")
    for s in job["required_skills"]:
        if s not in evidenced:
            missing.append(f"Skill not yet evidenced: {s}")
    sprint = db["sprints"].get(job["sprint_id"]) if job.get("sprint_id") else None
    sprint_open = bool(sprint and sprint["funding"] == "FUNDED" and sprint_seats_left(db, sprint) > 0)
    if missing_certs:
        status = "CERTIFICATION_REQUIRED"
    elif matched:
        status = "READY_TO_APPLY"
        met.append("No additional assessment required")
    elif not job["accepted_assessments"] and not sprint:
        status = "READY_TO_APPLY"
    elif sprint_open:
        status = "SPRINT_REQUIRED"
        a = db["assessments"][sprint["assessment_id"]]
        missing.append(f"Assessment: {a['title']} {a['version']} — available here as a paid sprint")
    else:
        status = "PARTIAL_MATCH"
        names = ", ".join(f"{db['assessments'][a]['title']} {db['assessments'][a]['version']}"
                          for a in job["accepted_assessments"] if a in db["assessments"])
        missing.append(f"Accepted assessment not yet earned: {names}")
    return {"status": status, "met": met, "missing": missing, "missing_certs": missing_certs,
            "cards": matched, "sprint": sprint if sprint_open else None}


def next_alias(db, job_id) -> str:
    used = {a["alias"] for a in db["applications"].values() if a["job_id"] == job_id}
    for name in ALIASES:
        if name not in used:
            return name
    return f"Candidate {len(used) + 1}"


def make_application(db, job, email, method, status, card_id=None):
    app = {"id": new_id("app"), "job_id": job["id"], "candidate": email, "alias": next_alias(db, job["id"]),
           "method": method, "status": status, "applied_at": utcnow(), "decision_at": None,
           "proof_card_id": card_id, "share_id": None}
    db["applications"][app["id"]] = app
    return app


def create_share(db, card_id, company_id, created_by, days=60):
    token = secrets.token_urlsafe(9)
    share = {"id": new_id("share"), "proof_card_id": card_id, "company_id": company_id, "created_by": created_by,
             "token_hash": sha256(token), "created": utcnow(), "expires_at": utcnow() + timedelta(days=days),
             "revoked_at": None}
    db["shares"][share["id"]] = share
    return share, token


def share_active(share) -> bool:
    return share is not None and not share["revoked_at"] and share["expires_at"] > utcnow()


def identity(db, app):
    """Identity is only released after both parties consent."""
    rv = db["reveals"].get(app["id"])
    if (not rv or rv['status'] != 'REVEALED' or rv.get('application_id') != app['id']
            or not rv.get('candidate_consent_at') or not rv.get('employer_consent_at')
            or app['status'] not in ('REVEALED', 'INTERVIEW', 'OFFERED', 'HIRED')):
        return None
    u = db["users"].get(app["candidate"]) or db["people"].get(app["candidate"])
    if not u:
        return None
    return {"name": u["name"], "email": u.get("email", app["candidate"]), "location": u.get("location", "—")}


def anon_submission(p, *, revealed=False) -> dict:
    """Anonymised review representation. Identity fields never leave this function."""
    files = [{"label": f"Attachment {i + 1}{Path(f['name']).suffix}", "size": f["size"], "path": f["path"],
              "ext": Path(f["name"]).suffix} for i, f in enumerate(p.get("files", []))] if revealed else []
    return {"participant_id": p["id"], "alias": p["alias"],
            "original": (p.get("original_snapshot") or {}).get("plan", ""),
            "revised": p.get("final_plan", ""), "explanation": p.get("explanation", ""),
            "links": p.get("links", "") if revealed else "", "files": files, "submitted_at": p.get("submitted_at")}


def release_curveball(p, now) -> None:
    if p.get("curveball_released_at"):
        return
    p["original_snapshot"] = {"plan": p.get("draft_plan", ""), "explanation": p.get("draft_expl", ""),
                              "captured_at": now}
    p["curveball_released_at"] = now


def sync_draft(p) -> None:
    ss = st.session_state
    changed = False
    for field, key in (("draft_plan", f"plan_{p['id']}"), ("draft_expl", f"expl_{p['id']}"),
                       ("draft_links", f"links_{p['id']}")):
        if key in ss and ss[key] != p.get(field):
            p[field] = ss[key]
            changed = True
    if changed:
        p["saved_at"] = utcnow()


def tick(db, p) -> None:
    """Server-side clock: releases the Curveball and expires sprints regardless of what the browser shows."""
    if p["status"] != "STARTED":
        return
    now = utcnow()
    if now >= p["curveball_at"]:
        release_curveball(p, now)
    if now >= p["expires_at"]:
        p["status"] = "EXPIRED"
        app = db["applications"].get(p["application_id"])
        if app and app["status"] == "ASSESSMENT_PENDING":
            app["status"] = "EXPIRED"
        notify(db, p["candidate"], "Sprint expired", "The sprint window closed before a submission was received.", kind="sprint", ref=p["id"])


def release_due_payments(db) -> None:
    """Stipends cannot be held hostage: they release at the decision deadline even without an evaluation."""
    today = date.today()
    for pay in db["payments"].values():
        if pay["status"] != "Authorized":
            continue
        sprint = db["sprints"].get(pay["sprint_id"])
        job = db["jobs"].get(sprint["job_id"]) if sprint else None
        if job and job["decision_deadline"] < today:
            pay["status"], pay["paid_at"] = "Paid", utcnow()


def weighted_score(rubric, scores) -> float:
    return round(sum(scores[i] / 5 * c["weight"] for i, c in enumerate(rubric)), 1)


# ──────────────────────────────────────────────────────────── callbacks: account
def demo_login(email: str) -> None:
    db = get_db()
    u = db["users"][email]
    st.session_state["user"] = email
    if u["role"] == "candidate":
        enter_candidate()
    else:
        st.session_state["company"] = u["companies"][0]
        go("e_overview")


def signin_cb() -> None:
    db, ss = get_db(), st.session_state
    email = ss.get("si_email", "").strip().lower()
    u = db["users"].get(email)
    if not u or hash_pw(ss.get("si_pw", ""), u["salt"]) != u["pw"]:
        flash("That email and password combination was not recognised.", "err")
        return
    ss["si_pw"] = ""
    ss["user"] = email
    if not u["onboarded"]:
        go("onboarding")
    elif u["role"] == "candidate":
        enter_candidate()
    else:
        ss["company"] = u["companies"][0] if u["companies"] else None
        go("e_overview")


def signup_cb() -> None:
    db, ss = get_db(), st.session_state
    name = ss.get("su_name", "").strip()
    email = ss.get("su_email", "").strip().lower()
    pw, pw2 = ss.get("su_pw", ""), ss.get("su_pw2", "")
    errors = []
    if len(name) < 2:
        errors.append("Enter your full name.")
    if "@" not in email or "." not in email.split("@")[-1]:
        errors.append("Enter a valid email address.")
    elif email in db["users"]:
        errors.append("An account with that email already exists.")
    if len(pw) < 8:
        errors.append("Password must be at least 8 characters.")
    elif pw != pw2:
        errors.append("Passwords do not match.")
    if errors:
        flash(" ".join(errors), "err")
        return
    role = "candidate" if ss.get("su_role") == "I'm looking for work" else "employer"
    salt = secrets.token_hex(8)
    u = {"email": email, "role": role, "name": name, "salt": salt, "pw": hash_pw(pw, salt),
         "onboarded": False, "created": utcnow()}
    if role == "candidate":
        u.update(location="", field="", summary="", skills=[], projects=[],
                 prefs={"categories": [], "employment": [], "salary_min": 0, "salary_max": 0,
                        "availability": "Immediately", "portfolio": ""})
    else:
        u.update(title="", companies=[])
    db["users"][email] = u
    ss["su_pw"], ss["su_pw2"] = "", ""
    ss["user"] = email
    go("onboarding")


def onboarding_candidate_cb() -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    loc = ss.get("ob_location", "").strip()
    if not loc:
        flash("Location is required so we can show relevant roles.", "err")
        return
    smin, smax = int(ss.get("ob_sal_min", 0)), int(ss.get("ob_sal_max", 0))
    if smax and smin > smax:
        flash("Minimum salary cannot be higher than maximum salary.", "err")
        return
    u.update(location=loc, field=ss.get("ob_field", FIELDS[0]), onboarded=True,
             skills=[{"name": s, "label": "Self-declared"} for s in ss.get("ob_skills", [])])
    u["prefs"] = {"categories": ss.get("ob_categories", []), "employment": ss.get("ob_employment", []),
                  "salary_min": smin, "salary_max": smax, "availability": ss.get("ob_avail", "Immediately"),
                  "portfolio": ss.get("ob_portfolio", "").strip()}
    enter_candidate()
    flash("Your profile is ready. Optional details can be added any time under Profile.")


def onboarding_employer_cb() -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    name = ss.get("ob_co_name", "").strip()
    site = ss.get("ob_co_site", "").strip()
    bemail = ss.get("ob_co_email", "").strip()
    if not name or not site or "@" not in bemail:
        flash("Company name, website and a business email are required.", "err")
        return
    cid = new_id("co")
    db["companies"][cid] = {"id": cid, "name": name, "industry": ss.get("ob_co_industry", INDUSTRIES[0]),
                            "location": ss.get("ob_co_location", "").strip(), "size": ss.get("ob_co_size", SIZES[0]),
                            "website": site, "description": "", "verified": False, "verified_at": None,
                            "registration": ss.get("ob_co_reg", "").strip(), "business_email": bemail,
                            "decisions": 0, "on_time": 0, "members": [u["email"]]}
    u.update(title=ss.get("ob_title", "").strip() or "Hiring Manager", companies=[cid], onboarded=True)
    ss["company"] = cid
    go("e_overview")
    flash("Company created. Listings can be published once the company is verified (see Company Profile).")


def sign_out() -> None:
    ss = st.session_state
    for k in [k for k in ss.keys() if not k.startswith("_db")]:
        del ss[k]
    ss["page"] = "landing"


def reset_demo() -> None:
    ss = st.session_state
    try:
        store().reset()
    except Exception:
        flash("Could not reset demo data.", "err")
        return
    for k in list(ss.keys()):
        del ss[k]
    ss["page"] = "landing"
    flash("Demo data has been reset.")


def go_signup(role: str) -> None:
    st.session_state["su_role"] = "I'm looking for work" if role == "candidate" else "I'm looking to hire"
    go("signup")


# ──────────────────────────────────────────────────────────── callbacks: candidate
def apply_job(job_id: str, method: str) -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    if not u or u["role"] != "candidate":
        return
    job = db["jobs"][job_id]
    if existing_app(db, job_id, u["email"]):
        flash("You have already applied to this role.", "err")
        return
    comp = compatibility(db, job, u["email"])
    cname = company_name(db, job["company_id"])
    co_inbox = f"company:{job['company_id']}"
    if method == "proof_card":
        if comp["status"] != "READY_TO_APPLY" or not comp["cards"]:
            flash("Your current evidence does not meet this listing's published requirements.", "err")
            return
        ids = [c["id"] for c in comp["cards"]]
        card_id = ss.get(f"pick_{job_id}") if ss.get(f"pick_{job_id}") in ids else ids[0]
        app = make_application(db, job, u["email"], "proof_card", "UNDER_REVIEW", card_id)
        share, _ = create_share(db, card_id, job["company_id"], u["email"])
        app["share_id"] = share["id"]
        notify(db, u["email"], f"Applied: {job['title']}",
               f"You applied to {cname} with your Proof Card. No additional assessment is required.", kind="application", ref=app["id"])
        notify(db, co_inbox, f"New Proof Card application — {job['title']}",
               f"Candidate {app['alias']} applied with an accepted Proof Card.", kind="application", ref=app["id"])
        flash("Applied with your existing Proof Card. No additional assessment required.")
    elif method == "sprint":
        sprint = comp["sprint"]
        if comp["status"] != "SPRINT_REQUIRED" or not sprint:
            flash("This sprint is not open for enrolment.", "err")
            return
        app = make_application(db, job, u["email"], "sprint", "ASSESSMENT_PENDING")
        pid = new_id("part")
        db["participants"][pid] = {
            "id": pid, "sprint_id": sprint["id"], "application_id": app["id"], "candidate": u["email"],
            "alias": app["alias"], "status": "ENROLLED", "enrolled_at": utcnow(), "started_at": None,
            "expires_at": None, "curveball_at": None, "curveball_released_at": None, "demo": True,
            "draft_plan": "", "draft_expl": "", "draft_links": "", "saved_at": None, "original_snapshot": None,
            "final_plan": "", "explanation": "", "links": "", "files": [], "submitted_at": None, "hash": None,
            "receipt_id": None}
        notify(db, u["email"], f"Enrolled: {job['title']} sprint",
               f"Your seat is reserved. The {money(sprint['stipend'])} stipend is guaranteed for an eligible submission.", kind="sprint", ref=pid)
        go("c_sprint", participant_id=pid)
        flash("Seat reserved. Read the brief, then start when you are ready.")
    else:
        if comp["status"] != "READY_TO_APPLY":
            flash("This listing has requirements you have not met yet.", "err")
            return
        app = make_application(db, job, u["email"], "direct", "UNDER_REVIEW")
        notify(db, u["email"], f"Applied: {job['title']}", f"Your application to {cname} was received.", kind="application", ref=app["id"])
        notify(db, co_inbox, f"New application — {job['title']}", f"Candidate {app['alias']} applied.", kind="application", ref=app["id"])
        flash("Application sent.")


def withdraw_app(app_id: str) -> None:
    db = get_db()
    u = current_user(db)
    app = db["applications"].get(app_id)
    if not app or app["candidate"] != u["email"] or app["status"] not in ACTIVE_APP:
        return
    app["status"] = "WITHDRAWN"
    for table, status in [('reveals', 'PENDING'), ('interviews', 'INVITED')]:
        if db[table].get(app_id, {}).get('status') == status:
            db[table][app_id]['status'] = 'CANCELLED'
    for p in db["participants"].values():
        if p["application_id"] == app_id and p["status"] in ("ENROLLED", "STARTED"):
            p["status"] = "WITHDRAWN"
    flash("Application withdrawn. Any evidence and eligible stipends you have already earned are unaffected.")


def start_sprint(pid: str) -> None:
    db = get_db()
    u = current_user(db)
    p = db["participants"].get(pid)
    if not p or p["candidate"] != u["email"] or p["status"] != "ENROLLED":
        return
    a = db["assessments"][db["sprints"][p["sprint_id"]]["assessment_id"]]
    demo = bool(st.session_state.get(f"demo_{pid}", True))
    scale = DEMO_SECONDS_PER_MINUTE if demo else 60
    now = utcnow()
    p.update(status="STARTED", started_at=now, demo=demo,
             expires_at=now + timedelta(seconds=a["duration_min"] * scale),
             curveball_at=now + timedelta(seconds=a["curveball_offset_min"] * scale))
    flash("Sprint started. The clock is kept on the server; refreshing the page will not reset it.")


def save_draft_cb(pid: str) -> None:
    db = get_db()
    p = db["participants"].get(pid)
    if p and p["status"] == "STARTED":
        sync_draft(p)
        p["saved_at"] = utcnow()
        flash("Draft saved.")


def release_now_cb(pid: str) -> None:
    db = get_db()
    p = db["participants"].get(pid)
    if not p or p["status"] != "STARTED" or not p.get("demo"):
        return
    sync_draft(p)
    now = utcnow()
    p["curveball_at"] = now
    release_curveball(p, now)
    flash("Curveball released. Your original plan was saved before the change was shown.")


def submit_cb(pid: str) -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    p = db["participants"].get(pid)
    if not p or p["candidate"] != u["email"] or p["status"] != "STARTED":
        return
    sync_draft(p)
    tick(db, p)
    if p["status"] != "STARTED":
        flash("The sprint window has closed.", "err")
        return
    if not p.get("curveball_released_at"):
        flash("The Curveball has not been released yet. Every participant receives it before submitting.", "err")
        return
    if len((p.get("draft_plan") or "").strip()) < 20:
        flash("Your plan is too short to submit. Add your revised schedule first.", "err")
        return
    if not ss.get(f"confirm_{pid}"):
        flash("Tick the confirmation box to submit your final work.", "err")
        return
    now = utcnow()
    sprint = db["sprints"][p["sprint_id"]]
    job = db["jobs"][sprint["job_id"]]
    p.update(status="SUBMITTED", submitted_at=now, final_plan=p["draft_plan"].strip(),
             explanation=(p.get("draft_expl") or "").strip(), links=(p.get("draft_links") or "").strip(),
             receipt_id="RC-" + uuid.uuid4().hex[:8].upper())
    p["hash"] = sha256("|".join([p["final_plan"], p["explanation"], p["links"]] + [f["hash"] for f in p["files"]]))
    app = db["applications"][p["application_id"]]
    if app["status"] == "ASSESSMENT_PENDING":
        app["status"] = "UNDER_REVIEW"
    if not any(x["participant_id"] == pid for x in db["payments"].values()):
        pay_id = "PAY-" + uuid.uuid4().hex[:8].upper()
        a = db["assessments"][sprint["assessment_id"]]
        db["payments"][pay_id] = {"id": pay_id, "candidate": p["candidate"], "participant_id": pid,
                                  "sprint_id": sprint["id"], "company_id": sprint["company_id"],
                                  "amount": sprint["stipend"], "currency": sprint["currency"],
                                  "status": "Authorized", "simulated": True, "created": now, "paid_at": None,
                                  "description": f"{a['title']} {a['version']} stipend"}
    notify(db, p["candidate"], "Submission received",
           f"Receipt {p['receipt_id']}. Your {money(sprint['stipend'])} stipend is authorised and is released "
           f"after review or by {fmt_d(job['decision_deadline'])}, whichever comes first.", kind="sprint", ref=pid)
    notify(db, f"company:{sprint['company_id']}", f"New submission — {job['title']}",
           f"Candidate {p['alias']} submitted. It is ready for blind review.", kind="submission", ref=app["id"])
    flash("Work submitted. Your receipt is below.")


def remove_file_cb(pid: str, idx: int) -> None:
    db = get_db()
    p = db["participants"].get(pid)
    if p and p["status"] == "STARTED" and 0 <= idx < len(p["files"]):
        p["files"].pop(idx)


def share_card_cb(card_id: str) -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    card = db["proof_cards"].get(card_id)
    cid = ss.get(f"share_to_{card_id}")
    if not card or card["candidate"] != u["email"] or cid not in db["companies"]:
        return
    _, token = create_share(db, card_id, cid, u["email"], days=int(ss.get(f"share_days_{card_id}", 30)))
    flash(f"Shared with {company_name(db, cid)}. Verification code (shown once): {token}")


def revoke_share_cb(share_id: str) -> None:
    db = get_db()
    u = current_user(db)
    sh = db["shares"].get(share_id)
    if sh and sh["created_by"] == u["email"] and not sh["revoked_at"]:
        sh["revoked_at"] = utcnow()
        flash("Access revoked. The recipient can no longer open this evidence.")


def correction_cb(card_id: str) -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    text = ss.get(f"corr_{card_id}", "").strip()
    if len(text) < 10:
        flash("Describe the correction in a sentence or two.", "err")
        return
    db["corrections"].append({"id": new_id("corr"), "proof_card_id": card_id, "requested_by": u["email"],
                              "description": text, "status": "Open", "created": utcnow()})
    ss[f"corr_{card_id}"] = ""
    flash("Correction request sent to the reviewer.")


def answer_reveal(app_id: str, accept: bool) -> None:
    db = get_db()
    u = current_user(db)
    app, rv = db["applications"].get(app_id), db["reveals"].get(app_id)
    if (not u or not app or not rv or app['candidate'] != u['email']
            or app['status'] != 'REVEAL_PENDING' or rv['status'] != 'PENDING'):
        return
    mark_request(db, u, 'reveal', app_id)
    job = db["jobs"][app["job_id"]]
    now = utcnow()
    if accept:
        rv.update(candidate_consent_at=now, revealed_at=now, status="REVEALED")
        app["status"] = "REVEALED"
        notify(db, f"company:{job['company_id']}", f"Reveal accepted — Candidate {app['alias']}",
               f"{u['name']} agreed to reveal their identity for {job['title']}.", kind="response", ref=app_id)
        flash("You can now message the hiring team and receive interview invitations.")
    else:
        rv.update(declined_at=now, status="DECLINED")
        app["status"] = "SHORTLISTED"
        notify(db, f"company:{job['company_id']}", f"Reveal declined — Candidate {app['alias']}",
               f"Candidate {app['alias']} declined to reveal their identity for {job['title']}.", kind="response", ref=app_id)
        flash("Reveal declined. Your identity stays private.")


def answer_interview(app_id: str, accept: bool) -> None:
    db = get_db()
    u = current_user(db)
    app, iv = db["applications"].get(app_id), db["interviews"].get(app_id)
    if (not u or not app or not iv or app['candidate'] != u['email']
            or app['status'] != 'INTERVIEW' or iv['status'] != 'INVITED'):
        return
    mark_request(db, u, 'interview', app_id)
    job = db["jobs"][app["job_id"]]
    iv["status"] = "ACCEPTED" if accept else "DECLINED"
    iv["answered_at"] = utcnow()
    notify(db, f"company:{job['company_id']}",
           f"Interview {'accepted' if accept else 'declined'} — {u['name']}",
           f"{u['name']} {'accepted' if accept else 'declined'} the interview for {job['title']}.", kind="response", ref=app_id)
    flash("Interview confirmed." if accept else "Interview declined.")


def save_profile_cb() -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    name = ss.get("pf_name", "").strip()
    if len(name) < 2:
        flash("Name cannot be empty.", "err")
        return
    smin, smax = int(ss.get("pf_sal_min", 0)), int(ss.get("pf_sal_max", 0))
    if smax and smin > smax:
        flash("Minimum salary cannot be higher than maximum salary.", "err")
        return
    u.update(name=name, location=ss.get("pf_location", "").strip(), field=ss.get("pf_field", FIELDS[0]),
             summary=ss.get("pf_summary", "").strip())
    u["prefs"].update(employment=ss.get("pf_employment", []), salary_min=smin, salary_max=smax,
                      availability=ss.get("pf_avail", "Immediately"), portfolio=ss.get("pf_portfolio", "").strip(),
                      categories=ss.get("pf_categories", []))
    flash("Profile saved.")


def add_skill_cb() -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    name = ss.get("pf_new_skill", "").strip()
    if not name:
        return
    if any(s["name"].lower() == name.lower() for s in u["skills"]):
        flash("That skill is already on your profile.", "err")
        return
    u["skills"].append({"name": name, "label": "Self-declared"})
    ss["pf_new_skill"] = ""
    flash(f"Added {name} as a self-declared skill.")


def remove_skill_cb(idx: int) -> None:
    db = get_db()
    u = current_user(db)
    if 0 <= idx < len(u["skills"]) and u["skills"][idx]["label"] == "Self-declared":
        u["skills"].pop(idx)


def add_project_cb() -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    title = ss.get("pj_title", "").strip()
    url = ss.get("pj_url", "").strip()
    if len(title) < 3:
        flash("Give the project a title.", "err")
        return
    if url and not url.startswith(("http://", "https://")):
        flash("Links must start with http:// or https://", "err")
        return
    u["projects"].append({"id": new_id("pr"), "title": title, "type": ss.get("pj_type", "Other"), "url": url,
                          "contribution": ss.get("pj_contrib", "").strip(),
                          "label": "Source-linked" if url else "Self-declared"})
    for k in ("pj_title", "pj_url", "pj_contrib"):
        ss[k] = ""
    flash("Project added.")


def remove_project_cb(pid: str) -> None:
    db = get_db()
    u = current_user(db)
    u["projects"] = [p for p in u["projects"] if p["id"] != pid]


def upload_cert_cb(cert_id: str) -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    ref = ss.get(f"cert_ref_{cert_id}", "").strip()
    if len(ref) < 3:
        flash("Enter the credential or certificate number shown on your document.", "err")
        return
    if any(c["candidate"] == u["email"] and c["cert_id"] == cert_id for c in db["cand_certs"]):
        flash("You have already submitted this certification.", "err")
        return
    issued = ss.get(f"cert_issued_{cert_id}", date.today())
    db["cand_certs"].append({"id": new_id("cc"), "candidate": u["email"], "cert_id": cert_id, "reference": ref,
                             "status": "Pending verification", "issued": issued, "submitted": utcnow()})
    ss[f"cert_ref_{cert_id}"] = ""
    flash("Submitted for verification. It will count toward requirements once verified.")


def simulate_cert_verify_cb(cc_id: str) -> None:
    db = get_db()
    for c in db["cand_certs"]:
        if c["id"] == cc_id and c["status"] != "Verified":
            c["status"], c["verified_at"] = "Verified", utcnow()
            flash("Marked as issuer-verified (demo simulation).")


# ──────────────────────────────────────────────────────────── callbacks: employer
def _owns(db, u, company_id) -> bool:
    return (bool(u) and u['role'] == 'employer' and company_id in u.get('companies', [])
            and company_id == st.session_state.get('company')
            and u['email'] in db['companies'].get(company_id, {}).get('members', []))


def pick_company_cb() -> None:
    st.session_state['company'] = st.session_state.get('company_pick')
    st.session_state.update(thread=None, dock_open=False, show_safety=False, me=False, f_q='')


def finalize_eval_cb(pid: str) -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    p = db["participants"].get(pid)
    if not p or p["status"] != "SUBMITTED":
        return
    sprint = db["sprints"][p["sprint_id"]]
    if not _owns(db, u, sprint["company_id"]) or db["evaluations"].get(pid, {}).get("finalized"):
        return
    a = db["assessments"][sprint["assessment_id"]]
    feedback = ss.get(f"fb_{pid}", "").strip()
    if len(feedback) < 15:
        flash("Write a sentence or two of constructive feedback before finalising.", "err")
        return
    scores = [int(ss.get(f"score_{pid}_{i}", 3)) for i in range(len(a["rubric"]))]
    now = utcnow()
    total = weighted_score(a["rubric"], scores)
    db["evaluations"][pid] = {"participant_id": pid, "reviewer": u["email"], "scores": scores,
                              "feedback": feedback, "total": total, "finalized": True, "completed_at": now}
    company = db["companies"][sprint["company_id"]]
    card_id = "PC-" + uuid.uuid4().hex[:10].upper()
    db["proof_cards"][card_id] = {
        "id": card_id, "candidate": p["candidate"], "assessment_id": a["id"], "participant_id": pid,
        "title": a["card_title"], "assessment": f"{a['title']} {a['version']}", "skills": list(a["skills"]),
        "evidence_summary": f"Completed the {a['title']} including a revision after the Curveball. Reviewer: {feedback}",
        "approved_evidence": {"plan": p["final_plan"], "explanation": p["explanation"]},
        "rubric": [{"name": c["name"], "weight": c["weight"], "score": scores[i]} for i, c in enumerate(a["rubric"])],
        "total": total, "reviewer": "Verified employer" if company["verified"] else "Employer (verification pending)",
        "verification_status": "Verified" if company["verified"] else "Reviewed",
        "issued_at": now, "expires_at": now + timedelta(days=730), "revoked_at": None,
    }
    cand = db["users"].get(p["candidate"])
    if cand:
        have = {s["name"]: s for s in cand["skills"]}
        for s in a["skills"]:
            if s in have:
                have[s]["label"] = "Assessment-verified"
            else:
                cand["skills"].append({"name": s, "label": "Assessment-verified"})
    for pay in db["payments"].values():
        if pay["participant_id"] == pid and pay["status"] == "Authorized":
            pay["status"], pay["paid_at"] = "Paid", now
    notify(db, p["candidate"], "Your Proof Card is ready",
           f"Your {a['title']} submission was reviewed. A {a['card_title']} Proof Card has been added to your "
           f"Evidence Vault and your stipend has been released. Reviewer feedback: {feedback}", kind="proof", ref=card_id)
    flash(f"Evaluation finalised for Candidate {p['alias']}. Proof Card issued and stipend released.")


def decide_cb(app_id: str, decision: str) -> None:
    db = get_db()
    u = current_user(db)
    app = db["applications"].get(app_id)
    if not app or decision not in ("SHORTLISTED", "NOT_SELECTED") or app["status"] not in ("UNDER_REVIEW", "APPLIED"):
        return
    job = db["jobs"][app["job_id"]]
    if not _owns(db, u, job["company_id"]):
        return
    app["status"], app["decision_at"] = decision, utcnow()
    c = db["companies"][job["company_id"]]
    c["decisions"] += 1
    if date.today() <= job["decision_deadline"]:
        c["on_time"] += 1
    if decision == "SHORTLISTED":
        notify(db, app["candidate"], f"Shortlisted: {job['title']}",
               f"{c['name']} shortlisted your work. They may ask to reveal identities next.", kind="application", ref=app_id)
        flash(f"Candidate {app['alias']} shortlisted.")
    else:
        notify(db, app["candidate"], f"Update: {job['title']}",
               f"{c['name']} did not select you for this role. Your stipend and any Proof Card you earned are "
               f"unaffected, and other employers never see this outcome.", kind="application", ref=app_id)
        flash(f"Candidate {app['alias']} marked as not selected. They keep their evidence and stipend.")


def request_reveal_cb(app_id: str) -> None:
    db = get_db()
    u = current_user(db)
    app = db["applications"].get(app_id)
    if not app or app["status"] != "SHORTLISTED":
        return
    job = db["jobs"][app["job_id"]]
    if not _owns(db, u, job["company_id"]):
        return
    now = utcnow()
    db["reveals"][app_id] = {"application_id": app_id, "employer_consent_at": now, "candidate_consent_at": None,
                             "declined_at": None, "revealed_at": None, "status": "PENDING"}
    app["status"] = "REVEAL_PENDING"
    cname = company_name(db, job["company_id"])
    if app["candidate"].startswith("seed:"):
        db["reveals"][app_id].update(candidate_consent_at=now, revealed_at=now, status="REVEALED")
        app["status"] = "REVEALED"
        flash("Seeded demo candidate accepted automatically. Identities revealed.")
        return
    notify(db, app["candidate"], f"Reveal request: {job['title']}",
           f"{cname} would like to share identities for messaging and interviews. Nothing is shared "
           f"unless you accept.", kind="reveal", ref=app_id, sender=cname)
    flash("Reveal requested. The candidate decides whether to share their identity.")


def invite_cb(app_id: str) -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    app = db["applications"].get(app_id)
    if not app or app["status"] != "REVEALED" or not identity(db, app):
        return
    job = db["jobs"][app["job_id"]]
    if not _owns(db, u, job["company_id"]):
        return
    d = ss.get(f"iv_date_{app_id}", date.today() + timedelta(days=3))
    t = ss.get(f"iv_time_{app_id}", time(10, 0))
    if d < date.today():
        flash("Choose a date in the future.", "err")
        return
    fmt = ss.get(f"iv_fmt_{app_id}", "Video call")
    note = ss.get(f"iv_note_{app_id}", "").strip()
    when = datetime.combine(d, t).strftime("%A %b %d at %H:%M")
    db["interviews"][app_id] = {"application_id": app_id, "date": d, "time": t.strftime("%H:%M"), "format": fmt,
                                "note": note, "status": "INVITED", "sent_at": utcnow()}
    app["status"] = "INTERVIEW"
    cname = company_name(db, job["company_id"])
    if app["candidate"].startswith("seed:"):
        db["interviews"][app_id]["status"] = "ACCEPTED"
    else:
        notify(db, app["candidate"], f"Interview invitation: {job['title']}",
               f"{cname} invites you to a {fmt.lower()} on {when}. {note}".strip(),
               kind="interview", ref=app_id, sender=cname)
    flash("Interview invitation sent.")


def offer_cb(app_id: str, status: str) -> None:
    db = get_db()
    u = current_user(db)
    app = db["applications"].get(app_id)
    if not app:
        return
    job = db["jobs"][app["job_id"]]
    if not _owns(db, u, job["company_id"]):
        return
    if (status == "OFFERED" and app["status"] == "INTERVIEW") or (status == "HIRED" and app["status"] == "OFFERED"):
        app["status"] = status
        word = "extended you an offer" if status == "OFFERED" else "confirmed your hire"
        notify(db, app["candidate"], f"{STATUS_LABEL[status]}: {job['title']}",
               f"{company_name(db, job['company_id'])} {word} for {job['title']}.", kind="application", ref=app_id)
        flash(f"Status updated: {STATUS_LABEL[status]}.")


def job_close_cb(job_id: str) -> None:
    db = get_db()
    job = db["jobs"].get(job_id)
    if job and _owns(db, current_user(db), job["company_id"]):
        job["status"] = "Closed"
        flash("Listing closed and removed from search.")


def job_renew_cb(job_id: str) -> None:
    db = get_db()
    job = db["jobs"].get(job_id)
    if job and _owns(db, current_user(db), job["company_id"]):
        job["expires_at"] = date.today() + timedelta(days=14)
        job["status"] = "Published"
        flash("Listing renewed for 14 days on the basis of recent hiring activity.")


def has_recent_activity(db, job) -> bool:
    cutoff = utcnow() - timedelta(days=14)
    for a in db["applications"].values():
        if a["job_id"] == job["id"] and a.get("decision_at") and a["decision_at"] >= cutoff:
            return True
    for pid, ev in db["evaluations"].items():
        p = db["participants"].get(pid)
        if p and db["sprints"][p["sprint_id"]]["job_id"] == job["id"] and ev["completed_at"] >= cutoff:
            return True
    return False


def fund_sprint_cb(sprint_id: str) -> None:
    db = get_db()
    s = db["sprints"].get(sprint_id)
    if s and _owns(db, current_user(db), s["company_id"]) and s["funding"] != "FUNDED":
        s["funding"], s["funded_at"] = "FUNDED", utcnow()
        flash("Sprint funded (simulated). Candidates can now enrol.")


def verify_company_cb() -> None:
    db = get_db()
    c = db["companies"].get(st.session_state.get("company"))
    if c and not c["verified"]:
        c["verified"], c["verified_at"] = True, utcnow()
        flash("Company marked as verified (demo simulation of an administrator review).")


def save_company_cb() -> None:
    db, ss = get_db(), st.session_state
    c = db["companies"].get(ss.get("company"))
    if not c or not _owns(db, current_user(db), c["id"]):
        return
    name = ss.get(f"cp_name_{c['id']}", "").strip()
    if len(name) < 2:
        flash("Company name cannot be empty.", "err")
        return
    c.update(name=name, website=ss.get(f"cp_site_{c['id']}", "").strip(),
             industry=ss.get(f"cp_ind_{c['id']}", c["industry"]), size=ss.get(f"cp_size_{c['id']}", c["size"]),
             location=ss.get(f"cp_loc_{c['id']}", "").strip(), description=ss.get(f"cp_desc_{c['id']}", "").strip())
    flash("Company profile saved.")


# job listing wizard
# Each step only owns the widgets it renders. Widgets on other steps are not on screen, so Streamlit may
# discard or reset their session values; the draft dict is the single source of truth between steps.
WIZ_STEPS = {
    1: ["jn_title", "jn_desc", "jn_resp", "jn_loc", "jn_mode", "jn_type", "jn_smin", "jn_smax", "jn_owner"],
    2: ["jn_req", "jn_pref", "jn_rcert", "jn_pcert", "jn_accept"],
    3: ["jn_sprint", "jn_tpl", "jn_seats", "jn_stipend", "jn_appdl", "jn_decdl", "jn_ai"],
    4: ["jn_confirm", "jn_fund"],
}
WIZ_KEYS = [k for keys in WIZ_STEPS.values() for k in keys]


def wizard_start(include_sprint: bool = False) -> None:
    ss = st.session_state
    for k in WIZ_KEYS:
        ss.pop(k, None)
    ss["job_draft"] = {"jn_sprint": include_sprint}
    ss["job_step"] = 1
    go("e_job_new")


def wizard_store(step: int) -> None:
    ss = st.session_state
    draft = ss.setdefault("job_draft", {})
    for k in WIZ_STEPS.get(step, []):
        if k in ss:
            draft[k] = ss[k]


def wizard_goto(step: int) -> None:
    ss = st.session_state
    draft = ss.setdefault("job_draft", {})
    for k in WIZ_STEPS[step]:
        if k in draft:
            ss[k] = draft[k]
        else:
            ss.pop(k, None)
    ss["job_step"] = step


def wizard_next() -> None:
    ss = st.session_state
    step = ss.get("job_step", 1)
    wizard_store(step)
    d = ss["job_draft"]
    errors = []
    if step == 1:
        if len(d.get("jn_title", "").strip()) < 3:
            errors.append("Add a job title.")
        if len(d.get("jn_desc", "").strip()) < 20:
            errors.append("Add a short description (20+ characters).")
        if not d.get("jn_loc", "").strip():
            errors.append("Add a location.")
        if int(d.get("jn_smin", 0)) <= 0 or int(d.get("jn_smax", 0)) < int(d.get("jn_smin", 0)):
            errors.append("A valid salary range is required on every listing.")
        if not d.get("jn_owner", "").strip():
            errors.append("Name the internal hiring owner.")
    elif step == 2:
        if not d.get("jn_req"):
            errors.append("Choose at least one required skill.")
    elif step == 3:
        appdl, decdl = d.get("jn_appdl"), d.get("jn_decdl")
        if not appdl or appdl <= date.today():
            errors.append("Application deadline must be in the future.")
        if not decdl or (appdl and decdl < appdl):
            errors.append("Decision deadline must be on or after the application deadline.")
        if appdl and appdl > date.today() + timedelta(days=14):
            errors.append("Listings expire after 14 days, so the application deadline must fall within 14 days.")
        if d.get("jn_sprint") and int(d.get("jn_stipend", 0)) <= 0:
            errors.append("Paid sprints need a stipend greater than zero.")
    if errors:
        flash(" ".join(errors), "err")
        return
    wizard_goto(min(4, step + 1))


def wizard_back() -> None:
    ss = st.session_state
    step = ss.get("job_step", 1)
    wizard_store(step)
    wizard_goto(max(1, step - 1))


def wizard_publish() -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    wizard_store(4)
    d = ss["job_draft"]
    c = db["companies"].get(ss.get("company"))
    if not c or not _owns(db, u, c["id"]):
        return
    if not c["verified"]:
        flash("Only verified employers can publish. Complete verification under Company Profile.", "err")
        return
    if not d.get("jn_confirm"):
        flash("Confirm the requirements and assessment criteria before publishing.", "err")
        return
    if d.get("jn_sprint") and not d.get("jn_fund"):
        flash("Paid sprints must be funded before they are published.", "err")
        return
    jid = new_id("job")
    accepted = list(d.get("jn_accept", []))
    sprint_id = None
    if d.get("jn_sprint"):
        tpl = d.get("jn_tpl") or "dispatch-v1"
        if tpl not in accepted:
            accepted.append(tpl)
        sprint_id = new_id("spr")
        db["sprints"][sprint_id] = {"id": sprint_id, "job_id": jid, "company_id": c["id"], "assessment_id": tpl,
                                    "stipend": int(d.get("jn_stipend", 100)), "currency": "CAD",
                                    "participant_limit": int(d.get("jn_seats", 5)), "funding": "FUNDED",
                                    "funded_at": utcnow(), "created": utcnow(), "ai_policy": d.get("jn_ai", "")}
    lines = [x.strip("-• ").strip() for x in d.get("jn_resp", "").splitlines() if x.strip()]
    db["jobs"][jid] = {
        "id": jid, "company_id": c["id"], "title": d["jn_title"].strip(), "location": d["jn_loc"].strip(),
        "work_mode": d.get("jn_mode", "Hybrid"), "employment_type": d.get("jn_type", "Full-time"),
        "salary_min": int(d["jn_smin"]), "salary_max": int(d["jn_smax"]), "currency": "CAD",
        "description": d["jn_desc"].strip(), "responsibilities": lines, "required_skills": list(d.get("jn_req", [])),
        "preferred_skills": list(d.get("jn_pref", [])), "required_certs": list(d.get("jn_rcert", [])),
        "preferred_certs": list(d.get("jn_pcert", [])), "accepted_assessments": accepted, "sprint_id": sprint_id,
        "application_deadline": d["jn_appdl"], "decision_deadline": d["jn_decdl"], "posted": date.today(),
        "expires_at": date.today() + timedelta(days=14), "status": "Published",
        "hiring_owner": d["jn_owner"].strip(), "blind": True}
    for k in WIZ_KEYS:
        ss.pop(k, None)
    ss["job_draft"], ss["job_step"] = {}, 1
    go("e_jobs")
    flash("Listing published. It appears in candidate search immediately and expires in 14 days.")


RUBRIC_ROWS = 5


def sprint_builder_cb() -> None:
    db, ss = get_db(), st.session_state
    u = current_user(db)
    c = db["companies"].get(ss.get("company"))
    if not c or not _owns(db, u, c["id"]):
        return
    title = ss.get("sb_title", "").strip()
    scenario = ss.get("sb_scenario", "").strip()
    curveball = ss.get("sb_curveball", "").strip()
    duration, trigger = int(ss.get("sb_duration", 120)), int(ss.get("sb_trigger", 60))
    rubric = []
    for i in range(RUBRIC_ROWS):
        name = ss.get(f"sb_rn_{i}", "").strip()
        weight = int(ss.get(f"sb_rw_{i}", 0))
        if name and weight > 0:
            rubric.append({"name": name, "weight": weight, "description": ""})
    errors = []
    if len(title) < 3:
        errors.append("Add a challenge title.")
    if len(scenario) < 30:
        errors.append("Describe the scenario (30+ characters).")
    if len(curveball) < 15:
        errors.append("Every sprint needs a Curveball.")
    if not 0 < trigger < duration:
        errors.append("The Curveball must trigger after the start and before the time limit.")
    if sum(r["weight"] for r in rubric) != 100:
        errors.append("Rubric weights must total exactly 100%.")
    if errors:
        flash(" ".join(errors), "err")
        return
    aid = "custom-" + uuid.uuid4().hex[:6]
    db["assessments"][aid] = {
        "id": aid, "title": title, "version": "v1", "industry": ss.get("sb_industry", INDUSTRIES[0]),
        "card_title": title, "scenario": scenario,
        "requirements": [x.strip() for x in ss.get("sb_deliverables", "").splitlines() if x.strip()],
        "resources": ([{"name": "resources.txt", "content": ss.get("sb_resources", ""), "mime": "text/plain"}]
                      if ss.get("sb_resources", "").strip() else []),
        "duration_min": duration, "curveball_offset_min": trigger, "curveball": curveball,
        "allowed_tools": ss.get("sb_tools", "").strip() or "Not specified",
        "ai_policy": ss.get("sb_ai", "").strip() or "Not specified", "rubric": rubric,
        "skills": [s.strip() for s in ss.get("sb_skills", "").split(",") if s.strip()] or [title],
        "created_by": c["id"], "locked_at": utcnow()}
    for k in [k for k in ss.keys() if k.startswith("sb_")]:
        del ss[k]
    flash(f"Template '{title} v1' saved and locked. Select it when you create a job listing with a paid sprint.")


# ──────────────────────────────────────────────────────────── shared components
def brand() -> None:
    md('<div class="co-brand">Carryover</div>')


PUBLIC = [("explore", "Explore jobs"), ("guide", "How it works"), ("verify", "Verify a card")]


def topbar() -> None:
    with st.container(key="mast", horizontal=True, vertical_alignment="center", gap=None):
        st.button("Carryover", key="nav_landing", on_click=go, args=("landing",))
        for slug, title in PUBLIC:
            st.button(title, key=f"nav_{slug}", on_click=go, args=(slug,))
        st.button("Sign in", key="nav_signin", on_click=go, args=("signin",))
        st.button("Get started", key="nav_signup", type="primary", on_click=go, args=("signup",))
        with st.popover("Menu", key="mobilemenu", on_change="rerun"):
            for slug, title in PUBLIC + [("signup", "Get started")]:
                st.button(title, key=f"mobile_{slug}", width="stretch", on_click=go, args=(slug,))


def sprint_offer(db, job):
    sprint = db["sprints"].get(job.get("sprint_id"))
    if sprint and sprint["funding"] == "FUNDED" and sprint_seats_left(db, sprint):
        return sprint
    return None


def public_card(db, job):
    firm = db["companies"][job["company_id"]]
    sprint = sprint_offer(db, job)
    note = "Proof Card accepted" if job["accepted_assessments"] else "Direct application"
    if sprint:
        note = f'${sprint["stipend"]:,} paid sprint'
    with st.container(key="listing_" + job["id"], border=True):
        md(job_heading(firm, job) + f'<div class="role-pay">{esc(salary(job))}</div>'
           f'<div class="role-note {"funded" if sprint else ""}">{esc(note)}</div>')
        st.button("View job", key="ex_" + job["id"], on_click=go, args=("opening",), kwargs={"job_id": job["id"]})


def listings(db, jobs):
    if not jobs:
        st.info("No open roles match right now.")
        return
    for start in range(0, len(jobs), 3):
        with st.container(key=f"grid_{start}"):
            for col, job in zip(st.columns(3), jobs[start:start + 3]):
                with col:
                    public_card(db, job)


def job_card(db, job, comp, prefix: str, email=None) -> None:
    with st.container(border=True, key=f"opportunity_{prefix}_{job['id']}"):
        md(job_heading(db["companies"][job["company_id"]], job) +
           f'<div class="role-pay">{esc(salary(job))}</div>')
        if comp:
            ok = comp["status"] in ("READY_TO_APPLY", "SPRINT_REQUIRED")
            details = list(comp["met"][:2])
            if comp["sprint"]:
                details.insert(0, f'{money(comp["sprint"]["stipend"])} stipend')
            md(label(LABELS[comp["status"]], ok) + ''.join(
                f'<div class="co-line">{esc(line)}</div>' for line in details + comp["missing"][:2]))
        md(f'<div class="co-small">Apply by {fmt_d(job["application_deadline"])} · Decision by '
           f'{fmt_d(job["decision_deadline"])}</div>')
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button("View opportunity", key=f"{prefix}_view_{job['id']}", on_click=go, args=("c_job",),
                      kwargs={"job_id": job["id"]})
            if email:
                bookmark(db["users"][email], job, prefix)
                applied = existing_app(db, job["id"], email)
                if applied:
                    md(label(STATUS_LABEL[applied["status"]]))
                else:
                    st.button("Apply", key=f"{prefix}_apply_{job['id']}", type="primary", on_click=go,
                              args=("c_job",), kwargs={"job_id": job["id"]})


def card_body(db, card) -> None:
    """Recipient-safe Proof Card. Never includes hiring outcomes."""
    chips = ''.join(f'<span>{esc(skill)}</span>' for skill in card["skills"])
    md(f'<article class="proof"><div class="proof-header"><b>Carryover</b>Proof Card'
       f'<span>{esc(card["verification_status"])}</span></div>'
       f'<div class="proof-title">{esc(card["title"])}</div><div class="proof-skills">{chips}</div>'
       f'<div class="proof-summary">{esc(card["evidence_summary"])}</div>'
       f'<div class="proof-record"><b>{esc(card["assessment"])}</b> · {esc(card["reviewer"])}<br>'
       f'Issued {fmt_d(card["issued_at"])} · Expires {fmt_d(card["expires_at"])}</div>'
       f'<div class="co-mono">{esc(card["id"])}</div></article>')


def rubric_table(rows, with_scores=False) -> str:
    head = "<tr><th>Criterion</th><th>Weight</th>" + ("<th>Score</th>" if with_scores else "<th>What reviewers look for</th>") + "</tr>"
    body = ""
    for r in rows:
        last = f"{r['score']} / 5" if with_scores else esc(r.get("description", ""))
        body += f"<tr><td>{esc(r['name'])}</td><td>{r['weight']}%</td><td>{last}</td></tr>"
    return f'<table class="co-table">{head}{body}</table>'


def card_summary_text(db, card) -> str:
    lines = ["CARRYOVER PROOF CARD", "=" * 40, f"Credential ID: {card['id']}", f"Title: {card['title']}",
             f"Assessment: {card['assessment']}", f"Status: {card['verification_status']}",
             f"Reviewer: {card['reviewer']}", f"Issued: {fmt_d(card['issued_at'])}",
             f"Expires: {fmt_d(card['expires_at'])}", "", "Skills demonstrated:"]
    lines += [f"  - {s}" for s in card["skills"]]
    lines += ["", "Rubric results:"] + [f"  - {r['name']} ({r['weight']}%): {r['score']}/5" for r in card["rubric"]]
    lines += ["", "Evidence summary:", card["evidence_summary"], "",
              "Verify with a share code at the Carryover 'Verify a Proof Card' page."]
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────── public pages
def demo_controls():
    with st.container(key="tryout", horizontal=True, vertical_alignment="center"):
        md('<div class="try-label"><b>Try the demo</b> &nbsp; Fictional companies and simulated payments.</div>')
        st.button("Demo candidate", key="demo_candidate", on_click=demo_login, args=("candidate@carryover.demo",))
        st.button("Demo employer", key="demo_employer", on_click=demo_login, args=("employer@carryover.demo",))


def page_landing(db) -> None:
    with st.container(key="cover", gap=None):
        md('<h1 class="co-hero">Good work<br>travels <em>further.</em></h1>'
           '<p class="co-lead">Get paid to show what you can do. Turn one hiring challenge into a verified '
           'Proof Card you can use on your next application.</p>')
        with st.container(key="actions", horizontal=True, gap="small"):
            st.button("Find work", key="hero_find", type="primary", on_click=go_signup, args=("candidate",))
            st.button("I’m hiring", key="hero_hire", on_click=go_signup, args=("employer",))
    with st.container(key="featured", horizontal=True, vertical_alignment="center"):
        md('<h2 class="section-title">Featured jobs</h2>')
        st.button("View all jobs", key="all_roles", on_click=go, args=("explore",))
    jobs = sorted(active_jobs(db), key=lambda j: (not sprint_offer(db, j), j["application_deadline"]))
    listings(db, jobs[:3])
    demo_controls()
    explainer(db)
    with st.container(key="endlinks", horizontal=True, vertical_alignment="center"):
        st.button("How it works", key="read_guide", on_click=go, args=("guide",))
        st.button("Verify a Proof Card", key="check_proof", on_click=go, args=("verify",))
        st.button("Explore jobs", key="cta_explore", on_click=go, args=("explore",))


def explainer(db):
    with st.container(key="story"):
        left, right = st.columns([1, 1.1], gap="large", vertical_alignment="center")
        with left:
            md('<h2 class="section-title">The work stays yours.</h2>'
               '<p class="co-sub">You shouldn’t have to start from scratch after every interview.</p>')
            steps = [("Pick a paid sprint", "Check the salary, deadline and stipend before you commit."),
                     ("Show how you work", "Solve a realistic problem. The employer scores your work without seeing your name."),
                     ("Keep your Proof Card", "Hired or not, you can reuse your reviewed work with employers who accept the same assessment.")]
            for i, (title, desc) in enumerate(steps, 1):
                md(f'<div class="step"><span>0{i}</span><div><b>{title}</b>{desc}</div></div>')
        with right:
            sample = {"id": "PC-SAMPLE0001", "title": "Logistics & Dispatch Planning", "verification_status": "Sample",
                      "skills": db["assessments"]["dispatch-v1"]["skills"],
                      "evidence_summary": "When a driver called in sick, the dispatcher rerouted eight deliveries, protected the cold shipment and notified customers before the delays.",
                      "assessment": "Dispatch Sprint v1", "reviewer": "Verified employer",
                      "issued_at": utcnow(), "expires_at": utcnow() + timedelta(days=730)}
            card_body(db, sample)


def page_guide(db):
    explainer(db)
    demo_controls()


    rule()
    md('<div class="co-eyebrow">The difference</div>')
    st.markdown("### Traditional hiring vs. Carryover")
    rows = [("After a rejection", "You start over.", "Your Proof Card comes with you."),
            ("Assessments", "Unpaid and repeated for every employer.", "Paid, standardised and reusable."),
            ("First impression", "Name, school and network.", "Your work, reviewed blind."),
            ("Job listings", "Can stay up long after hiring stops.", "Expire after 14 days without hiring activity."),
            ("Salary", "Often hidden.", "Published on every listing."),
            ("Feed", "Posts, likes and followers.", "None. Hiring only.")]
    md('<table class="co-table"><tr><th></th><th>Typical hiring platform</th><th>Carryover</th></tr>' +
       "".join(f"<tr><td><b>{a}</b></td><td>{b}</td><td>{c}</td></tr>" for a, b, c in rows) + "</table>")

    rule()
    a, b = st.columns(2, gap="large")
    with a:
        md('<div class="co-eyebrow">For candidates</div>')
        st.markdown("### Get paid to prove it")
        for x in ["Paid for every eligible sprint submission, hired or not.",
                  "One assessment can unlock several employers.",
                  "Your identity stays private until you agree to reveal it.",
                  "Clear reasons when you match a role — and when you don't."]:
            md(f'<div class="co-line">— {x}</div>')
    with b:
        md('<div class="co-eyebrow">For employers</div>')
        st.markdown("### Hire on evidence, not adjectives")
        for x in ["Compare real work side by side against a locked rubric.",
                  "Accept existing Proof Cards and skip repeat assessments.",
                  "Reduce bias with blind review and mutual reveal.",
                  "Publish once; reach candidates who already qualify."]:
            md(f'<div class="co-line">— {x}</div>')

    rule()
    md('<div class="co-eyebrow">Pricing</div>')
    st.markdown("### Candidates never pay to be considered")
    md('<p class="co-small">Proposed pilot pricing in CAD. Not billed in this prototype.</p>')
    plans = [("Candidate", "$0", ["Profile and applications", "Paid sprints", "Proof Cards", "Certification discovery"]),
             ("Individual Plus", "$6.99", ["Advanced job alerts", "Evidence organisation", "Application analytics", "Skill-gap guidance"]),
             ("Recruiter", "$19.99", ["Candidate sourcing", "Proof Card review", "Assessment management", "Pipeline tools"]),
             ("Enterprise Starter", "$39.99", ["Shared hiring workspace", "Team access", "Reusable templates", "Reporting"])]
    for col, (name, price, feats) in zip(st.columns(4, gap="large"), plans):
        with col:
            md(f'<div style="border-top:1px solid var(--rule);padding-top:.8rem;font-weight:600">{name}</div>'
               f'<div class="co-price">{price}<span class="co-small"> / month</span></div>' +
               "".join(f'<div class="co-line">{f}</div>' for f in feats))
    md('<p class="co-small" style="margin-top:1rem">Paid sprints: employers fund each candidate’s stipend up front, '
       'plus a hosting fee. Pilot example: five seats at $100 plus a $150 fee = $650 CAD.</p>')

    rule()
    md('<div class="co-eyebrow">Questions</div>')
    st.markdown("### Frequently asked")
    faqs = [("Do I get paid if I am not hired?", "Yes. Every participant who submits work meeting the published requirements receives the stipend, regardless of the hiring decision."),
            ("Can employers use my work for free?", "Sprints use fictional or sanitised scenarios. Employers receive your submission for evaluation only."),
            ("Who sees my identity?", "No employer sees your name, photo, school or history during review. Identities are revealed only when both sides agree."),
            ("Does Carryover detect AI-written work?", "No tool can do that reliably, and we do not claim to. We verify the source and review status of evidence, and the Curveball shows how you reason when the plan changes."),
            ("Will other employers see that I was rejected?", "Never. Proof Cards show what you accomplished, not how any application ended.")]
    for q, a_ in faqs:
        with st.expander(q):
            st.write(a_)

    rule()
    md('<div class="co-hero" style="font-size:2.4rem">On Carryover, the work comes with you.</div>')
    a, b, _ = st.columns([1.4, 1.3, 4])
    a.button("Create account", key="cta_signup", type="primary", on_click=go, args=("signup",))
    b.button("Explore Jobs", key="cta_explore", on_click=go, args=("explore",))


def page_explore(db) -> None:
    header("Explore jobs", "See the salary, hiring deadline and assessment before you apply.")
    with st.container(key="searchbar"):
        a, b, c = st.columns([3, 1.3, 1.5], vertical_alignment="center")
        query = a.text_input("Search jobs", placeholder="Role, company, city or skill", key="browse_q").strip().casefold()
        mode = b.selectbox("Work mode", ["All", *WORK_MODES], key="browse_mode")
        sprint_only = c.toggle("Paid sprints only", key="browse_paid")
    jobs = []
    for job in active_jobs(db):
        searchable = [job["title"], job["location"], company_name(db, job["company_id"]),
                      *job["required_skills"], *job["preferred_skills"]]
        if query not in ' '.join(searchable).casefold() or mode not in ("All", job["work_mode"]):
            continue
        if not sprint_only or sprint_offer(db, job):
            jobs.append(job)
    jobs.sort(key=lambda j: j["application_deadline"])
    md(f'<div class="co-small">{len(jobs)} open job{"s" if len(jobs) != 1 else ""} · Earliest deadline first</div>')
    listings(db, jobs)
    demo_controls()


def enter_candidate():
    """Resume the selected opening after sign-in, including first-time onboarding."""
    jid = st.session_state.pop("requested_job", None)
    if jid and any(j["id"] == jid for j in active_jobs(get_db())):
        go("c_job", job_id=jid)
    else:
        go("c_overview")


def page_opening(db):
    st.button("← All jobs", key="opening_back", on_click=go, args=("explore",))
    job = next((j for j in active_jobs(db) if j["id"] == st.session_state.get("job_id")), None)
    if not job:
        st.info("This job is no longer open.")
        return
    company = db["companies"][job["company_id"]]
    with st.container(key="opening"):
        left, right = st.columns([1.6, 1], gap="large")
        with left:
            md(job_heading(company, job))
            st.write(job["description"])
            if job["responsibilities"]:
                st.markdown("#### Responsibilities")
                md('<ul>' + ''.join(f'<li>{esc(r)}</li>' for r in job["responsibilities"]) + '</ul>')
            requirements = job["required_skills"] + [db["certifications"][c]["name"] for c in job["required_certs"]]
            if requirements:
                st.markdown("#### Required skills and credentials")
                md('<div class="co-meta">' + esc(', '.join(requirements)) + '</div>')
            sprint = sprint_offer(db, job)
            if sprint:
                assessment = db["assessments"][sprint["assessment_id"]]
                st.markdown("#### Paid sprint")
                st.write(assessment["scenario"])
                md(f'<b>{esc(money(sprint["stipend"]))}</b> · {assessment["duration_min"]} minutes · '
                   f'{sprint_seats_left(db, sprint)} seats left')
                md(rubric_table(assessment["rubric"]))
            if job["accepted_assessments"]:
                names = [db["assessments"][a]["title"] for a in job["accepted_assessments"]]
                md(f'<div class="co-meta">Accepts Proof Cards for: {esc(", ".join(names))}</div>')
        with right, st.container(border=True):
            md(f'<div class="co-title">{esc(salary(job))}</div><div class="co-meta">'
               f'Apply by {fmt_d(job["application_deadline"])}<br>Decision by {fmt_d(job["decision_deadline"])}</div>')
            st.button("Sign in to apply", key="apply_public", type="primary", width="stretch", on_click=go,
                      args=("signin",), kwargs={"requested_job": job["id"]})
            md(f'<div class="co-small">{esc(employer_badge(company))}<br>{esc(response_history(company))}</div>')


def page_signin(db) -> None:
    left, right = st.columns([1, 1], gap="large")
    with left:
        header("Sign in", eyebrow="Welcome back")
        st.text_input("Email", key="si_email")
        st.text_input("Password", type="password", key="si_pw")
        with st.container(horizontal=True):
            st.button("Sign in", key="si_submit", type="primary", on_click=signin_cb)
            st.button("Create an account", key="si_to_signup", on_click=go, args=("signup",))
    with right, st.container(key="account"):
        md('<div class="co-eyebrow">Demo accounts</div>')
        st.markdown("### Try both sides")
        md('<p class="co-muted">Explore the full hiring process with sample accounts. All companies and payments are fictional.</p>')


        st.button("Continue as demo candidate", key="si_demo_candidate", on_click=demo_login,
                  args=("candidate@carryover.demo",))
        st.button("Continue as demo employer", key="si_demo_employer", on_click=demo_login,
                  args=("employer@carryover.demo",))


def page_signup(db) -> None:
    left, right = st.columns([1, 1], gap="large")
    with left:
        header("Create your account", "About a minute. Optional details can be added later.", eyebrow="Sign up")
        st.selectbox("What brings you to Carryover?", ["I'm looking for work", "I'm looking to hire"], key="su_role")
        st.text_input("Full name", key="su_name")
        st.text_input("Email", key="su_email")
        st.text_input("Password", type="password", key="su_pw", help="At least 8 characters.")
        st.text_input("Confirm password", type="password", key="su_pw2")
        with st.container(horizontal=True):
            st.button("Create account", key="su_submit", type="primary", on_click=signup_cb)
            st.button("I already have an account", key="su_to_signin", on_click=go, args=("signin",))
    with right, st.container(key="account"):
        md('<div class="co-eyebrow">What you agree to</div>')
        for x in ["No public feed, followers or likes.", "Candidates are never charged to apply or to sit a sprint.",
                  "Your evidence is shared only when you choose.", "This prototype stores data on this computer only."]:
            md(f'<div class="co-line">— {x}</div>')


def page_verify(db) -> None:
    header("Verify a Proof Card", "Enter the verification code a candidate shared with you.", eyebrow="Verification")
    col, _ = st.columns([2, 3])
    code = col.text_input("Verification code", key="vf_code")
    if not code:
        return
    share = next((s for s in db["shares"].values() if s["token_hash"] == sha256(code.strip())), None)
    if not share_active(share):
        st.error("This code is not valid, has expired, or access was revoked by the candidate.")
        return
    card = db["proof_cards"].get(share["proof_card_id"])
    if not card or card.get("revoked_at"):
        st.error("This Proof Card is no longer active.")
        return
    md(label(f"Valid · shared with {company_name(db, share['company_id'])} · access until {fmt_d(share['expires_at'])}"))
    with st.container(border=True):
        card_body(db, card)
    md(rubric_table(card["rubric"], with_scores=True))


def page_onboarding(db, u) -> None:
    brand()
    md('<div style="height:1.2rem"></div>')
    if u["role"] == "candidate":
        header(f"Welcome, {u['name'].split()[0]}", "A few details so we can show roles that fit. Everything except "
               "location can be changed later.", eyebrow="Step 2 of 2 · Candidate profile")
        a, b = st.columns(2, gap="large")
        with a:
            st.text_input("Location", key="ob_location", placeholder="City, province")
            st.selectbox("Professional field", FIELDS, key="ob_field")
            st.multiselect("Skills", SKILL_CATALOG, key="ob_skills")
            st.multiselect("Preferred job categories", CATEGORIES, key="ob_categories")
        with b:
            st.multiselect("Employment type", EMPLOYMENT, key="ob_employment")
            c1, c2 = st.columns(2)
            c1.number_input("Salary expectation — min (CAD)", min_value=0, step=5000, key="ob_sal_min")
            c2.number_input("Salary expectation — max (CAD)", min_value=0, step=5000, key="ob_sal_max")
            st.selectbox("Availability", ["Immediately", "Two weeks", "One month", "More than a month"], key="ob_avail")
            st.text_input("Portfolio link (optional)", key="ob_portfolio")
        st.button("Finish setup", key="ob_finish", type="primary", on_click=onboarding_candidate_cb)
    else:
        header("Set up your company", "Listings are published only by verified employers.",
               eyebrow="Step 2 of 2 · Employer profile")
        if "ob_co_email" not in st.session_state:
            st.session_state["ob_co_email"] = u["email"]
        a, b = st.columns(2, gap="large")
        with a:
            st.text_input("Company name", key="ob_co_name")
            st.text_input("Company website", key="ob_co_site")
            st.text_input("Business email", key="ob_co_email")
            st.text_input("Company location", key="ob_co_location")
        with b:
            st.selectbox("Industry", INDUSTRIES, key="ob_co_industry")
            st.selectbox("Company size", SIZES, key="ob_co_size")
            st.text_input("Your title", key="ob_title", placeholder="e.g. Hiring Manager")
            st.text_input("Business registration number (for verification)", key="ob_co_reg")
        st.button("Finish setup", key="ob_finish", type="primary", on_click=onboarding_employer_cb)


# ──────────────────────────────────────────────────────────── candidate pages
def shortcut(text, key, icon, dest, **kwargs):
    st.button(text, key=key, icon=f':material/{icon}:', width='stretch', on_click=go, args=(dest,), kwargs=kwargs)


def profile_pane(u, co=None):
    initials = ''.join(part[0] for part in u['name'].split()[:2]).upper()
    portrait = '' if u['email'] in PORTRAITS else esc(initials)
    subtitle = u.get('title') if co else u.get('field')
    location = co['name'] if co else u.get('location')
    with st.container(key='profilecard', gap=None):
        st.html(f'<div class="cover-print"></div><div class="person"><div class="portrait">{portrait}</div>'
                f'<div class="person-name">{esc(u["name"])}</div><div>{esc(subtitle)}</div>'
                f'<div class="person-place">{esc(location)}</div></div>')
        st.button('Company profile' if co else 'View profile', key='myprofile', icon=':material/arrow_forward:',
                  icon_position='right', on_click=go, args=('e_company' if co else 'c_profile',))


def welcome(u, company=False):
    first = (u['name'].split() or ['there'])[0]
    if len(first) > 12:
        first = 'back'
    with st.container(key='welcome', gap=None):
        greeting = 'Welcome' if first == 'back' else 'Welcome back,'
        st.html(f'<div class="today">{date.today():%A, %b %d}</div>'
                f'<h1 class="greeting">{greeting}<br><em>{esc(first)}.</em></h1>')
        if company:
            st.button('Create job listing', key='eo_create', type='primary', icon=':material/add:',
                      on_click=wizard_start, args=(False,))
        else:
            st.button('Browse paid sprints', key='browse_sprints', type='primary', icon=':material/arrow_forward:',
                      icon_position='right', on_click=go, args=('c_opps',),
                      kwargs={'f_match': LABELS['SPRINT_REQUIRED'], 'opp_page': 0, 'f_q': ''})


def toggle_saved(jid):
    db = get_db()
    u = current_user(db)
    if not u or u['role'] != 'candidate' or jid not in db['jobs']:
        return
    saved = u.setdefault('saved_jobs', [])
    if jid in saved:
        saved.remove(jid)
    else:
        saved.append(jid)


def bookmark(u, job, prefix, small=False):
    jid = job['id']
    saved = jid in u.get('saved_jobs', [])
    text = 'Remove from saved jobs' if saved else 'Save job'
    st.button(text, key=f'pin_{prefix}_{jid}', help=(text + ': ' + job['title']) if small else None,
              icon=':material/bookmark_added:' if saved else ':material/bookmark_border:',
              on_click=toggle_saved, args=(jid,))


def feed_job(db, u, job, comp, prefix='ov'):
    co = db['companies'][job['company_id']]
    jid = job['id']
    where = ' &nbsp;·&nbsp; '.join(esc(job[x]) for x in ('location', 'work_mode', 'employment_type'))
    sprint = comp['sprint']
    note = LABELS[comp['status']]
    if comp['cards'] and comp['status'] == 'READY_TO_APPLY':
        note = 'Accepts your Proof Card'
    elif sprint and comp['status'] == 'SPRINT_REQUIRED':
        mins = db['assessments'][sprint['assessment_id']]['duration_min']
        note = f'${sprint["stipend"]:,} sprint · {mins / 60:g}h'
    with st.container(key=f'feedjob_{jid}', gap=None):
        with st.container(horizontal=True, wrap=False, gap='small', vertical_alignment='top'):
            md(f'<div class="job-stack">{company_mark(co)}<div><div class="job-co">{esc(co["name"])}'
                    f'{CHECK if co["verified"] else ""}</div><h3>{esc(job["title"])}</h3>'
                    f'<div class="job-loc">{where}</div></div></div>')
            bookmark(u, job, prefix, small=True)
        with st.container(horizontal=True, vertical_alignment='center', gap='xsmall', key=f'jobline_{jid}'):
            st.html(f'<div class="job-pay">{esc(salary(job))}</div><span class="job-note">{esc(note)}</span>')
            st.button('View job', key=f'{prefix}_view_{jid}', icon=':material/arrow_forward:', icon_position='right',
                      on_click=go, args=('c_job',), kwargs={'job_id': jid})


def page_saved(db, u):
    header('Saved jobs', 'Only you can see this list.')
    saved = u.get('saved_jobs', [])
    if not saved:
        st.info('Use the bookmark on a job to keep it here.')
    live = {j['id'] for j in active_jobs(db)}
    for jid in reversed(saved):
        job = db['jobs'].get(jid)
        if jid in live:
            feed_job(db, u, job, compatibility(db, job, u['email']), 'saved')
        elif job:
            st.write(job['title'] + ' · Closed')
            bookmark(u, job, 'saved')
    st.button('Explore jobs', key='saved_explore', on_click=go, args=('c_opps',))


def page_applications(db, u):
    header('My applications', 'Track decisions, interviews and next steps.')
    apps = [a for a in db['applications'].values() if a['candidate'] == u['email']]
    contacts = conversations.contacts(db, u, None)
    if not apps:
        st.info('Once you apply for a role, you can follow its progress here.')
        st.button('Explore jobs', key='apps_explore', on_click=go, args=('c_opps',))
    for app in sorted(apps, key=lambda a: a['applied_at'], reverse=True):
        job = db['jobs'][app['job_id']]
        aid = app['id']
        with st.container(border=True):
            md(job_heading(db['companies'][job['company_id']], job))
            md(f'<div class="co-line"><b>{esc(STATUS_LABEL[app["status"]])}</b> · decision by {fmt_d(job["decision_deadline"])}'
               f' · via {esc(app["method"].replace("_", " "))}</div>')
            with st.container(horizontal=True):
                if aid in contacts:
                    message_button(u, aid, aid)
                if app['status'] in ('REVEAL_PENDING', 'INTERVIEW'):
                    st.button('View requests', key='requests_' + aid, on_click=go, args=('c_inbox',))
                if app['status'] == 'ASSESSMENT_PENDING':
                    st.button('My sprints', key='mysprint_' + aid, on_click=go, args=('c_sprints',))
                if app['status'] in ACTIVE_APP and app['status'] != 'OFFERED':
                    st.button('Withdraw', key='withdraw_' + aid, on_click=withdraw_app, args=(aid,))


def agenda(db, apps, jobs, employer=False):
    events = []
    for a in apps:
        job = db['jobs'][a['job_id']]
        iv = db['interviews'].get(a['id'], {})
        if a['status'] == 'INTERVIEW' and iv.get('status') in ('INVITED', 'ACCEPTED'):
            events.append((iv['date'], job['title'], f'Interview · {iv["time"]}'))
        if not employer and a['status'] in ('UNDER_REVIEW', 'APPLIED', 'ASSESSMENT_PENDING'):
            events.append((job['decision_deadline'], job['title'], 'Decision due'))
    for job in jobs:
        end = min(job['expires_at'], job['application_deadline'])
        events.append((job['decision_deadline'] if employer else end, job['title'],
                       'Decision due' if employer else 'Applications close'))
    with st.container(key='agenda', gap=None):
        st.html('<h2 class="rail-title">Coming up</h2>')
        upcoming = sorted(e for e in events if e[0] >= date.today())[:3]
        if not upcoming:
            st.caption('No upcoming deadlines.')
        for d, title, kind in upcoming:
            st.html(f'<div class="event"><time>{d:%b}<b>{d.day}</b></time><div><b>{esc(title)}</b>'
                    f'<small>{esc(kind)}</small></div></div>')
        st.button('All listings' if employer else 'Explore all jobs', key='ov_all_opps', icon=':material/arrow_forward:',
                  icon_position='right', on_click=go, args=('e_jobs' if employer else 'c_opps',))


def ledger(title, rows):
    st.html(f'<h2 class="rail-title">{esc(title)}</h2>' + ''.join(
        f'<div class="tally"><span>{esc(k)}</span><b>{esc(v)}</b></div>' for k, v in rows))


def page_c_overview(db, u):
    email = u['email']
    apps = [a for a in db['applications'].values() if a['candidate'] == email]
    pays = [p for p in db['payments'].values() if p['candidate'] == email]
    cards = my_cards(db, email)
    requests = [m for m in alerts(db, u) if pending(db, m)]
    active = [p for p in db['participants'].values() if p['candidate'] == email and p['status'] in ('ENROLLED', 'STARTED')]
    order = {'READY_TO_APPLY': 0, 'SPRINT_REQUIRED': 1, 'PARTIAL_MATCH': 2, 'CERTIFICATION_REQUIRED': 3}
    rows = [(j, compatibility(db, j, email)) for j in active_jobs(db) if not existing_app(db, j['id'], email)]
    rows.sort(key=lambda r: (not bool(r[1]['cards']), order[r[1]['status']], r[0]['application_deadline']))
    with st.container(key='homegrid'):
        left, middle, right = st.columns([24, 59, 27])
        with left:
            profile_pane(u)
            with st.container(key='shortcuts', gap=None):
                shortcut('My applications', 'myapps', 'assignment', 'c_applications')
                shortcut('Saved jobs', 'mysaved', 'bookmark_border', 'c_saved')
                shortcut('Certifications', 'mycerts', 'verified', 'c_certs')
                shortcut('Payments', 'mypay', 'account_balance_wallet', 'c_payments')
            with st.container(key='ledger'):
                ledger('My activity', [('Active applications', sum(a['status'] in ACTIVE_APP for a in apps)),
                                       ('Proof Cards', len(cards)), ('Earned', money(sum(p['amount'] for p in pays if p['status'] == 'Paid'))),
                                       ('Pending', money(sum(p['amount'] for p in pays if p['status'] == 'Authorized')))])
                st.caption('Simulated payments')
        with middle:
            welcome(u)
            if requests:
                with st.container(key='requests'):
                    for m in requests:
                        st.html(f'<div class="notice-title">{esc(m["subject"])}</div>{esc(m["from"])}')
                    st.button('Respond to requests', key='ov_inbox', type='primary', on_click=go, args=('c_inbox',))
            for p in active:
                tick(db, p)
                if p['status'] == 'EXPIRED':
                    continue
                sprint = db['sprints'][p['sprint_id']]
                assessment = db['assessments'][sprint['assessment_id']]
                started = p['status'] == 'STARTED'
                remaining = f' · {max(0, int((p["expires_at"] - utcnow()).total_seconds()))}s left' if started else ''
                with st.container(key='resume_' + p['id']):
                    st.html(f'<div class="notice-title">{esc(assessment["title"])}</div>'
                            f'{money(sprint["stipend"])} · {esc(P_STATUS[p["status"]])}{remaining}')
                    st.button('Resume Sprint' if started else 'Open Sprint', key='ov_resume_' + p['id'], type='primary',
                              on_click=go, args=('c_sprint',), kwargs={'participant_id': p['id']})
            with st.container(horizontal=True, wrap=False, vertical_alignment='center', key='feedtitle'):
                st.html('<h2>Jobs for you</h2>')
                st.button('View all', key='alljobs', icon=':material/arrow_forward:', icon_position='right',
                          on_click=go, args=('c_opps',))
            if not rows:
                st.info('You’re caught up on open roles. Check My applications for updates.')
            for job, comp in rows[:4]:
                feed_job(db, u, job, comp)
        with right:
            saved = set(u.get('saved_jobs', []))
            agenda(db, apps, [j for j, _ in rows if not saved or j['id'] in saved])
            with st.container(key='proofnote', gap=None):
                title = 'Your Proof Cards' if cards else 'Your first Proof Card'
                desc = (f'{cards[-1]["title"]} is ready to share with employers you choose.' if cards else
                        'Complete a paid sprint. Keep the reviewed work and use it to apply again, even if you don’t get the job.')
                st.html(f'<div class="tiny-cards"><i></i><b></b></div><h2 class="rail-title">{title}</h2>'
                        f'<div class="proof-desc">{esc(desc)}</div>')
                st.button('View cards' if cards else 'Explore Proof Cards', key='yourproof', icon=':material/arrow_forward:',
                          icon_position='right', on_click=go, args=('c_cards',))


def reset_opp_page() -> None:
    st.session_state["opp_page"] = 0


def opp_page_cb(delta: int) -> None:
    st.session_state["opp_page"] = max(0, st.session_state.get("opp_page", 0) + delta)


def page_c_opps(db, u) -> None:
    email = u["email"]
    header("Opportunities", "Every role lists salary, deadlines and exactly how you will be assessed. Matching is "
           "based only on published requirements.", eyebrow="Job board")
    q = st.session_state.get('f_q', '')
    f = st.columns(3)
    modes = f[0].multiselect("Work mode", WORK_MODES, key="f_mode", on_change=reset_opp_page)
    types = f[1].multiselect("Employment type", EMPLOYMENT, key="f_type", on_change=reset_opp_page)
    match = f[2].selectbox("Match", ["All"] + list(LABELS.values()), key="f_match", on_change=reset_opp_page)
    g = st.columns([3, 2, 2])
    min_sal = g[0].number_input("Minimum salary (CAD)", min_value=0, step=5000, key="f_sal", on_change=reset_opp_page)
    industries = sorted({db["companies"][j["company_id"]]["industry"] for j in db["jobs"].values()})
    industry = g[1].selectbox("Industry", ["All"] + industries, key="f_ind", on_change=reset_opp_page)
    sort = g[2].selectbox("Sort by", ["Application deadline", "Salary: high to low", "Newest"], key="f_sort")
    rows = []
    for job in active_jobs(db):
        comp = compatibility(db, job, email)
        c = db["companies"][job["company_id"]]
        hay = job_terms(db, job)
        if q and q.lower().strip() not in hay:
            continue
        if modes and job["work_mode"] not in modes:
            continue
        if types and job["employment_type"] not in types:
            continue
        if match != "All" and LABELS[comp["status"]] != match:
            continue
        if min_sal and job["salary_max"] < min_sal:
            continue
        if industry != "All" and c["industry"] != industry:
            continue
        rows.append((job, comp))
    if sort == "Salary: high to low":
        rows.sort(key=lambda r: -r[0]["salary_max"])
    elif sort == "Newest":
        rows.sort(key=lambda r: r[0]["posted"], reverse=True)
    else:
        rows.sort(key=lambda r: r[0]["application_deadline"])
    pages = max(1, math.ceil(len(rows) / PAGE_SIZE))
    page = min(st.session_state.get("opp_page", 0), pages - 1)
    md(f'<p class="co-muted">{len(rows)} role{"s" if len(rows) != 1 else ""} · page {page + 1} of {pages}</p>')
    if not rows:
        st.info("No roles match these filters.")
    for job, comp in rows[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
        job_card(db, job, comp, "opp", email)
    a, b, _ = st.columns([1, 1, 5])
    a.button("← Previous", key="opp_prev", disabled=page == 0, on_click=opp_page_cb, args=(-1,))
    b.button("Next →", key="opp_next", disabled=page >= pages - 1, on_click=opp_page_cb, args=(1,))


def page_c_job(db, u) -> None:
    email = u["email"]
    job = db["jobs"].get(st.session_state.get("job_id"))
    st.button("← Opportunities", key="job_back", on_click=go, args=("c_opps",))
    if not job:
        st.info("Choose a role from Opportunities.")
        return
    c = db["companies"][job["company_id"]]
    comp = compatibility(db, job, email)
    header(job["title"], f"{c['name']} · {employer_badge(c)}", eyebrow=f"{job['work_mode']} · {job['location']}")
    bookmark(u, job, "detail")
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown("#### About the role")
        st.write(job["description"])
        if job["responsibilities"]:
            st.markdown("#### Responsibilities")
            md("".join(f'<div class="co-line">— {esc(r)}</div>' for r in job["responsibilities"]))
        st.markdown("#### Requirements")
        certs = db["certifications"]
        rows = [("Required skills", ", ".join(job["required_skills"]) or "None"),
                ("Preferred skills", ", ".join(job["preferred_skills"]) or "None"),
                ("Required certifications", ", ".join(certs[x]["name"] for x in job["required_certs"]) or "None"),
                ("Preferred certifications", ", ".join(certs[x]["name"] for x in job["preferred_certs"]) or "None"),
                ("Accepted Proof Cards", ", ".join(f"{db['assessments'][x]['title']} {db['assessments'][x]['version']}"
                                                   for x in job["accepted_assessments"]) or "None required")]
        md('<table class="co-table">' + "".join(f"<tr><td style='width:38%'><b>{a}</b></td><td>{esc(b)}</td></tr>"
                                              for a, b in rows) + "</table>")
        learn = courses_for(db, job["required_skills"] + job["preferred_skills"],
                            exclude=job["required_certs"] + job["preferred_certs"])[:4]
        if learn:
            st.markdown("#### Courses that build these skills")
            for lc in learn:
                x, y = st.columns([5, 1])
                x.markdown(f'<div class="co-line"><b>{esc(lc["name"])}</b> · {esc(lc["kind"])} · {esc(lc["subject"])}</div>'
                           f'<div class="co-small">{provider_badge(lc, 16)} · '
                           f'{esc(", ".join(s for s in lc["skills"] if s in job["required_skills"] + job["preferred_skills"]))}</div>',
                           unsafe_allow_html=True)
                y.button("View", key=f"jobcourse_{job['id']}_{lc['id']}", on_click=go, args=("c_certs",),
                         kwargs={"cert_id": lc["id"]})
        if job.get("sprint_id"):
            s = db["sprints"][job["sprint_id"]]
            a = db["assessments"][s["assessment_id"]]
            st.markdown("#### Paid sprint")
            st.write(a["scenario"])
            md(f'<div class="co-line">Duration: {a["duration_min"] // 60}h {a["duration_min"] % 60:02d}m · '
               f'Guaranteed stipend: {esc(money(s["stipend"]))} · Seats left: {sprint_seats_left(db, s)} of '
               f'{s["participant_limit"]}</div>')
            md(f'<div class="co-line">Allowed tools: {esc(a["allowed_tools"])}</div>'
               f'<div class="co-line">AI policy: {esc(s.get("ai_policy") or a["ai_policy"])}</div>')
            md(rubric_table(a["rubric"]))
    with right:
        with st.container(border=True):
            facts = [("Salary", salary(job)), ("Location", job["location"]), ("Work mode", job["work_mode"]),
                     ("Employment", job["employment_type"]),
                     ("Application deadline", fmt_d(job["application_deadline"])),
                     ("Decision deadline", fmt_d(job["decision_deadline"])),
                     ("Listing expires", fmt_d(job["expires_at"])), ("Hiring owner", job["hiring_owner"]),
                     ("Response history", response_history(c))]
            md("".join(f'<div class="co-small" style="margin-top:.45rem">{a}</div><div class="co-line">{esc(b)}</div>'
                       for a, b in facts))
        st.markdown("#### Your match")
        ok = comp["status"] in ("READY_TO_APPLY", "SPRINT_REQUIRED")
        md(label(LABELS[comp["status"]], ok))
        for m_ in comp["met"]:
            md(f'<div class="co-line">✓ {esc(m_)}</div>')
        for m_ in comp["missing"]:
            md(f'<div class="co-line co-muted">– {esc(m_)}</div>')
        md('<div style="height:.6rem"></div>')
        action_panel(db, job, comp, email)


def action_panel(db, job, comp, email) -> None:
    jid = job["id"]
    existing = existing_app(db, jid, email)
    if existing:
        md(f'<div class="co-line">Your application: <b>{esc(STATUS_LABEL[existing["status"]])}</b></div>')
        part = next((p for p in db["participants"].values() if p["application_id"] == existing["id"]), None)
        if part and part["status"] in ("ENROLLED", "STARTED", "SUBMITTED"):
            st.button("Open Sprint Workspace", key=f"job_open_sprint_{jid}", type="primary", on_click=go,
                      args=("c_sprint",), kwargs={"participant_id": part["id"]})
        return
    s = comp["status"]
    if s == "READY_TO_APPLY" and comp["cards"]:
        if len(comp["cards"]) > 1:
            st.selectbox("Proof Card to share", [c["id"] for c in comp["cards"]], key=f"pick_{jid}",
                         format_func=lambda i: db["proof_cards"][i]["title"])
        st.button("Apply With Existing Proof", key=f"apply_proof_{jid}", type="primary", on_click=apply_job,
                  args=(jid, "proof_card"))
        md('<p class="co-small">Only the approved evidence on your Proof Card is shared. Previous hiring outcomes '
           'are never shared.</p>')
    elif s == "READY_TO_APPLY":
        st.button("Apply", key=f"apply_direct_{jid}", type="primary", on_click=apply_job, args=(jid, "direct"))
    elif s == "SPRINT_REQUIRED":
        st.button("Apply For Paid Sprint", key=f"apply_sprint_{jid}", type="primary", on_click=apply_job,
                  args=(jid, "sprint"))
        md(f'<p class="co-small">Stipend of {esc(money(comp["sprint"]["stipend"]))} is paid for any submission that '
           f'meets the published requirements, whatever the hiring outcome.</p>')
    elif s == "CERTIFICATION_REQUIRED":
        for cid in comp["missing_certs"]:
            st.button(f"View Required Certification: {db['certifications'][cid]['name']}", key=f"viewcert_{jid}_{cid}",
                      on_click=go, args=("c_certs",), kwargs={"cert_id": cid})
    else:
        other = next((j for j in active_jobs(db) if j.get("sprint_id") and j["id"] != jid
                      and db["sprints"][j["sprint_id"]]["assessment_id"] in job["accepted_assessments"]
                      and compatibility(db, j, email)["status"] == "SPRINT_REQUIRED"), None)
        if other:
            st.button("Complete Missing Challenge", key=f"missing_{jid}", type="primary", on_click=go,
                      args=("c_job",), kwargs={"job_id": other["id"]})
            md(f'<p class="co-small">Available as a paid sprint on {esc(other["title"])} at '
               f'{esc(company_name(db, other["company_id"]))}. The Proof Card you earn there is accepted here.</p>')
        else:
            md('<p class="co-muted">No open sprint currently offers the accepted assessment.</p>')


def page_c_sprints(db, u) -> None:
    header("My Sprints", "Paid, time-boxed challenges you have enrolled in.", eyebrow="Sprints")
    parts = [p for p in db["participants"].values() if p["candidate"] == u["email"]]
    if not parts:
        st.info("You have not enrolled in a sprint yet.")
        st.button("Browse Opportunities", key="sp_browse", type="primary", on_click=go, args=("c_opps",))
        return
    for p in sorted(parts, key=lambda x: x["enrolled_at"], reverse=True):
        tick(db, p)
        s = db["sprints"][p["sprint_id"]]
        a = db["assessments"][s["assessment_id"]]
        job = db["jobs"][s["job_id"]]
        with st.container(border=True):
            x, y = st.columns([4, 1.3])
            x.markdown(f'<div class="co-title">{esc(a["title"])} {esc(a["version"])}</div>'
                       f'<div class="co-muted">{esc(job["title"])} · {esc(company_name(db, s["company_id"]))} · '
                       f'{esc(money(s["stipend"]))} · {esc(P_STATUS[p["status"]])}</div>', unsafe_allow_html=True)
            y.button("Open", key=f"sp_open_{p['id']}", type="primary", on_click=go, args=("c_sprint",),
                     kwargs={"participant_id": p["id"]})


def _timer_body(pid: str) -> None:
    db = get_db()
    p = db["participants"].get(pid)
    if not p or p["status"] != "STARTED":
        return
    now = utcnow()
    remaining = max(0, int((p["expires_at"] - now).total_seconds()))
    h, rem = divmod(remaining, 3600)
    m, s = divmod(rem, 60)
    md(f'<div class="co-small">Time remaining</div><div class="co-timer">{h:02d}:{m:02d}:{s:02d}</div>')
    due = (not p.get("curveball_released_at")) and now >= p["curveball_at"]
    if remaining == 0 or due:
        st.rerun()


if hasattr(st, "fragment"):
    @st.fragment(run_every=1)
    def live_timer(pid: str) -> None:
        _timer_body(pid)
else:  # older Streamlit: timer updates on each interaction
    def live_timer(pid: str) -> None:
        _timer_body(pid)


def page_c_sprint(db, u) -> None:
    ss = st.session_state
    pid = ss.get("participant_id")
    p = db["participants"].get(pid) if pid else None
    st.button("← My Sprints", key="sprint_back", on_click=go, args=("c_sprints",))
    if not p or p["candidate"] != u["email"]:
        st.info("Choose a sprint from My Sprints.")
        return
    s = db["sprints"][p["sprint_id"]]
    a = db["assessments"][s["assessment_id"]]
    job = db["jobs"][s["job_id"]]
    if p["status"] == "STARTED":
        sync_draft(p)
        tick(db, p)
    top = st.columns([4, 1.6, 1.6])
    with top[0]:
        md(f'<div class="co-eyebrow">{esc(company_name(db, s["company_id"]))} · {esc(job["title"])}</div>')
        md(f'<div class="co-h">{esc(a["title"])} {esc(a["version"])}</div>')
        md(f'<div class="co-muted">You appear to reviewers as Candidate {esc(p["alias"])}.</div>')
    with top[1]:
        if p["status"] == "STARTED":
            live_timer(pid)
        else:
            md(f'<div class="co-small">Status</div><div class="co-line"><b>{esc(P_STATUS[p["status"]])}</b></div>')
    with top[2]:
        md(f'<div class="co-small">Guaranteed stipend</div><div class="co-money">{esc(money(s["stipend"]))}</div>')
    if p["status"] == "STARTED" and p.get("demo"):
        md('<div class="co-sim">Accelerated demo mode — one sprint hour runs in two minutes</div>')
    hair()
    if p["status"] == "ENROLLED":
        sprint_enrolled(db, p, s, a)
    elif p["status"] == "STARTED":
        sprint_workspace(db, p, s, a)
    else:
        sprint_receipt(db, p, s, a, job)


def brief_tabs(p, a, pid) -> None:
    tabs = st.tabs(["Brief", "Resources", "Rubric", "Rules"])
    with tabs[0]:
        st.markdown("#### Scenario")
        st.write(a["scenario"])
        st.markdown("#### Requirements")
        md("".join(f'<div class="co-line">{i + 1}. {esc(r)}</div>' for i, r in enumerate(a["requirements"])))
    with tabs[1]:
        if not a["resources"]:
            md('<p class="co-muted">No downloadable resources for this sprint.</p>')
        for i, r in enumerate(a["resources"]):
            st.download_button(f"Download {r['name']}", r["content"], file_name=r["name"], mime=r["mime"],
                               key=f"res_{pid}_{i}")
    with tabs[2]:
        md(f'<p class="co-small">Locked {fmt_d(a["locked_at"])}. Employers cannot change criteria after review begins.</p>')
        md(rubric_table(a["rubric"]))
    with tabs[3]:
        md(f'<div class="co-line"><b>Allowed tools:</b> {esc(a["allowed_tools"])}</div>'
           f'<div class="co-line"><b>AI policy:</b> {esc(a["ai_policy"])}</div>'
           f'<div class="co-line"><b>Blind review:</b> do not include your name, school or identifying links.</div>'
           f'<div class="co-line"><b>Curveball:</b> at {a["curveball_offset_min"] // 60}h {a["curveball_offset_min"] % 60:02d}m '
           f'the scenario changes. Every participant receives the same change at the same point.</div>')


def sprint_enrolled(db, p, s, a) -> None:
    pid = p["id"]
    left, right = st.columns([3, 2], gap="large")
    with left:
        brief_tabs(p, a, pid)
    with right:
        st.markdown("#### Before you begin")
        for x in [f"Time limit: {a['duration_min'] // 60}h {a['duration_min'] % 60:02d}m. The clock runs on the server.",
                  "Your work autosaves. Refreshing the page will not lose it.",
                  "At a set point a Curveball changes the scenario. Your plan is saved before it appears.",
                  f"You are paid {money(s['stipend'])} for an eligible submission, whatever the hiring outcome."]:
            md(f'<div class="co-line">— {esc(x)}</div>')
        md('<div style="height:.6rem"></div>')
        st.checkbox("Accelerated demo mode (labelled simulation)", value=True, key=f"demo_{pid}")
        st.button("Start Sprint", key=f"start_{pid}", type="primary", on_click=start_sprint, args=(pid,))


def sprint_workspace(db, p, s, a) -> None:
    ss = st.session_state
    pid = p["id"]
    released = bool(p.get("curveball_released_at"))
    left, right = st.columns([5, 6], gap="large")
    with left:
        if released:
            md(f'<div class="co-curveball"><div class="co-label co-ok">Curveball · released '
               f'{fmt_dt(p["curveball_released_at"])}</div><div class="co-line" style="margin-top:.3rem">'
               f'{esc(a["curveball"])}</div></div>')
        brief_tabs(p, a, pid)
    with right:
        md('<div class="co-eyebrow">Your workspace</div>')
        for field, key in (("draft_plan", f"plan_{pid}"), ("draft_expl", f"expl_{pid}"), ("draft_links", f"links_{pid}")):
            if key not in ss:
                ss[key] = p.get(field, "")
        if released:
            md('<p class="co-small">Revise your plan for the new conditions. Your original is preserved below.</p>')
        st.text_area("Your plan", key=f"plan_{pid}", height=240,
                     placeholder="Driver A: order, arrival time …\nDriver B: …")
        if released and p.get("original_snapshot"):
            with st.expander("Original plan — saved before the Curveball"):
                md(f'<div class="co-pre">{esc_multiline(p["original_snapshot"]["plan"])}</div>')
        st.text_area("Explain your priorities", key=f"expl_{pid}", height=130)
        st.caption("Links and files stay hidden until mutual reveal. Put your full answer in the text fields above, without identifying details.")
        st.text_area("Supporting links (one per line)", key=f"links_{pid}", height=70)
        files = st.file_uploader("Attach files (10 MB max each)", accept_multiple_files=True, key=f"files_{pid}")
        for f in files or []:
            data = f.getvalue()
            h = sha256(data)
            if len(data) > MAX_UPLOAD_BYTES or any(x["hash"] == h for x in p["files"]):
                continue
            try:
                ref = store().put_file(pid, f"{h[:16]}{Path(f.name).suffix.lower()}", data)
            except Exception:
                st.error(f"Could not save {f.name}. Please try again.")
                continue
            p["files"].append({"name": f.name, "size": len(data), "type": f.type, "hash": h, "path": ref})
        for i, f in enumerate(p["files"]):
            x, y = st.columns([4, 1])
            x.markdown(f'<div class="co-line">{esc(f["name"])} · {f["size"] // 1024 or 1} KB</div>', unsafe_allow_html=True)
            y.button("Remove", key=f"rmfile_{pid}_{i}", on_click=remove_file_cb, args=(pid, i))
        saved = f"Draft saved ✓ {p['saved_at'].astimezone().strftime('%H:%M:%S')}" if p.get("saved_at") else "Not saved yet"
        md(f'<div class="co-small">{saved}</div>')
    hair()
    c = st.columns([1.2, 1.8, 3.2, 1.4])
    c[0].button("Save Draft", key=f"save_{pid}", on_click=save_draft_cb, args=(pid,))
    if p.get("demo") and not released:
        c[1].button("Release Curveball now", key=f"release_{pid}", on_click=release_now_cb, args=(pid,),
                    help="Demo only. In a real sprint the Curveball is released by the server at a fixed time.")
    c[2].checkbox("I confirm this is my final submission.", key=f"confirm_{pid}")
    c[3].button("Submit Work", key=f"submit_{pid}", type="primary", on_click=submit_cb, args=(pid,))


def sprint_receipt(db, p, s, a, job) -> None:
    pid = p["id"]
    if p["status"] in ("EXPIRED", "WITHDRAWN"):
        st.info(f"This sprint is {p['status'].lower()}. No submission was recorded.")
        return
    pay = next((x for x in db["payments"].values() if x["participant_id"] == pid), None)
    ev = db["evaluations"].get(pid)
    card = next((c for c in db["proof_cards"].values() if c["participant_id"] == pid), None)
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown("#### Submission receipt")
        rows = [("Receipt", p["receipt_id"]), ("Submitted", fmt_dt(p["submitted_at"])),
                ("Content hash (SHA-256)", p["hash"][:32] + "…"), ("Reviewed as", f"Candidate {p['alias']}"),
                ("Stipend", f"{money(s['stipend'])} · {pay['status'] if pay else '—'} (simulated)")]
        md('<table class="co-table">' + "".join(f"<tr><td style='width:40%'>{k}</td><td class='co-mono'>{esc(v)}</td></tr>"
                                              for k, v in rows) + "</table>")
        receipt = "\n".join(["CARRYOVER SUBMISSION RECEIPT (SIMULATED PAYMENT)", *[f"{k}: {v}" for k, v in rows],
                             f"Assessment: {a['title']} {a['version']}", f"Role: {job['title']}"])
        st.download_button("Download receipt", receipt, file_name=f"{p['receipt_id']}.txt", key=f"dl_receipt_{pid}")
        st.markdown("#### What you submitted")
        md('<div class="co-label">Original plan — before the Curveball</div>')
        md(f'<div class="co-pre">{esc_multiline((p.get("original_snapshot") or {}).get("plan"))}</div>')
        md('<div class="co-label">Final plan</div>')
        md(f'<div class="co-pre">{esc_multiline(p["final_plan"])}</div>')
        md('<div class="co-label">Explanation</div>')
        md(f'<div class="co-pre">{esc_multiline(p["explanation"])}</div>')
    with right:
        st.markdown("#### Review")
        if not ev:
            md(f'<p class="co-muted">Awaiting blind review. The employer has committed to a decision by '
               f'{fmt_d(job["decision_deadline"])}. Your stipend is released then at the latest.</p>')
        else:
            md(f'<div class="co-line">Weighted score: <b>{ev["total"]} / 100</b></div>')
            md(rubric_table([{"name": c["name"], "weight": c["weight"], "score": ev["scores"][i]}
                             for i, c in enumerate(a["rubric"])], with_scores=True))
            md(f'<div class="co-label">Reviewer feedback</div><div class="co-pre">{esc_multiline(ev["feedback"])}</div>')
        if card:
            st.button("View Proof Card", key=f"rc_card_{pid}", type="primary", on_click=go, args=("c_cards",))


def page_c_cards(db, u) -> None:
    email = u["email"]
    header("Proof Cards", "Verified records of what you have demonstrated. They stay yours, whatever the hiring "
           "outcome. No card ever shows a rejection.", eyebrow="Evidence Vault")
    cards = [c for c in db["proof_cards"].values() if c["candidate"] == email]
    if not cards:
        st.info("You have no Proof Cards yet. Complete a paid sprint to earn your first one.")
        st.button("Find a paid sprint", key="pc_find", type="primary", on_click=go, args=("c_opps",),
                  kwargs={"f_match": "Sprint Available", "opp_page": 0})
    companies = sorted(db["companies"].values(), key=lambda c: c["name"])
    for card in sorted(cards, key=lambda c: c["issued_at"], reverse=True):
        cid = card["id"]
        with st.container(border=True):
            card_body(db, card)
        b = st.columns([1.4, 1.8, 4])
        b[0].download_button("Download summary", card_summary_text(db, card), file_name=f"{cid}.txt", key=f"dl_{cid}")
        b[1].button("Compatible opportunities", key=f"compat_{cid}", on_click=go, args=("c_opps",),
                    kwargs={"f_match": "Ready to Apply", "opp_page": 0})
        t = st.tabs(["Evidence", "Sharing", "Corrections"])
        with t[0]:
            md(rubric_table(card["rubric"], with_scores=True))
            md(f'<div class="co-line">Weighted score: <b>{card["total"]} / 100</b></div>')
            md('<div class="co-label" style="margin-top:.6rem">Approved evidence — final plan</div>')
            md(f'<div class="co-pre">{esc_multiline(card["approved_evidence"]["plan"])}</div>')
            md('<div class="co-label">Approved evidence — explanation</div>')
            md(f'<div class="co-pre">{esc_multiline(card["approved_evidence"]["explanation"])}</div>')
        with t[1]:
            x, y, z = st.columns([3, 1.5, 1.3])
            x.selectbox("Share with", [c["id"] for c in companies], key=f"share_to_{cid}",
                        format_func=lambda i: db["companies"][i]["name"])
            y.selectbox("Access for", [7, 30, 90], index=1, key=f"share_days_{cid}", format_func=lambda d: f"{d} days")
            z.markdown('<div style="height:1.75rem"></div>', unsafe_allow_html=True)
            z.button("Share", key=f"share_{cid}", type="primary", on_click=share_card_cb, args=(cid,))
            shares = [s for s in db["shares"].values() if s["proof_card_id"] == cid]
            if not shares:
                md('<p class="co-muted">Not shared with anyone.</p>')
            for sh in sorted(shares, key=lambda s: s["created"], reverse=True):
                q, r = st.columns([4, 1])
                state = "Revoked" if sh["revoked_at"] else ("Active" if share_active(sh) else "Expired")
                q.markdown(f'<div class="co-line">{esc(company_name(db, sh["company_id"]))} · {state} · until '
                           f'{fmt_d(sh["expires_at"])}</div>', unsafe_allow_html=True)
                if state == "Active":
                    r.button("Revoke", key=f"revoke_{sh['id']}", on_click=revoke_share_cb, args=(sh["id"],))
        with t[2]:
            st.text_area("Describe what should be corrected", key=f"corr_{cid}", height=80)
            st.button("Request correction", key=f"corr_btn_{cid}", on_click=correction_cb, args=(cid,))
            for corr in [c for c in db["corrections"] if c["proof_card_id"] == cid]:
                md(f'<div class="co-small">{fmt_d(corr["created"])} · {esc(corr["status"])} · {esc(corr["description"])}</div>')
        md('<div style="height:1.2rem"></div>')
    waiting = [p for p in db["participants"].values() if p["candidate"] == email and p["status"] == "SUBMITTED"
               and p["id"] not in db["evaluations"]]
    if waiting:
        st.markdown("### Participation records")
        for p in waiting:
            a = db["assessments"][db["sprints"][p["sprint_id"]]["assessment_id"]]
            md(f'<div class="co-line">{esc(a["title"])} {esc(a["version"])} — submitted {fmt_d(p["submitted_at"])}, '
               f'awaiting evaluation. Verified skills appear once the review is complete.</div>')


def alerts(db, u):
    if not u:
        return []
    if u['role'] == 'candidate':
        dest = u['email']
    else:
        cid = st.session_state.get('company')
        if not _owns(db, u, cid):
            return []
        dest = f'company:{cid}'
    return [m for m in reversed(db['messages']) if m['to'] == dest]


def mark_alert(mid=None, read=True):
    db = get_db()
    for m in alerts(db, current_user(db)):
        if mid is None or m['id'] == mid:
            m.update(read=read, read_at=utcnow() if read else None)


def mark_request(db, u, kind, aid):
    for m in alerts(db, u):
        if m.get('ref') == aid and m['kind'] == kind:
            m.update(read=True, read_at=utcnow())


def pending(db, m):
    ref = m.get('ref')
    state = db['applications'].get(ref, {}).get('status')
    if m['kind'] == 'reveal' and state == 'REVEAL_PENDING':
        return db['reveals'].get(ref, {}).get('status') == 'PENDING'
    if m['kind'] == 'interview' and state == 'INTERVIEW':
        return db['interviews'].get(ref, {}).get('status') == 'INVITED'
    return False


def page_inbox(db, u):
    messages = alerts(db, u)
    with st.container(key='notices'):
        header('Notifications', 'Application updates, requests and decisions.')
        with st.container(horizontal=True, vertical_alignment='center', key='noticeactions'):
            view = st.segmented_control('Show notifications', ['All', 'Unread', 'Requests'], default='All',
                                        label_visibility='collapsed', key='notice_filter')
            st.button('Mark all as read', key='all_read', icon=':material/done_all:', on_click=mark_alert,
                      disabled=not any(not m['read'] for m in messages))
        if view == 'Unread':
            messages = [m for m in messages if not m['read']]
        elif view == 'Requests':
            messages = [m for m in messages if pending(db, m)]
        if not messages:
            st.info('You’re all caught up. New hiring updates will appear here.')
        seen = set()
        for m in messages:
            ref, kind = m.get('ref'), m['kind']
            with st.container(key='notice_' + m['id']):
                dot = '' if m['read'] else '<span class="unread-dot" aria-label="Unread"></span>'
                st.html(f'<div class="notice-by">{dot}{esc(m["from"])} · {fmt_dt(m["created"])}</div>'
                        f'<div class="notice-title">{esc(m["subject"])}</div><div>{esc_multiline(m["body"])}</div>')
                with st.container(horizontal=True, vertical_alignment='center'):
                    if pending(db, m) and (kind, ref) not in seen and u['role'] == 'candidate':
                        seen.add((kind, ref))
                        prefix, answer = ('reveal', answer_reveal) if kind == 'reveal' else ('iv', answer_interview)
                        st.button('Accept ' + kind, key=f'{prefix}_accept_{ref}', type='primary',
                                  on_click=answer, args=(ref, True))
                        st.button('Decline', key=f'{prefix}_decline_{ref}', on_click=answer, args=(ref, False))
                    elif kind in ('reveal', 'interview'):
                        table = db['reveals' if kind == 'reveal' else 'interviews']
                        st.caption(table.get(ref, {}).get('status', 'Closed').capitalize())
                        if ref in conversations.contacts(db, u, st.session_state.get('company')):
                            message_button(u, ref, m['id'])
                    elif kind in ('application', 'response', 'submission'):
                        if u['role'] == 'candidate':
                            st.button('My applications', key='apps_' + m['id'], on_click=go, args=('c_applications',))
                        else:
                            st.button('Candidates', key='cands_' + m['id'], on_click=go, args=('e_candidates',))
                            if ref in conversations.contacts(db, u, st.session_state.get('company')):
                                message_button(u, ref, m['id'])
                    elif kind == 'sprint' and u['role'] == 'candidate':
                        st.button('View sprint', key='sprint_' + m['id'], on_click=go, args=('c_sprint',),
                                  kwargs={'participant_id': ref})
                    elif kind == 'proof' and u['role'] == 'candidate':
                        st.button('View Proof Cards', key='proof_' + m['id'], on_click=go, args=('c_cards',))
                    st.button('Mark unread' if m['read'] else 'Mark read', key='read_' + m['id'],
                              on_click=mark_alert, args=(m['id'], not m['read']))


def message_button(u, aid, key):
    dest = 'c_messages' if u['role'] == 'candidate' else 'e_messages'
    st.button('Message', icon=':material/chat_bubble:', key='write_' + key, on_click=go,
              args=(dest,), kwargs={'thread': aid})


def send_chat(aid, key):
    db, ss = get_db(), st.session_state
    error = conversations.send(store(), db, current_user(db), ss.get('company'), aid, ss.get(key) or '')
    if error:
        flash(error, 'err')


def manage_chat(aid, action):
    db, ss = get_db(), st.session_state
    if conversations.safety(store(), db, current_user(db), ss.get('company'), aid, action):
        flash({'report': 'Latest incoming message flagged for review. Conversation blocked.',
               'block': 'Conversation blocked.', 'unblock': 'Your block has been removed.'}[action])
    ss['show_safety'] = False


def toggle_safety():
    st.session_state.show_safety = not st.session_state.get('show_safety', False)


def select_thread(aid):
    st.session_state.show_safety = False
    st.session_state.thread = aid


def toggle_dock():
    st.session_state.show_safety = False
    st.session_state.dock_open = not st.session_state.get('dock_open', False)


def chat_panel(u, threads, history, compact=False):
    ss = st.session_state
    aid = ss.get('thread')
    dest = 'c_messages' if u['role'] == 'candidate' else 'e_messages'
    if not threads:
        with st.container(key='nochat'):
            st.html('<div class="letter"></div><div class="empty-title">Your conversations start here.</div>'
                    '<div class="empty-help">When you and the other party both agree to share identities, '
                    'you can message each other about that application.</div>')
            st.button('View notifications', key='chat_alerts', on_click=go, args=(dest[:2] + 'inbox',))
        return
    if aid not in threads:
        with st.container(key='chatlist', height=325 if compact else 'content'):
            for key, row in threads.items():
                last = row['last']
                prefix = 'You: ' if last.get('sender') == u['role'] else ''
                count = f" · {row['unread']} new" if row['unread'] else ''
                st.html(f'<div class="notice-title">{esc(row["name"])}{count}</div>'
                        f'<div class="thread-job">{esc(row["job"])}</div>'
                        f'<div class="preview-text">{prefix}{esc(last.get("body", "Ready to message"))}</div>')
                st.button('Open conversation' if last else 'Start conversation', key='thread_' + key,
                          icon=':material/chat_bubble:', on_click=select_thread, args=(key,))
        return
    row = threads[aid]
    with st.container(horizontal=True, vertical_alignment='center', key='threadtools'):
        st.button('All conversations', key='back_chat', icon=':material/arrow_back:', on_click=select_thread, args=(None,))
        st.button('Safety', key='safetymenu', icon=':material/expand_less:' if ss.get('show_safety') else ':material/expand_more:',
                  icon_position='right', on_click=toggle_safety)
    if ss.get('show_safety'):
        with st.container(horizontal=True, key='safetyactions'):
            action = 'unblock' if u['role'] in row['blocks'] else 'block'
            st.button(action.capitalize() + ' conversation', key='block_chat', on_click=manage_chat, args=(aid, action))
            st.button('Report last incoming message & block', key='report_chat', on_click=manage_chat,
                      args=(aid, 'report'), disabled=not any(m['sender'] != u['role'] for m in history))


    st.html(f'<div class="notice-title">{esc(row["name"])}</div><div class="thread-job">{esc(row["job"])}</div>')
    with st.container(key='transcript', height=238 if compact else 375, autoscroll=True):
        if not history:
            st.caption('Both sides agreed to connect. Keep this conversation about the role.')
        for m in history:
            mine = m['sender'] == u['role']
            receipt = (' · Read' if m['seen'] else ' · Sent') if mine else ''
            sender = 'You' if mine else esc(row['name'])
            st.html(f'<div class="bubble {"mine" if mine else "theirs"}"><div>{esc_multiline(m["body"])}</div>'
                    f'<small>{sender} · {fmt_dt(datetime.fromisoformat(m["sent"]))}{receipt}</small></div>')
    if row['blocks']:
        st.caption('Messaging is paused for this application.')
    else:
        key = 'compose_' + aid
        st.chat_input('Write a message…', key=key, max_chars=conversations.LIMIT, on_submit=send_chat, args=(aid, key))


def messages_page(u, threads, history):
    with st.container(key='mailbox'):
        header('Messaging', 'Private conversations about your applications.')
        with st.container(key='chatbody'):
            chat_panel(u, threads, history)


def message_dock(u, threads, history, count):
    opened = st.session_state.get('dock_open', False)
    with st.container(key='dock', gap=None):
        label_ = 'Messaging' + (f' **{count}**' if count else '')
        st.button(label_, key='docktoggle', icon=':material/keyboard_arrow_down:' if opened else ':material/keyboard_arrow_up:',
                  icon_position='right', width='stretch', on_click=toggle_dock)
        if opened:
            with st.container(key='dockbody'):
                chat_panel(u, threads, history, compact=True)


def page_c_profile(db, u) -> None:
    ss = st.session_state
    header("Profile", "Your evidence-based profile. No followers, no endorsements, no popularity metrics.",
           eyebrow="Profile")
    defaults = {"pf_name": u["name"], "pf_location": u.get("location", ""), "pf_field": u.get("field") or FIELDS[0],
                "pf_summary": u.get("summary", ""), "pf_employment": u["prefs"].get("employment", []),
                "pf_categories": u["prefs"].get("categories", []), "pf_sal_min": int(u["prefs"].get("salary_min", 0)),
                "pf_sal_max": int(u["prefs"].get("salary_max", 0)),
                "pf_avail": u["prefs"].get("availability", "Immediately"), "pf_portfolio": u["prefs"].get("portfolio", "")}
    for k, v in defaults.items():
        if k not in ss:
            ss[k] = v
    t = st.tabs(["About", "Skills", "Projects", "Credentials"])
    with t[0]:
        a, b = st.columns(2, gap="large")
        with a:
            st.text_input("Full name", key="pf_name")
            st.text_input("Location", key="pf_location")
            st.selectbox("Professional field", FIELDS, key="pf_field")
            st.text_area("Professional summary", key="pf_summary", height=110)
        with b:
            st.multiselect("Employment type", EMPLOYMENT, key="pf_employment")
            st.multiselect("Preferred categories", CATEGORIES, key="pf_categories")
            c1, c2 = st.columns(2)
            c1.number_input("Salary min (CAD)", min_value=0, step=5000, key="pf_sal_min")
            c2.number_input("Salary max (CAD)", min_value=0, step=5000, key="pf_sal_max")
            st.selectbox("Availability", ["Immediately", "Two weeks", "One month", "More than a month"], key="pf_avail")
            st.text_input("Portfolio link", key="pf_portfolio")
        st.button("Save profile", key="pf_save", type="primary", on_click=save_profile_cb)
    with t[1]:
        md('<p class="co-small">Self-declared skills are entered by you. Assessment-verified skills come from a '
           'reviewed sprint. The labels are always shown to employers.</p>')
        for i, s in enumerate(u["skills"]):
            x, y, z = st.columns([3, 2, 1])
            x.markdown(f'<div class="co-line">{esc(s["name"])}</div>', unsafe_allow_html=True)
            y.markdown(label(s["label"], s["label"] != "Self-declared"), unsafe_allow_html=True)
            if s["label"] == "Self-declared":
                z.button("Remove", key=f"rmskill_{i}", on_click=remove_skill_cb, args=(i,))
        x, y = st.columns([3, 1])
        x.text_input("Add a skill", key="pf_new_skill", placeholder="e.g. Scheduling")
        y.markdown('<div style="height:1.75rem"></div>', unsafe_allow_html=True)
        y.button("Add", key="pf_add_skill", on_click=add_skill_cb)
    with t[2]:
        md('<p class="co-small">Linking a repository or file shows the source exists. It does not prove you authored '
           'every part of it, so linked projects are labelled Source-linked, not Verified.</p>')
        for p in u["projects"]:
            x, y = st.columns([5, 1])
            link = f' · <a href="{esc(p["url"])}" target="_blank">link</a>' if p["url"] else ""
            x.markdown(f'<div class="co-line"><b>{esc(p["title"])}</b> · {esc(p["type"])}{link} · '
                       f'{label(p["label"], p["label"] != "Self-declared")}</div>'
                       f'<div class="co-small">{esc(p["contribution"])}</div>', unsafe_allow_html=True)
            y.button("Remove", key=f"rmproj_{p['id']}", on_click=remove_project_cb, args=(p["id"],))
        hair()
        a, b = st.columns(2, gap="large")
        a.text_input("Project title", key="pj_title")
        a.selectbox("Type", ["GitHub repository", "Live website", "Design portfolio", "Case study", "Research paper",
                             "Writing sample", "Data analysis", "CAD model", "Other"], key="pj_type")
        b.text_input("Link (optional)", key="pj_url")
        b.text_input("Your specific contribution", key="pj_contrib")
        st.button("Add project", key="pj_add", on_click=add_project_cb)
    with t[3]:
        cards = my_cards(db, u["email"])
        md(f'<div class="co-line">{len(cards)} active Proof Card{"s" if len(cards) != 1 else ""}</div>')
        for c in cards:
            md(f'<div class="co-line">✓ {esc(c["title"])} · {esc(c["assessment"])} · {esc(c["verification_status"])}</div>')
        mine = [c for c in db["cand_certs"] if c["candidate"] == u["email"]]
        for c in mine:
            md(f'<div class="co-line">{esc(db["certifications"][c["cert_id"]]["name"])} · '
               f'{label("Issuer-verified" if c["status"] == "Verified" else c["status"], c["status"] == "Verified")}</div>')
        st.button("Manage certifications", key="pf_certs", on_click=go, args=("c_certs",))


def page_c_certs(db, u) -> None:
    ss = st.session_state
    header("Courses & certifications", "Find the courses and qualifications employers ask for, see who offers them, "
           "and add them to your profile.", eyebrow="Certification discovery")
    certs = db["certifications"]
    left, right = st.columns([2, 3], gap="large")
    with left:
        q = st.text_input("Search by name, subject, provider or skill", key="cert_q")
        f1, f2 = st.columns(2)
        sector = f1.selectbox("Job category", ["All"] + catalog.SECTORS, key="cert_sector")
        kind = f2.selectbox("Type", ["All", "Course", "Certification"], key="cert_kind")
        shown = []
        for c in sorted(certs.values(), key=lambda c: (c.get("kind") != "Course", c["name"])):
            hay = " ".join([c["name"], c["issuer"], c.get("subject", ""), " ".join(c.get("skills", [])),
                            " ".join(c.get("sectors", c.get("industries", [])))]).lower()
            if q and q.lower().strip() not in hay:
                continue
            if sector != "All" and sector not in c.get("sectors", c.get("industries", [])):
                continue
            if kind != "All" and c.get("kind", "Certification") != kind:
                continue
            shown.append(c)
        md(f'<p class="co-small">{len(shown)} result{"s" if len(shown) != 1 else ""}</p>')
        if not shown:
            md('<p class="co-muted">Nothing matches. Try another category or search term.</p>')
        for c in shown:
            st.button(f"{c['name']} · {c['issuer']}", key=f"cert_pick_{c['id']}",
                      type="primary" if ss.get("cert_id") == c["id"] else "secondary",
                      on_click=go, args=("c_certs",), kwargs={"cert_id": c["id"]})
        st.markdown("#### Yours")
        mine = [c for c in db["cand_certs"] if c["candidate"] == u["email"]]
        if not mine:
            md('<p class="co-muted">None added yet.</p>')
        for cc in mine:
            name = certs.get(cc["cert_id"], {}).get("name", cc["cert_id"])
            md(f'<div class="co-line">{esc(name)}</div>'
               f'<div class="co-small">{esc(cc["status"])} · ref {esc(cc["reference"])}</div>')
            if cc["status"] != "Verified":
                st.button("Simulate issuer verification (demo)", key=f"ccverify_{cc['id']}",
                          on_click=simulate_cert_verify_cb, args=(cc["id"],))
    with right:
        c = certs.get(ss.get("cert_id"))
        if not c:
            md('<p class="co-muted">Select a course or certification to see who offers it, the skills it builds, '
               'and the job categories and postings that ask for it.</p>')
            return
        md(f'<div class="cert-head">{provider_badge(c, 28)}</div>'
           f'<div class="co-h" style="font-size:1.6rem">{esc(c["name"])}</div>'
           f'<div class="cert-tags"><span>{esc(c.get("kind", "Certification"))}</span>'
           f'<span>{esc(c.get("subject", ""))}</span></div>')
        st.write(c["description"])
        sectors = c.get("sectors", c.get("industries", []))
        rows = [("Subject", c.get("subject", "—")), ("Offered by", c["issuer"]),
                ("Job categories", ", ".join(sectors)), ("Skills it builds", ", ".join(c.get("skills", [])) or "—"),
                ("Format", c.get("format", "—")), ("Requirements", "; ".join(c["requirements"])),
                ("Estimated cost", c["cost"]), ("Estimated time", c["duration"]), ("Expiry", c["expiry"])]
        md('<table class="co-table">' + "".join(f"<tr><td style='width:32%'><b>{a}</b></td><td>{esc(b)}</td></tr>"
                                              for a, b in rows) + "</table>")
        md(f'<p class="cert-links"><a href="{esc(c["url"])}" target="_blank" rel="noopener">Go to the course ↗</a>'
           f'<a href="{esc(c.get("provider_url", c["url"]))}" target="_blank" rel="noopener">'
           f'Visit {esc(c["issuer"])} ↗</a></p>'
           f'<p class="co-small">Costs and times are estimates only — confirm with the provider.</p>')
        st.markdown("#### Roles that require it")
        jobs = [j for j in active_jobs(db) if c["id"] in j["required_certs"] + j["preferred_certs"]]
        if not jobs:
            md('<p class="co-muted">No open roles list this as a requirement right now.</p>')
        for j in jobs:
            x, y = st.columns([4, 1])
            need = "Required" if c["id"] in j["required_certs"] else "Preferred"
            x.markdown(f'<div class="co-line">{esc(j["title"])} · {esc(company_name(db, j["company_id"]))} · {need}</div>',
                       unsafe_allow_html=True)
            y.button("View", key=f"certjob_{c['id']}_{j['id']}", on_click=go, args=("c_job",), kwargs={"job_id": j["id"]})
        builds = [j for j in active_jobs(db) if j not in jobs
                  and set(c.get("skills", [])) & set(j["required_skills"] + j["preferred_skills"])]
        if builds:
            st.markdown("#### Roles asking for skills it builds")
            for j in builds:
                x, y = st.columns([4, 1])
                overlap = [s for s in c["skills"] if s in j["required_skills"] + j["preferred_skills"]]
                x.markdown(f'<div class="co-line">{esc(j["title"])} · {esc(company_name(db, j["company_id"]))}</div>'
                           f'<div class="co-small">{esc(", ".join(overlap))}</div>', unsafe_allow_html=True)
                y.button("View", key=f"certskill_{c['id']}_{j['id']}", on_click=go, args=("c_job",),
                         kwargs={"job_id": j["id"]})
        st.markdown("#### Add this qualification")
        if any(cc["candidate"] == u["email"] and cc["cert_id"] == c["id"] for cc in db["cand_certs"]):
            md('<p class="co-muted">Already submitted. See status on the left.</p>')
        else:
            x, y = st.columns(2)
            x.text_input("Credential / certificate number", key=f"cert_ref_{c['id']}")
            y.date_input("Date issued", value=date.today(), key=f"cert_issued_{c['id']}")
            st.file_uploader("Certificate document (optional)", key=f"cert_file_{c['id']}")
            st.button("Submit for verification", key=f"cert_submit_{c['id']}", type="primary", on_click=upload_cert_cb,
                      args=(c["id"],))


def page_c_payments(db, u) -> None:
    header("Payments", "Sprint stipends. Paid for eligible submissions regardless of the hiring decision.",
           eyebrow="Payments")
    md('<div class="co-sim">Simulated — no real money moves in this prototype</div>')
    pays = sorted([p for p in db["payments"].values() if p["candidate"] == u["email"]],
                  key=lambda p: p["created"], reverse=True)
    m = st.columns(3)
    m[0].metric("Total earned", money(sum(p["amount"] for p in pays if p["status"] == "Paid")))
    m[1].metric("Pending", money(sum(p["amount"] for p in pays if p["status"] == "Authorized")))
    m[2].metric("Payments", len(pays))
    if not pays:
        st.info("No payments yet. Stipends appear here once you submit a sprint.")
        return
    md('<table class="co-table"><tr><th>Date</th><th>Description</th><th>Company</th><th>Amount</th><th>Status</th>'
       '<th>Reference</th></tr>' + "".join(
        f"<tr><td>{fmt_d(p['created'])}</td><td>{esc(p['description'])}</td><td>{esc(company_name(db, p['company_id']))}</td>"
        f"<td>{esc(money(p['amount'], p['currency']))}</td><td>{'Paid' if p['status'] == 'Paid' else 'Authorised — pending release'}</td>"
        f"<td class='co-mono'>{p['id']}</td></tr>" for p in pays) + "</table>")
    for p in pays:
        text = "\n".join(["CARRYOVER PAYMENT RECEIPT — SIMULATED", f"Reference: {p['id']}",
                          f"Description: {p['description']}", f"Payer: {company_name(db, p['company_id'])}",
                          f"Amount: {money(p['amount'], p['currency'])}", f"Status: {p['status']}",
                          f"Created: {fmt_dt(p['created'])}", f"Paid: {fmt_dt(p['paid_at'])}"])
        st.download_button(f"Receipt {p['id']}", text, file_name=f"{p['id']}.txt", key=f"dl_pay_{p['id']}")


# ──────────────────────────────────────────────────────────── employer pages
def company_apps(db, cid):
    return [a for a in db["applications"].values() if db["jobs"][a["job_id"]]["company_id"] == cid]


def page_e_overview(db, u, co) -> None:
    jobs = [j for j in db["jobs"].values() if j["company_id"] == co["id"]]
    live = [j for j in jobs if j in active_jobs(db)]
    sprints = [s for s in db["sprints"].values() if s["company_id"] == co["id"]]
    apps = company_apps(db, co["id"])
    awaiting = [p for p in db["participants"].values() if p["sprint_id"] in {s["id"] for s in sprints}
                and p["status"] == "SUBMITTED" and p["id"] not in db["evaluations"]]
    awaiting_cards = [a for a in apps if a["method"] != "sprint" and a["status"] == "UNDER_REVIEW"]
    spend = sum(s["stipend"] * s["participant_limit"] + PLATFORM_FEE_PER_SEAT * s["participant_limit"]
                for s in sprints if s["funding"] == "FUNDED")
    waiting = len(awaiting) + len(awaiting_cards)
    seats = sum(sprint_seats_left(db, s) for s in sprints if s['funding'] == 'FUNDED' and db['jobs'][s['job_id']] in live)
    with st.container(key='homegrid'):
        left, middle, right = st.columns([24, 59, 27])
        with left:
            profile_pane(u, co)
            with st.container(key='shortcuts', gap=None):
                st.button('Launch paid sprint', key='eo_sprint', width='stretch', icon=':material/timer:',
                          on_click=wizard_start, args=(True,))
                shortcut('Job listings', 'livejobs', 'work', 'e_jobs')
                shortcut('Billing', 'billing', 'receipt_long', 'e_billing')
            with st.container(key='ledger'):
                ledger('Hiring activity', [('Active listings', len(live)), ('Open sprint seats', seats),
                                          ('Pending reveals', sum(a['status'] == 'REVEAL_PENDING' for a in apps)),
                                          ('Interviews', sum(a['status'] == 'INTERVIEW' for a in apps)),
                                          ('Hires', sum(a['status'] == 'HIRED' for a in apps))])
        with middle:
            welcome(u, company=True)
            with st.container(horizontal=True, vertical_alignment='center', key='feedtitle'):
                st.html(f'<h2>Awaiting review <span>{waiting}</span></h2>')
                st.button('Review candidates', key='eo_review', icon=':material/arrow_forward:',
                          icon_position='right', on_click=go, args=('e_candidates',))
            with st.container(key='reviewqueue'):
                if not waiting:
                    st.info('No work waiting for review. New submissions will appear here.')
                for item in (awaiting + awaiting_cards)[:5]:
                    sprint = db['sprints'].get(item.get('sprint_id'))
                    job = db['jobs'][sprint['job_id'] if sprint else item['job_id']]
                    method = 'Sprint submission' if sprint else item['method'].replace('_', ' ').title()
                    st.html(f'<div class="job-stack"><div class="anonymous">{esc(item["alias"][:1])}</div><div>'
                            f'<div class="job-co">{esc(method)} · {esc(job["title"])}</div><h3>Candidate {esc(item["alias"])}</h3>'
                            f'<div class="job-loc">Blind review · Decide by {fmt_d(job["decision_deadline"])}</div></div></div>')
            with st.container(horizontal=True, vertical_alignment='center', key='liveheading'):
                st.html('<h2>Active listings</h2>')
                st.button('Manage jobs', key='manage', on_click=go, args=('e_jobs',))
            if not live:
                st.info('No open jobs yet. Create your first listing above.')
            for job in live:
                n = sum(a['job_id'] == job['id'] and a['status'] in ACTIVE_APP for a in apps)
                with st.container(key='feedjob_' + job['id']):
                    md(f'<div class="job-stack">{company_mark(co)}<div><div class="job-co">{esc(co["name"])}'
                            f'{CHECK if co["verified"] else ""}</div><h3>{esc(job["title"])}</h3>'
                            f'<div class="job-loc">{n} active application{"s" if n != 1 else ""} · {esc(salary(job))}</div></div></div>')
        with right:
            agenda(db, apps, live, employer=True)
            with st.container(key='proofnote', gap=None):
                ledger('Company record', [('Sprint funding', money(spend)), ('On-time decisions', f'{co["on_time"]} / {co["decisions"]}' if co['decisions'] else 'New')])
                st.caption('Simulated funding · Includes fees')
                st.button('View billing', key='overview_bill', on_click=go, args=('e_billing',))


def page_e_jobs(db, u, co) -> None:
    header("Job Listings", "Listings expire after 14 days unless renewed on the basis of real hiring activity.",
           eyebrow="Listings")
    st.button("Create Job Listing", key="ej_create", type="primary", on_click=wizard_start, args=(False,))
    jobs = sorted([j for j in db["jobs"].values() if j["company_id"] == co["id"]], key=lambda j: j["posted"], reverse=True)
    query = st.session_state.get('f_q', '').strip().casefold()
    jobs = [j for j in jobs if query in job_terms(db, j)]
    if not jobs:
        st.info('No listings match your search.' if query else 'No listings yet.')
    live_ids = {j["id"] for j in active_jobs(db)}
    for j in jobs:
        n = sum(1 for a in db["applications"].values() if a["job_id"] == j["id"])
        state = "Live" if j["id"] in live_ids else ("Closed" if j["status"] == "Closed" else "Expired")
        with st.container(border=True):
            x, y = st.columns([4, 1.6])
            x.markdown(f'<div class="co-title">{esc(j["title"])}</div>'
                       f'<div class="co-muted">{state} · {n} application{"s" if n != 1 else ""} · {esc(salary(j))} · '
                       f'apply by {fmt_d(j["application_deadline"])} · decide by {fmt_d(j["decision_deadline"])} · '
                       f'expires {fmt_d(j["expires_at"])}</div>', unsafe_allow_html=True)
            with y:
                if state == "Live":
                    st.button("Close listing", key=f"close_{j['id']}", on_click=job_close_cb, args=(j["id"],))
                active = has_recent_activity(db, j)
                st.button("Renew 14 days", key=f"renew_{j['id']}", disabled=not active, on_click=job_renew_cb,
                          args=(j["id"],), help=None if active else "Renewal needs a review or decision in the last 14 days.")


def page_e_job_new(db, u, co) -> None:
    ss = st.session_state
    step = ss.get("job_step", 1)
    draft = ss.setdefault("job_draft", {})
    st.button("← Job Listings", key="jn_back_list", on_click=go, args=("e_jobs",))
    names = ["Job information", "Qualifications", "Hiring process", "Review and publish"]
    header("Create job listing", f"Step {step} of 4 · {names[step - 1]}", eyebrow=co["name"])
    md('<div class="co-small">' + " → ".join(f"<b>{n}</b>" if i + 1 == step else n for i, n in enumerate(names)) + "</div>")
    hair()
    defaults = {"jn_title": "", "jn_desc": "", "jn_resp": "", "jn_loc": co.get("location", ""), "jn_mode": "Hybrid",
                "jn_type": "Full-time", "jn_smin": 50000, "jn_smax": 60000, "jn_owner": u["name"], "jn_req": [],
                "jn_pref": [], "jn_rcert": [], "jn_pcert": [], "jn_accept": [], "jn_sprint": False,
                "jn_tpl": "dispatch-v1", "jn_seats": 5, "jn_stipend": 100,
                "jn_appdl": date.today() + timedelta(days=10), "jn_decdl": date.today() + timedelta(days=17),
                "jn_ai": "AI assistants may be used to draft text. Reasoning must be your own.", "jn_confirm": False,
                "jn_fund": False}
    for k in WIZ_STEPS[step]:
        if k not in ss:
            ss[k] = draft.get(k, defaults[k])
    assessments = db["assessments"]
    if step == 1:
        a, b = st.columns(2, gap="large")
        with a:
            st.text_input("Job title", key="jn_title")
            st.text_area("Description", key="jn_desc", height=120)
            st.text_area("Responsibilities (one per line)", key="jn_resp", height=120)
        with b:
            st.text_input("Location", key="jn_loc")
            st.selectbox("Work mode", WORK_MODES, key="jn_mode")
            st.selectbox("Employment type", EMPLOYMENT, key="jn_type")
            c1, c2 = st.columns(2)
            c1.number_input("Salary min (CAD)", min_value=0, step=1000, key="jn_smin")
            c2.number_input("Salary max (CAD)", min_value=0, step=1000, key="jn_smax")
            st.text_input("Internal hiring owner", key="jn_owner")
    elif step == 2:
        a, b = st.columns(2, gap="large")
        with a:
            st.multiselect("Required skills", SKILL_CATALOG, key="jn_req")
            st.multiselect("Preferred skills", SKILL_CATALOG, key="jn_pref")
        with b:
            ids = list(db["certifications"])
            st.multiselect("Required certifications", ids, key="jn_rcert", format_func=lambda i: db["certifications"][i]["name"])
            st.multiselect("Preferred certifications", ids, key="jn_pcert", format_func=lambda i: db["certifications"][i]["name"])
            st.multiselect("Accepted assessments / Proof Cards", list(assessments), key="jn_accept",
                           format_func=lambda i: f"{assessments[i]['title']} {assessments[i]['version']}",
                           help="Candidates holding these Proof Cards can apply without repeating the assessment.")
    elif step == 3:
        a, b = st.columns(2, gap="large")
        with a:
            st.checkbox("Run a paid sprint for this role", key="jn_sprint")
            st.selectbox("Challenge template", list(assessments), key="jn_tpl",
                         format_func=lambda i: f"{assessments[i]['title']} {assessments[i]['version']}",
                         disabled=not ss.get("jn_sprint"))
            c1, c2 = st.columns(2)
            c1.number_input("Participants", min_value=1, max_value=20, key="jn_seats", disabled=not ss.get("jn_sprint"))
            c2.number_input("Stipend per participant (CAD)", min_value=0, step=10, key="jn_stipend",
                            disabled=not ss.get("jn_sprint"))
            tpl = assessments.get(ss.get("jn_tpl"))
            if tpl and ss.get("jn_sprint"):
                md(f'<p class="co-small">Duration {tpl["duration_min"] // 60}h {tpl["duration_min"] % 60:02d}m · '
                   f'Curveball at {tpl["curveball_offset_min"]} min · rubric locked {fmt_d(tpl["locked_at"])}</p>')
        with b:
            st.date_input("Application deadline", key="jn_appdl")
            st.date_input("Decision deadline", key="jn_decdl")
            st.text_area("AI usage policy shown to candidates", key="jn_ai", height=90)
    else:
        d = dict(draft)
        seats, stipend = int(d.get("jn_seats", 5)), int(d.get("jn_stipend", 100))
        rows = [("Title", d.get("jn_title")), ("Location", f"{d.get('jn_loc')} · {d.get('jn_mode')} · {d.get('jn_type')}"),
                ("Salary", f"${int(d.get('jn_smin', 0)):,} – ${int(d.get('jn_smax', 0)):,} CAD"),
                ("Hiring owner", d.get("jn_owner")), ("Required skills", ", ".join(d.get("jn_req", [])) or "None"),
                ("Required certifications", ", ".join(db["certifications"][x]["name"] for x in d.get("jn_rcert", [])) or "None"),
                ("Accepted Proof Cards", ", ".join(f"{assessments[x]['title']} {assessments[x]['version']}"
                                                   for x in d.get("jn_accept", [])) or "None"),
                ("Deadlines", f"Apply by {fmt_d(d.get('jn_appdl'))} · decide by {fmt_d(d.get('jn_decdl'))}")]
        if d.get("jn_sprint"):
            tpl = assessments[d.get("jn_tpl") or "dispatch-v1"]
            rows.append(("Paid sprint", f"{tpl['title']} {tpl['version']} · {seats} seats × {money(stipend)}"))
            rows.append(("Estimated cost", f"{money(seats * stipend)} stipends + {money(seats * PLATFORM_FEE_PER_SEAT)} "
                                           f"hosting = {money(seats * (stipend + PLATFORM_FEE_PER_SEAT))}"))
        md('<table class="co-table">' + "".join(f"<tr><td style='width:30%'><b>{a}</b></td><td>{esc(b)}</td></tr>"
                                              for a, b in rows) + "</table>")
        if not co["verified"]:
            st.warning("Your company is not verified yet. Publishing is blocked until verification (Company Profile).")
        st.checkbox("I confirm the requirements and assessment criteria. Rubrics cannot change after review begins.",
                    key="jn_confirm")
        if d.get("jn_sprint"):
            st.checkbox(f"Fund {money(seats * (stipend + PLATFORM_FEE_PER_SEAT))} now (simulated payment)", key="jn_fund")
    hair()
    a, b, _ = st.columns([1, 1.3, 5])
    if step > 1:
        a.button("Back", key="jn_prev", on_click=wizard_back)
    if step < 4:
        b.button("Continue", key="jn_next", type="primary", on_click=wizard_next)
    else:
        b.button("Publish listing", key="jn_publish", type="primary", on_click=wizard_publish)


def page_e_sprints(db, u, co) -> None:
    ss = st.session_state
    header("Sprints", "Paid, standardised challenges. Funded before they open; rubrics locked before they start.",
           eyebrow="Sprints")
    t = st.tabs(["Your sprints", "Sprint Builder", "Templates"])
    with t[0]:
        sprints = [s for s in db["sprints"].values() if s["company_id"] == co["id"]]
        if not sprints:
            md('<p class="co-muted">No sprints yet. Launch one from a new job listing.</p>')
        for s in sprints:
            a = db["assessments"][s["assessment_id"]]
            parts = [p for p in db["participants"].values() if p["sprint_id"] == s["id"]]
            subs = [p for p in parts if p["status"] == "SUBMITTED"]
            evals = [p for p in subs if p["id"] in db["evaluations"]]
            if s["funding"] != "FUNDED":
                status = "Awaiting funding"
            elif subs and len(evals) == len(subs) and not any(p["status"] in ("ENROLLED", "STARTED") for p in parts):
                status = "Completed"
            elif subs:
                status = "Under review"
            elif any(p["status"] == "STARTED" for p in parts):
                status = "In progress"
            else:
                status = "Open"
            with st.container(border=True):
                x, y = st.columns([4, 1.5])
                x.markdown(f'<div class="co-title">{esc(a["title"])} {esc(a["version"])}</div>'
                           f'<div class="co-muted">{esc(db["jobs"][s["job_id"]]["title"])} · {status} · '
                           f'{len(parts)}/{s["participant_limit"]} enrolled · {len(subs)} submitted · {len(evals)} evaluated · '
                           f'{esc(money(s["stipend"]))} per seat</div>', unsafe_allow_html=True)
                with y:
                    if s["funding"] != "FUNDED":
                        st.button("Fund (simulated)", key=f"fund_{s['id']}", type="primary", on_click=fund_sprint_cb,
                                  args=(s["id"],))
                    else:
                        st.button("Review", key=f"sp_review_{s['id']}", on_click=go, args=("e_candidates",),
                                  kwargs={f"rv_sprint_{co['id']}": s["id"]})
    with t[1]:
        md('<p class="co-small">Templates are versioned and locked when saved, so every participant sees the same '
           'conditions and criteria cannot change after review begins.</p>')
        a, b = st.columns(2, gap="large")
        with a:
            st.text_input("Challenge title", key="sb_title")
            st.selectbox("Industry", INDUSTRIES, key="sb_industry")
            st.text_area("Scenario", key="sb_scenario", height=110)
            st.text_area("Required deliverables (one per line)", key="sb_deliverables", height=90)
            st.text_area("Provided resources (shared as a text file)", key="sb_resources", height=90)
            st.text_input("Skills demonstrated (comma-separated)", key="sb_skills")
        with b:
            c1, c2 = st.columns(2)
            c1.number_input("Time limit (minutes)", min_value=15, max_value=480, value=120, step=15, key="sb_duration")
            c2.number_input("Curveball trigger (minute)", min_value=1, max_value=479, value=60, step=5, key="sb_trigger")
            st.text_area("Curveball event", key="sb_curveball", height=80)
            st.text_input("Allowed tools", key="sb_tools")
            st.text_input("AI usage policy", key="sb_ai")
        md('<div class="co-label" style="margin-top:.6rem">Evaluation rubric</div>')
        preset = [("Problem-solving", 30), ("Accuracy", 25), ("Adaptability", 20), ("Communication", 15), ("Time management", 10)]
        total = 0
        for i in range(RUBRIC_ROWS):
            x, y = st.columns([3, 1])
            x.text_input(f"Criterion {i + 1}", value=preset[i][0], key=f"sb_rn_{i}")
            y.number_input("Weight %", min_value=0, max_value=100, value=preset[i][1], step=5, key=f"sb_rw_{i}")
            total += int(ss.get(f"sb_rw_{i}", preset[i][1]))
        md(f'<div class="co-line">Total: <b>{total}%</b> {"✓" if total == 100 else "— must equal 100%"}</div>')
        st.button("Lock rubric & save template", key="sb_save", type="primary", on_click=sprint_builder_cb)
    with t[2]:
        for a in db["assessments"].values():
            owner = "Carryover standard" if a["created_by"] == "carryover" else company_name(db, a["created_by"])
            md(f'<div class="co-title" style="margin-top:1rem">{esc(a["title"])} {esc(a["version"])}</div>'
               f'<div class="co-small">{esc(owner)} · {a["duration_min"]} min · Curveball at {a["curveball_offset_min"]} min · '
               f'locked {fmt_d(a["locked_at"])}</div>')
            md(rubric_table(a["rubric"]))


def review_column(db, p, a) -> None:
    pid = p['id']
    app = db['applications'][p['application_id']]
    v = anon_submission(p, revealed=bool(identity(db, app)))
    ev = db["evaluations"].get(pid)
    final = bool(ev and ev.get("finalized"))
    with st.container(border=True):
        md(f'<div class="co-title">Candidate {esc(v["alias"])}</div>'
           f'<div class="co-small">Submitted {fmt_dt(v["submitted_at"])} · {esc(STATUS_LABEL[app["status"]])}</div>')
        hair()
        md('<div class="co-label">Original plan — before the Curveball</div>')
        md(f'<div class="co-pre">{esc_multiline(v["original"])}</div>')
        md('<div class="co-label">Revised solution</div>')
        md(f'<div class="co-pre">{esc_multiline(v["revised"])}</div>')
        md('<div class="co-label">Explanation</div>')
        md(f'<div class="co-pre">{esc_multiline(v["explanation"])}</div>')
        if v["links"]:
            md('<div class="co-label">Supporting links</div>')
            md(f'<div class="co-pre">{esc_multiline(v["links"])}</div>')
        for i, f in enumerate(v["files"]):
            try:
                data = store().get_file(f["path"])
            except Exception:
                data = None
            if data is not None:
                st.download_button(f"{f['label']} · {f['size'] // 1024 or 1} KB", data, file_name=f["label"].replace(" ", "-").lower(),
                                   key=f"att_{pid}_{i}")
        hair()
        md('<div class="co-label">Rubric scoring (1–5)</div>')
        scores = []
        for i, c in enumerate(a["rubric"]):
            val = ev["scores"][i] if ev else 3
            scores.append(st.select_slider(f"{c['name']} · {c['weight']}%", options=[1, 2, 3, 4, 5], value=val,
                                           key=f"score_{pid}_{i}", disabled=final))
        md(f'<div class="co-line">Weighted score: <b>{weighted_score(a["rubric"], scores)} / 100</b></div>')
        if f"fb_{pid}" not in st.session_state:
            st.session_state[f"fb_{pid}"] = ev["feedback"] if ev else ""
        st.text_area("Constructive feedback (shared with the candidate)", key=f"fb_{pid}", height=90, disabled=final)
        if not final:
            st.button("Finalise evaluation", key=f"finalize_{pid}", type="primary", on_click=finalize_eval_cb, args=(pid,),
                      help="Issues the Proof Card and releases the stipend. Scores cannot be edited afterwards.")
        else:
            md('<div class="co-small">Evaluation final · Proof Card issued · stipend released</div>')
            decision_buttons(db, app)


def decision_buttons(db, app) -> None:
    if app["status"] in ("UNDER_REVIEW", "APPLIED"):
        x, y = st.columns(2)
        x.button("Shortlist", key=f"shortlist_{app['id']}", type="primary", on_click=decide_cb, args=(app["id"], "SHORTLISTED"))
        y.button("Not selected", key=f"reject_{app['id']}", on_click=decide_cb, args=(app["id"], "NOT_SELECTED"))
    else:
        md(f'<div class="co-line">Decision: <b>{esc(STATUS_LABEL[app["status"]])}</b></div>')


def page_e_candidates(db, u, co) -> None:
    header("Candidates", "Blind review. Names, photos, schools, employers and past outcomes are withheld by the "
           "server until both sides agree to reveal.", eyebrow="Review")
    t = st.tabs(["Blind sprint review", "Proof Card applications", "Pipeline"])
    with t[0]:
        sprints = [s for s in db["sprints"].values() if s["company_id"] == co["id"]]
        if not sprints:
            md('<p class="co-muted">No sprints for this company.</p>')
        else:
            ids = [s["id"] for s in sprints]
            key = f"rv_sprint_{co['id']}"
            if st.session_state.get(key) not in ids:
                st.session_state[key] = ids[0]
            sid = st.selectbox("Sprint", ids, key=key, format_func=lambda i: (
                f"{db['assessments'][db['sprints'][i]['assessment_id']]['title']} — {db['jobs'][db['sprints'][i]['job_id']]['title']}"))
            s = db["sprints"][sid]
            a = db["assessments"][s["assessment_id"]]
            md(f'<p class="co-small">Rubric locked {fmt_d(a["locked_at"])} · criteria cannot be changed after review begins.</p>')
            subs = [p for p in db["participants"].values() if p["sprint_id"] == sid and p["status"] == "SUBMITTED"]
            working = sum(1 for p in db["participants"].values() if p["sprint_id"] == sid and p["status"] in ("ENROLLED", "STARTED"))
            if working:
                md(f'<p class="co-muted">{working} participant{"s" if working != 1 else ""} still working.</p>')
            if not subs:
                md('<p class="co-muted">No submissions yet.</p>')
            subs.sort(key=lambda p: p["alias"])
            for i in range(0, len(subs), 2):
                cols = st.columns(2, gap="large")
                for col, p in zip(cols, subs[i:i + 2]):
                    with col:
                        review_column(db, p, a)
    with t[1]:
        apps = [x for x in company_apps(db, co["id"]) if x["method"] in ("proof_card", "direct")]
        if not apps:
            md('<p class="co-muted">No Proof Card or direct applications yet.</p>')
        md('<p class="co-small">You see only the approved evidence on each card. Previous hiring outcomes are never shared.</p>')
        for app in sorted(apps, key=lambda x: x["applied_at"], reverse=True):
            job = db["jobs"][app["job_id"]]
            with st.container(border=True):
                md(f'<div class="co-title">Candidate {esc(app["alias"])}</div>'
                   f'<div class="co-small">{esc(job["title"])} · applied {fmt_d(app["applied_at"])} via '
                   f'{esc(app["method"].replace("_", " "))}</div>')
                if app["method"] == "proof_card":
                    share = db["shares"].get(app["share_id"])
                    card = db["proof_cards"].get(app["proof_card_id"])
                    if (not share_active(share) or not card or card.get('revoked_at')
                            or share['company_id'] != co['id'] or share['proof_card_id'] != card['id']
                            or app['candidate'] != card['candidate']):
                        md('<p class="co-muted">The candidate has revoked access to this evidence.</p>')
                    else:
                        hair()
                        md(f'<div class="co-label co-ok">{esc(card["verification_status"])} · {esc(card["assessment"])} · '
                           f'{esc(card["id"])}</div><div class="co-title" style="margin-top:.3rem">{esc(card["title"])}</div>')
                        md("".join(f'<div class="co-line">✓ {esc(s)}</div>' for s in card["skills"]))
                        md(f'<div class="co-line" style="margin-top:.4rem">{esc(card["evidence_summary"])}</div>')
                        md(rubric_table(card["rubric"], with_scores=True))
                        md('<div class="co-label">Approved evidence — final plan</div>')
                        md(f'<div class="co-pre">{esc_multiline(card["approved_evidence"]["plan"])}</div>')
                else:
                    cand = db["users"].get(app["candidate"], {})
                    verified = [db["certifications"][c["cert_id"]]["name"] for c in db["cand_certs"]
                                if c["candidate"] == app["candidate"] and c["status"] == "Verified"]
                    md(f'<div class="co-line">Issuer-verified certifications: {esc(", ".join(verified) or "None")}</div>'
                       f'<div class="co-line">Skills: {esc(", ".join(s["name"] + " (" + s["label"] + ")" for s in cand.get("skills", [])) or "None listed")}</div>')
                decision_buttons(db, app)
    with t[2]:
        apps = [x for x in company_apps(db, co["id"]) if x["status"] in PIPELINE]
        if not apps:
            md('<p class="co-muted">Shortlisted candidates appear here.</p>')
        for app in sorted(apps, key=lambda x: PIPELINE.index(x["status"])):
            job = db["jobs"][app["job_id"]]
            who = identity(db, app)
            aid = app["id"]
            with st.container(border=True):
                x, y = st.columns([3, 2])
                title = who["name"] if who else f"Candidate {app['alias']}"
                x.markdown(f'<div class="co-title">{esc(title)}</div><div class="co-small">{esc(job["title"])} · '
                           f'{esc(STATUS_LABEL[app["status"]])}</div>', unsafe_allow_html=True)
                if who:
                    y.markdown(f'<div class="co-line">{esc(who["email"])}</div><div class="co-small">{esc(who["location"])}</div>',
                               unsafe_allow_html=True)
                    if aid in conversations.contacts(db, u, co['id']):
                        message_button(u, aid, aid)
                rv = db["reveals"].get(aid)
                if app["status"] == "SHORTLISTED":
                    if rv and rv["status"] == "DECLINED":
                        md('<p class="co-muted">The candidate declined to reveal their identity.</p>')
                    else:
                        st.button("Request mutual reveal", key=f"reveal_{aid}", type="primary", on_click=request_reveal_cb,
                                  args=(aid,))
                elif app["status"] == "REVEAL_PENDING":
                    md('<p class="co-muted">Waiting for the candidate to consent.</p>')
                elif app["status"] == "REVEALED":
                    c1, c2, c3 = st.columns(3)
                    c1.date_input("Interview date", value=date.today() + timedelta(days=3), key=f"iv_date_{aid}")
                    c2.time_input("Time", value=time(10, 0), key=f"iv_time_{aid}")
                    c3.selectbox("Format", ["Video call", "Phone call", "In person"], key=f"iv_fmt_{aid}")
                    st.text_input("Note to candidate (optional)", key=f"iv_note_{aid}")
                    st.button("Send interview invitation", key=f"invite_{aid}", type="primary", on_click=invite_cb, args=(aid,))
                elif app["status"] == "INTERVIEW":
                    iv = db["interviews"].get(aid, {})
                    md(f'<div class="co-line">Interview {esc(fmt_d(iv.get("date")))} at {esc(iv.get("time"))} · '
                       f'{esc(iv.get("format"))} · <b>{esc(iv.get("status", "").title())}</b></div>')
                    if iv.get("status") == "ACCEPTED":
                        st.button("Extend offer", key=f"offer_{aid}", type="primary", on_click=offer_cb, args=(aid, "OFFERED"))
                elif app["status"] == "OFFERED":
                    st.button("Mark as hired", key=f"hire_{aid}", type="primary", on_click=offer_cb, args=(aid, "HIRED"))


def page_e_company(db, u, co) -> None:
    ss = st.session_state
    cid = co["id"]
    header("Company Profile", "Verified companies can publish listings and fund sprints.", eyebrow=co["name"])
    md(label("Verified employer" if co["verified"] else "Verification pending", co["verified"]))
    if not co["verified"]:
        md('<p class="co-small">In production an administrator checks your registration number and business domain.</p>')
        st.button("Simulate administrator verification (demo)", key="co_verify", on_click=verify_company_cb)
    defaults = {f"cp_name_{cid}": co["name"], f"cp_site_{cid}": co["website"], f"cp_ind_{cid}": co["industry"],
                f"cp_size_{cid}": co["size"], f"cp_loc_{cid}": co.get("location", ""), f"cp_desc_{cid}": co.get("description", "")}
    for k, v in defaults.items():
        if k not in ss:
            ss[k] = v
    if ss[f"cp_ind_{cid}"] not in INDUSTRIES:
        ss[f"cp_ind_{cid}"] = "Other"
    if ss[f"cp_size_{cid}"] not in SIZES:
        ss[f"cp_size_{cid}"] = SIZES[0]
    a, b = st.columns(2, gap="large")
    with a:
        st.text_input("Company name", key=f"cp_name_{cid}")
        st.text_input("Website", key=f"cp_site_{cid}")
        st.text_input("Location", key=f"cp_loc_{cid}")
    with b:
        st.selectbox("Industry", INDUSTRIES, key=f"cp_ind_{cid}")
        st.selectbox("Company size", SIZES, key=f"cp_size_{cid}")
        st.text_area("Description", key=f"cp_desc_{cid}", height=90)
    st.button("Save company profile", key="co_save", type="primary", on_click=save_company_cb)
    rule()
    st.markdown("### Team members")
    for m in co.get("members", []):
        mu = db["users"].get(m, {})
        md(f'<div class="co-line">{esc(mu.get("name", m))} · {esc(mu.get("title", ""))} · {esc(m)}</div>')


def page_e_billing(db, u, co) -> None:
    header("Billing", "Proposed pilot pricing. Nothing is charged in this prototype.", eyebrow=co["name"])
    md('<div class="co-sim">Simulated</div>')
    md('<div class="co-line" style="margin-top:.6rem"><b>Plan:</b> Recruiter · $19.99 CAD / month (not billed)</div>')
    sprints = [s for s in db["sprints"].values() if s["company_id"] == co["id"]]
    if not sprints:
        st.info("No sprint funding yet.")
        return
    rows = []
    for s in sprints:
        a = db["assessments"][s["assessment_id"]]
        stip = s["stipend"] * s["participant_limit"]
        fee = PLATFORM_FEE_PER_SEAT * s["participant_limit"]
        released = sum(p["amount"] for p in db["payments"].values() if p["sprint_id"] == s["id"] and p["status"] == "Paid")
        rows.append(f"<tr><td>{esc(a['title'])} {esc(a['version'])}</td><td>{esc(db['jobs'][s['job_id']]['title'])}</td>"
                    f"<td>{esc(money(stip))}</td><td>{esc(money(fee))}</td><td>{esc(money(stip + fee))}</td>"
                    f"<td>{esc(money(released))}</td><td>{'Funded' if s['funding'] == 'FUNDED' else 'Awaiting funding'}</td></tr>")
    md('<table class="co-table"><tr><th>Sprint</th><th>Role</th><th>Stipends</th><th>Hosting fee</th><th>Total</th>'
       '<th>Released to candidates</th><th>Status</th></tr>' + "".join(rows) + "</table>")


# ──────────────────────────────────────────────────────────── shell & routing
PORTRAITS = {'candidate@carryover.demo': 'jordan', 'employer@carryover.demo': 'avery'}
PARENT = {'c_job': 'c_opps', 'c_sprint': 'c_sprints', 'e_job_new': 'e_jobs', 'c_saved': 'c_opps'}


def job_terms(db, job):
    return ' '.join([job['title'], company_name(db, job['company_id']), job['location'], job['work_mode'],
                     *job['required_skills'], *job['preferred_skills']]).casefold()


def find_jobs(cand):
    go('c_opps' if cand else 'e_jobs', opp_page=0, f_match='All')


def workbar(db, u, page, count):
    ss = st.session_state
    cand = u['role'] == 'candidate'
    prefix = 'c_' if cand else 'e_'
    tabs = [('overview', 'Home', 'home'), ('opps' if cand else 'jobs', 'Jobs', 'work'),
            ('sprints', 'Sprints', 'timer'), ('cards', 'Proof Cards', 'style') if cand else
            ('candidates', 'Candidates', 'group'), ('messages', 'Messaging', 'chat_bubble'),
            ('inbox', 'Notifications', 'notifications')]
    secondary = [('profile', 'My profile', 'person'), ('applications', 'My applications', 'assignment'),
                 ('saved', 'Saved jobs', 'bookmark_border'), ('certs', 'Certifications', 'verified'),
                 ('payments', 'Payments', 'wallet')] if cand else [
                 ('company', 'Company profile', 'apartment'), ('billing', 'Billing', 'receipt_long')]
    badges = {'inbox': sum(not m['read'] for m in alerts(db, u)), 'messages': count}
    with st.container(key='workbar', horizontal=True, vertical_alignment='center', gap=None):
        st.button('Carryover', key='wordmark', on_click=go, args=(prefix + 'overview',))
        st.text_input('Search jobs', placeholder='Search jobs, skills or cities' if cand else 'Search your listings',
                      icon=':material/search:', label_visibility='collapsed', key='f_q', on_change=find_jobs, args=(cand,))
        for slug, label_, icon in tabs:
            dest = prefix + slug
            if badges.get(slug):
                label_ += f" **{badges[slug]}**"
            st.button(label_, key='nav_' + dest, icon=f':material/{icon}:',
                      type='primary' if dest == PARENT.get(page, page) else 'secondary', on_click=go, args=(dest,))
        with st.popover('Me', key='me', on_change='rerun', icon=None if u['email'] in PORTRAITS else ':material/account_circle:'):
            with st.container(key='meactions', gap=None):
                st.html(f'<div class="person-name">{esc(u["name"])}</div>')
                ids = [c for c in u.get('companies', []) if u['email'] in db['companies'].get(c, {}).get('members', [])]
                if not cand and len(ids) > 1:
                    st.selectbox('Switch company', ids, index=ids.index(ss['company']),
                                 key='company_pick', on_change=pick_company_cb, format_func=lambda c: company_name(db, c))
                for slug, title, icon in secondary:
                    st.button(title, key='nav_' + prefix + slug, icon=f':material/{icon}:', width='stretch',
                              on_click=go, args=(prefix + slug,))
                st.button('Sign out', key='nav_signout', width='stretch', icon=':material/logout:', on_click=sign_out)
                if u['email'] in PORTRAITS:
                    with st.expander('Demo settings'):
                        st.caption('Reset deletes all accounts, conversations, uploads and hiring activity on this demo server.')
                        st.button('Reset demo data', key='reset_demo', on_click=reset_demo)





@st.fragment(run_every=4)
def watch_updates():
    # Only reload a stable dashboard or conversation when another session
    # changes a store. Never rerun a timed sprint, wizard or editor on a timer.
    source = store()
    if (source.token(), source.chat_token()) != st.session_state.get('_last_view'):
        st.rerun()


def main() -> None:
    ss = st.session_state
    db = get_db()
    release_due_payments(db)
    ss.setdefault("page", "landing")
    u = current_user(db)
    if ss.get("user") and not u:
        ss["user"] = None
    page = ss["page"]
    if not u and page not in {"landing", "explore", "opening", "guide", "signin", "signup", "verify"}:
        page = ss["page"] = "landing"
    if u and not u["onboarded"]:
        page = ss["page"] = "onboarding"
    elif u and u["role"] == "candidate" and not page.startswith("c_"):
        page = ss["page"] = "c_overview"
    elif u and u["role"] == "employer" and not page.startswith("e_"):
        page = ss["page"] = "e_overview"
    co = None
    if u and u["role"] == "employer" and u["onboarded"]:
        ids = [c for c in u.get("companies", []) if u["email"] in db["companies"].get(c, {}).get("members", [])]
        if ss.get("company") not in ids:
            ss["company"] = ids[0] if ids else None
        co = db["companies"].get(ss.get("company"))
    st.html(styles(page, PORTRAITS.get(u['email']) if u else None))
    signed_in = u and u['onboarded']
    in_chat = page.endswith('_messages')
    if signed_in:
        opened = ss.get('thread') if in_chat or ss.get('dock_open') else None
        source = store()
        chat_version = source.chat_token()
        threads, history = conversations.inbox(source, db, u, ss.get('company'), opened)
        count = sum(row['unread'] for row in threads.values())
        workbar(db, u, page, count)
    elif u:
        st.button('Sign out', key='nav_signout', on_click=sign_out)
    else:
        topbar()
    show_flash()
    if not u:
        {"landing": page_landing, "explore": page_explore, "signin": page_signin, "signup": page_signup,
         "opening": page_opening, "guide": page_guide, "verify": page_verify}[page](db)
        md('<div class="colophon"><b>Carryover</b> &nbsp; / &nbsp; Local prototype · Fictional people, companies and payments</div>')
    elif page == "onboarding":
        page_onboarding(db, u)
    elif in_chat:
        messages_page(u, threads, history)
    elif page.endswith('_inbox'):
        page_inbox(db, u)
    elif u["role"] == "candidate":
        pages = {"c_overview": page_c_overview, "c_opps": page_c_opps, "c_job": page_c_job, "c_sprints": page_c_sprints,
                 "c_sprint": page_c_sprint, "c_cards": page_c_cards, "c_profile": page_c_profile,
                 "c_certs": page_c_certs, "c_payments": page_c_payments}
        pages.update(c_saved=page_saved, c_applications=page_applications)
        pages.get(page, page_c_overview)(db, u)
    else:
        if not co:
            st.info("No company is linked to this account.")
        else:
            pages = {"e_overview": page_e_overview, "e_jobs": page_e_jobs, "e_job_new": page_e_job_new,
                     "e_sprints": page_e_sprints, "e_candidates": page_e_candidates, "e_company": page_e_company,
                     "e_billing": page_e_billing}
            pages.get(page, page_e_overview)(db, u, co)
    if signed_in and not in_chat:
        message_dock(u, threads, history, count)
    # Streamlit keeps the previous scroll position on reruns. Only reset it
    # on navigation, never on form edits or the live countdown fragment.
    if ss.get("_rendered_page") != page:
        ss["_rendered_page"] = page
        st.html("""<script>
            document.querySelector('main')?.scrollTo({top:0,behavior:'instant'});
        </script>""", unsafe_allow_javascript=True)
    save_db()
    if signed_in and (in_chat or page.endswith(('_overview', '_inbox')) or ss.get('dock_open')):
        ss['_last_view'] = (ss.get('_db_mtime'), chat_version)
        watch_updates()


main()
