"""Replays the DEMO.md click path in two headless browsers (candidate + employer) and saves a screenshot per step.

Usage: pip install playwright && playwright install chromium
       python docs/pitch/demo_rehearsal.py http://localhost:8501 out/
Start from fresh demo data (Me -> Demo settings -> Reset demo data) or the employer step will see extra rows.
"""
import sys
import os
from playwright.sync_api import sync_playwright


def settle(page, ms=1500):
    page.wait_for_timeout(300)
    try:
        page.wait_for_function("""() => !document.querySelector('[data-testid="stStatusWidget"]')""", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(ms)


def text(page, n=1500):
    t = page.inner_text('[data-testid="stMain"]')
    return ' | '.join(x.strip() for x in t.splitlines() if x.strip())[:n]

BASE = sys.argv[1]
OUT = sys.argv[2]
os.makedirs(OUT, exist_ok=True)
PLAN1 = ("Driver A: 05 Victoria Park Cafe 08:15, 01 Grand River Bakery 08:50, 02 Laurier Print 09:45, 07 11:05\n"
         "Driver B: 03 Bridgeport Pharmacy 10:10 (signature), 04 12:00, 06 cold 08:30 first, 08 13:30")
EXPL1 = "Cold order first so the refrigerated window cannot slip, then cluster stops by area to cut drive time."
PLAN2 = ("Driver A only (Driver B absent):\n08:15 06 cold order, 08:50 05 Victoria Park Cafe, 09:30 01 Grand River Bakery,\n"
         "10:20 03 Bridgeport Pharmacy (signature), 11:10 02 Laurier Print, 12:30 07, 13:40 04, 14:50 08 (late)")
EXPL2 = ("With one driver I protect the refrigerated order and the signature delivery, keep the downtown cluster together, "
         "and move order 08 to the afternoon. Message to customer 08: your delivery will arrive about 3 pm instead of noon; "
         "we are sorry, a driver is out sick today.")
log = []


def step(page, msg, shot=None):
    settle(page)
    log.append(msg)
    print('OK', msg, flush=True)
    if shot:
        page.screenshot(path=f'{OUT}/{shot}.png')


def btn(page, name, exact=False, nth=0):
    for attempt in range(4):
        try:
            page.get_by_role('button', name=name, exact=exact).nth(nth).click(timeout=8000)
            break
        except Exception:
            if attempt == 3:
                raise
            settle(page)
    settle(page)


def fill(page, label, value):
    box = page.get_by_label(label).first
    box.fill(value)
    box.press('Tab')
    settle(page)


def tab(page, name):
    page.get_by_role('tab', name=name).first.click()
    settle(page)


def nav(page, name):
    page.locator('[class*="st-key-nav_"] button', has_text=name).first.click()
    settle(page)


with sync_playwright() as pw:
    br = pw.chromium.launch()
    cand = br.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=2).new_page()
    emp = br.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=2).new_page()
    for p in (cand, emp):
        p.goto(BASE)
        settle(p, 2500)
    cand.screenshot(path=f'{OUT}/d00-landing.png')
    # 1 candidate picks a paid sprint
    btn(cand, 'Demo candidate', exact=True)
    step(cand, 'candidate home', 'd01-candidate-home')
    box = cand.get_by_placeholder('Search jobs, skills or cities')
    box.fill('Logistics Coordinator')
    box.press('Enter')
    settle(cand)
    btn(cand, 'View opportunity')
    step(cand, 'job page: salary, deadlines, stipend, rubric, response history', 'd02-job')
    btn(cand, 'Apply For Paid Sprint')
    btn(cand, 'Start Sprint')
    step(cand, 'sprint started (accelerated demo)', 'd03-sprint')
    fill(cand, 'Your plan', PLAN1)
    fill(cand, 'Explain your priorities', EXPL1)
    btn(cand, 'Save Draft')
    btn(cand, 'Release Curveball now')
    step(cand, 'curveball released', 'd04-curveball')
    fill(cand, 'Your plan', PLAN2)
    fill(cand, 'Explain your priorities', EXPL2)
    cand.get_by_text('I confirm this is my final submission.').click()
    settle(cand)
    btn(cand, 'Submit Work')
    step(cand, 'submitted, receipt shown', 'd05-receipt')
    print(text(cand, 900))
    # 2 employer reviews blind
    btn(emp, 'Demo employer', exact=True)
    step(emp, 'employer home', 'd06-employer-home')
    nav(emp, 'Candidates')
    step(emp, 'blind review', 'd07-blind-review')
    print(text(emp, 1600))
    emp.screenshot(path=f'{OUT}/d07b-blind-review-full.png', full_page=True)
    # employer scores Candidate Ochre (Jordan) and rejects: the work must survive the rejection
    fill_n = emp.get_by_label('Constructive feedback (shared with the candidate)')
    print('feedback boxes', fill_n.count())
    box = fill_n.nth(fill_n.count() - 1)
    box.fill('Protected the refrigerated order and warned the late customer clearly. Re-plan after the outage was sound.')
    box.press('Tab')
    settle(emp)
    sliders = emp.get_by_role('slider')
    total = sliders.count()
    print('sliders', total)
    for i, bump in zip(range(total - 5, total), (1, 1, 2, 2, 1)):
        for _ in range(bump):
            sliders.nth(i).focus()
            sliders.nth(i).press('ArrowRight')
            settle(emp, 400)
    n = emp.get_by_role('button', name='Finalise evaluation').count()
    btn(emp, 'Finalise evaluation', nth=n - 1)
    step(emp, 'Ochre finalised: Proof Card issued, stipend released', 'd08-finalised')
    btn(emp, 'Not selected')
    step(emp, 'Ochre not selected at Northbound', 'd09-not-selected')
    # candidate keeps the work
    nav(cand, 'Notifications')
    step(cand, 'candidate notifications after rejection', 'd10-cand-notifs')
    print(text(cand, 1200))
    nav(cand, 'Proof Cards')
    step(cand, 'Proof Card in Evidence Vault', 'd11-proof-card')
    print(text(cand, 1200))
    box = cand.get_by_placeholder('Search jobs, skills or cities')
    box.fill('Operations Coordinator')
    box.press('Enter')
    settle(cand)
    step(cand, 'search results', 'd12-search')
    btn(cand, 'View opportunity')
    step(cand, 'Harbourline job: Ready to Apply with existing proof', 'd13-ready-to-apply')
    btn(cand, 'Apply With Existing Proof')
    step(cand, 'applied with Proof Card, no new test', 'd14-applied-with-proof')
    print(text(cand, 600))
    # employer switches to Harbourline
    emp.locator('.st-key-me button').first.click()
    settle(emp, 800)
    emp.get_by_label('Switch company').first.click()
    settle(emp, 500)
    emp.get_by_role('option', name='Harbourline Distribution').first.click()
    settle(emp)
    emp.keyboard.press('Escape')
    settle(emp)
    nav(emp, 'Candidates')
    tab(emp, 'Proof Card applications')
    step(emp, 'Harbourline sees the Proof Card blind', 'd15-proofcard-application')
    print(text(emp, 1400))
    btn(emp, 'Shortlist')
    tab(emp, 'Pipeline')
    btn(emp, 'Request mutual reveal')
    step(emp, 'reveal requested', 'd16-reveal-requested')
    nav(cand, 'Notifications')
    btn(cand, 'Accept reveal')
    step(cand, 'candidate consents to reveal', 'd17-reveal-accepted')
    nav(emp, 'Candidates')
    tab(emp, 'Pipeline')
    step(emp, 'identities revealed, invite form', 'd18-revealed')
    btn(emp, 'Send interview invitation')
    step(emp, 'interview invitation sent', 'd19-invited')
    nav(cand, 'Notifications')
    step(cand, 'candidate sees interview invitation', 'd20-cand-invite')
    print(text(cand, 900))
    br.close()
