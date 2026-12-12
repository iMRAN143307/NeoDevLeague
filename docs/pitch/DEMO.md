# Live demo run sheet (about 3 minutes)

**Headline to say first:** "Watch a rejected candidate get an interview somewhere else without redoing anything."

Jarvis ran this click path end to end against a fresh copy of `main` (commit eb4f74d) on 12 Dec 2026, and every step worked. Screenshots of
each step are in `demo-shots/`. To rehearse the same flow automatically, see "Automated rehearsal" at the bottom.

## Setup (before you go on stage)
1. Start the app: `cd carryover_app` then `streamlit run app.py` (Windows: double-click `run_windows.bat`).
2. Open **two browser windows** side by side, both at http://localhost:8501:
   - **Left:** candidate. Press **Demo candidate**. You're Jordan Reyes.
   - **Right:** employer. Press **Demo employer**. You're Avery Chen at Northbound Freight Co.
3. If you've rehearsed already: **Me → Demo settings → Reset demo data**, then log both windows in again.
4. Zoom both windows to about 90%. Close every other tab and turn notifications off.

## Click path
| # | Window | Click | Say |
|---|---|---|---|
| 1 | Left | Search **Logistics Coordinator** → **View opportunity** (Northbound Freight Co.) | "Salary range, application deadline, decision deadline, the employer's response record, and exactly how I'll be scored, all before I apply. LinkedIn shows none of this together." |
| 2 | Left | **Apply For Paid Sprint** → **Start Sprint** (leave *Accelerated demo mode* ticked) | "The employer funded this before it opened. I'm Candidate Ochre to them. No name, school or photo." |
| 3 | Left | Paste a plan and an explanation (copy them from `demo-shots/demo-text.txt`) → **Save Draft** → **Release Curveball now** | "Halfway through, a driver calls in sick. Everyone gets the same Curveball, and my original plan is saved first. A résumé can't show you how someone adapts." |
| 4 | Left | Paste the revised plan → tick **I confirm…** → **Submit Work** | "Receipt, a content hash, and $100 authorised whatever happens next." |
| 5 | Right | **Candidates** → *Blind sprint review* | "The employer compares real work side by side against a rubric that was locked before anyone started." |
| 6 | Right | Score Ochre (4, 4, 5, 5, 4), type feedback → **Finalise evaluation** → **Not selected** | "Say they pick someone else. On LinkedIn, the story ends here." |
| 7 | Left | **Notifications**, then **Proof Cards** | "I still got paid. I got real feedback. And I now hold a verified Proof Card. It never mentions the rejection." |
| 8 | Left | Search **Operations Coordinator** → **View opportunity** | "A different company, Harbourline, accepts this card. It says Ready to Apply, no additional assessment required." |
| 9 | Left | **Apply With Existing Proof** | "One click. No new test, no new four hours." |
| 10 | Right | **Me → Switch company → Harbourline Distribution** → **Candidates** → *Proof Card applications* | "Harbourline sees the verified work under a **new** alias, so employers can't track a candidate across companies." |
| 11 | Right | **Shortlist** → *Pipeline* → **Request mutual reveal** | "Names only unlock if both sides agree." |
| 12 | Left | **Notifications** → **Accept reveal** | "I consent, so now we can message." |
| 13 | Right | *Pipeline* → **Send interview invitation** | "And there it is." |
| 14 | Left | **Notifications** | "Rejected at company one, interviewed at company two, with the same work. **You didn't get the job. You didn't lose the work.**" |

## If something breaks
- If a page looks stale, click the same tab in the top bar again. Both windows share one data file, so refreshing the page loses nothing.
- If the employer list is empty, you skipped step 4. Submit the sprint first.
- If anything goes really wrong, switch to the backup screenshots in `demo-shots/` (d01 → d20) and narrate the same lines.

## Automated rehearsal (optional, needs Playwright)
`python docs/pitch/demo_rehearsal.py http://localhost:8501 out/` replays every click above in two headless
browsers and saves a screenshot per step. Run it the night before to check the build still works.
