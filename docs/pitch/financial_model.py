"""Carryover financial model. Run: python docs/pitch/financial_model.py

Every number in the pitch deck and flash cards comes from this file.
Researched inputs are marked SOURCE; everything else is an ASSUMPTION we chose and must defend in Q&A.
All money is CAD unless marked USD.
"""

# ── researched inputs ──────────────────────────────────────────────────────────
CANADA_SMALL_EMPLOYERS = 1_079_188   # SOURCE: ISED, Key Small Business Statistics 2025 (Dec 2024 count, 1-99 employees)
ONTARIO_SMALL_EMPLOYERS = 410_154    # SOURCE: same table
LINKEDIN_REVENUE_FY26_USD = 19.817e9  # SOURCE: Microsoft 2026 Annual Report (FY ended June 30 2026), +11% YoY
RECRUITER_LITE_USD_MONTH = 170       # SOURCE (reported, not official): third-party 2026 pricing guides; LinkedIn publishes no list price

# ── Carryover pricing (spec §14, also what the live app shows on Billing) ─────
RECRUITER_MONTH = 19.99      # employer subscription
PLUS_MONTH = 6.99            # optional candidate upgrade; core hiring is always free for candidates
ENTERPRISE_MONTH = 39.99     # shared hiring workspace
SEATS_PER_SPRINT = 5
STIPEND = 100                # paid to EVERY candidate who submits; pass-through, never Carryover revenue
FEE_PER_SEAT = 30            # PLATFORM_FEE_PER_SEAT in app.py -> $150 hosting fee per sprint

# ── cost assumptions ──────────────────────────────────────────────────────────
SPRINT_DIRECT_COST = 60      # ASSUMPTION (spec §14): review tooling, support, payment processing on the $650 charge
SUB_DIRECT_COST_SHARE = 0.20 # ASSUMPTION: hosting, storage, support and card fees = 20% of subscription price

# ── adoption assumptions (average paying customers during the year) ───────────
YEARS = {
    'Year 1 · Waterloo Region pilot': dict(recruiters=40, enterprise=2, plus=150, sprints=60, opex=95_000),
    'Year 2 · Ontario': dict(recruiters=300, enterprise=15, plus=1_200, sprints=600, opex=260_000),
    'Year 3 · Canada': dict(recruiters=1_000, enterprise=60, plus=5_000, sprints=2_500, opex=650_000),
}


def money(x):
    return f"${x:,.0f}"


def sprint_unit():
    fee = FEE_PER_SEAT * SEATS_PER_SPRINT
    stipends = STIPEND * SEATS_PER_SPRINT
    return dict(employer_pays=fee + stipends, candidates_receive=stipends, platform_revenue=fee,
                direct_cost=SPRINT_DIRECT_COST, contribution=fee - SPRINT_DIRECT_COST,
                margin=(fee - SPRINT_DIRECT_COST) / fee)


def market():
    annual = RECRUITER_MONTH * 12
    tam = CANADA_SMALL_EMPLOYERS * annual
    sam = ONTARIO_SMALL_EMPLOYERS * annual
    som_customers = YEARS['Year 3 · Canada']['recruiters']
    return dict(annual_sub=annual, tam=tam, sam=sam, som=som_customers * annual, som_customers=som_customers,
                som_share_of_ontario=som_customers / ONTARIO_SMALL_EMPLOYERS)


def projections():
    out = {}
    for name, y in YEARS.items():
        subs = 12 * (y['recruiters'] * RECRUITER_MONTH + y['enterprise'] * ENTERPRISE_MONTH + y['plus'] * PLUS_MONTH)
        sprint_rev = y['sprints'] * FEE_PER_SEAT * SEATS_PER_SPRINT
        revenue = subs + sprint_rev
        direct = subs * SUB_DIRECT_COST_SHARE + y['sprints'] * SPRINT_DIRECT_COST
        gross = revenue - direct
        stipends = y['sprints'] * SEATS_PER_SPRINT * STIPEND
        out[name] = dict(subscriptions=subs, sprint_fees=sprint_rev, revenue=revenue, direct=direct, gross=gross,
                         gross_margin=gross / revenue, opex=y['opex'], operating=gross - y['opex'],
                         stipends_paid=stipends, candidates_paid=y['sprints'] * SEATS_PER_SPRINT)
    return out


MONTHLY_CHURN = 0.04          # ASSUMPTION: 4% of paying employers cancel each month (about 25-month lifetime)
TARGET_CAC = 100              # ASSUMPTION: max we spend to win one paying employer (outreach, campus events)
SPRINTS_PER_EMPLOYER_YEAR = 2  # ASSUMPTION: a subscribed employer runs two Sprints a year


def ltv_cac():
    monthly_gross = RECRUITER_MONTH * (1 - SUB_DIRECT_COST_SHARE) + SPRINTS_PER_EMPLOYER_YEAR * sprint_unit()['contribution'] / 12
    lifetime_months = 1 / MONTHLY_CHURN
    ltv = monthly_gross * lifetime_months
    return dict(monthly_gross=monthly_gross, lifetime_months=lifetime_months, ltv=ltv, cac=TARGET_CAC,
                ratio=ltv / TARGET_CAC, payback_months=TARGET_CAC / monthly_gross)


def employer_comparison():
    # A small employer hiring for one role for a quarter.
    s = sprint_unit()
    fees = 3 * RECRUITER_MONTH + s['platform_revenue']
    return dict(carryover_fees=fees, carryover_to_candidates=s['candidates_receive'],
                carryover_quarter=fees + s['candidates_receive'], linkedin_lite_quarter_usd=3 * RECRUITER_LITE_USD_MONTH)


if __name__ == '__main__':
    s = sprint_unit()
    print('ONE SPRINT (5 candidates, 4 h)')
    print(f"  employer pays {money(s['employer_pays'])} = {money(s['candidates_receive'])} to candidates + "
          f"{money(s['platform_revenue'])} hosting fee")
    print(f"  direct cost {money(s['direct_cost'])} -> contribution {money(s['contribution'])} ({s['margin']:.0%} of fee)")
    m = market()
    print('\nMARKET (employer subscription only, annual)')
    print(f"  TAM  {CANADA_SMALL_EMPLOYERS:,} Canadian small employers x {money(m['annual_sub'])} = {money(m['tam'])}")
    print(f"  SAM  {ONTARIO_SMALL_EMPLOYERS:,} Ontario small employers x {money(m['annual_sub'])} = {money(m['sam'])}")
    print(f"  SOM  {m['som_customers']:,} paying employers by Year 3 = {money(m['som'])} "
          f"({m['som_share_of_ontario']:.2%} of Ontario small employers)")
    print('\nPROJECTIONS')
    for name, p in projections().items():
        print(f"  {name}: revenue {money(p['revenue'])} (subs {money(p['subscriptions'])}, sprint fees "
              f"{money(p['sprint_fees'])}), gross {money(p['gross'])} at {p['gross_margin']:.0%}, opex "
              f"{money(p['opex'])}, operating {money(p['operating'])}; {p['candidates_paid']:,} candidates paid "
              f"{money(p['stipends_paid'])}")
    u = ltv_cac()
    print('\nPER PAYING EMPLOYER')
    print(f"  gross profit {money(u['monthly_gross'])}/mo (subscription + 2 Sprints/yr), lifetime "
          f"{u['lifetime_months']:.0f} months -> LTV {money(u['ltv'])}; CAC {money(u['cac'])} -> "
          f"LTV/CAC {u['ratio']:.1f}x, payback {u['payback_months']:.1f} months")
    c = employer_comparison()
    print('\nONE ROLE, ONE QUARTER')
    print(f"  Carryover: {money(c['carryover_fees'])} CAD in Carryover fees + {money(c['carryover_to_candidates'])} "
          f"paid straight to 5 candidates = {money(c['carryover_quarter'])} CAD, with tested work from all five")
    print(f"  LinkedIn Recruiter Lite (reported): {money(c['linkedin_lite_quarter_usd'])} USD for 1 seat, no assessments")
    print(f"\nLinkedIn FY26 revenue: ${LINKEDIN_REVENUE_FY26_USD / 1e9:.1f}B USD")
