# Carryover: pitch deck and talk track

**One paid audition. More than one shot.** Hire on evidence, not adjectives.

- Deck file: `Carryover-Pitch.pptx` (same folder, 13 slides, built from this text by `build_deck.py`)
- Flash cards: `FLASHCARDS.md` / `Carryover-Flashcards.pdf`
- Sources: `EVIDENCE.md` (don't say a number on stage unless it's in there)
- Numbers: `python docs/pitch/financial_model.py`

The talk track runs about 6 minutes plus the demo. Each slide shows its rubric line so we can see every point is covered:
- **Product/Idea /20:** slides 2–7
- **Financials/Market /20:** slides 9–12
- **Live Demo /20:** slide 8 and `DEMO.md`
- **Pitching /15:** whole deck and flash cards
- **Video /15:** slide 13 closes on the same line as the video

---

## 1. Title
**Carryover.** One paid audition. More than one shot.

> "Imagine five people do the same job interview task. One gets hired. The other four walk away with nothing: no pay, no feedback, and next week they do it all again for someone else. That's hiring on LinkedIn today. We're Carryover, and we fix it."

## 2. The problem everyone has felt *(Product)*
- Candidates do hours of unpaid assessments and get ghosted.
- Employers drown in AI-written applications they can't trust.
- Both sides rely on résumés, which are just adjectives.

> "Hiring runs on self-description. 'Detail-oriented.' 'Team player.' AI now writes those words for everyone, so they've stopped meaning anything."

## 3. LinkedIn's specific weakness, with evidence *(Product: evidence)*
- **Ghost jobs:** 40% of companies posted a fake job last year, and **70% of those companies put them on LinkedIn** (Resume Builder, 2024).
- **17%** of job posts on Greenhouse in Q2 2025 were never meant to be filled. About **half** of job seekers have been ghosted (Greenhouse via CNBC).
- **AI spam:** 39% of candidates use AI to apply. By 2028, **1 in 4 candidate profiles will be fake** (Gartner).
- The problem is now law: **Ontario, Jan 2026:** employers must say if a posted job is real and update interviewees within 45 days.

> "This isn't a feeling. Ontario had to pass a law about it this year."

## 4. Companies are saying it out loud *(Product: evidence)*
> *"My company recently posted an open role and we've been inundated with AI-generated applicants. 404 LinkedIn profiles, near-copies of known real applicants, no-show interviews, artificial voices."* — a hiring company, Hacker News, Sep 2025

> *"I fixed what LinkedIn couldn't. No more unqualified applicants."* — a founder who built a whole product around LinkedIn's gap, Oct 2025

> *"Ghosted by a company after finishing a 2kloc home assignment. It took me about 6h."* — candidate, 267 upvotes

> "Notice what the hiring company was told to do: make applicants complete a short task before applying. That's exactly what we built, except we pay people for it."

## 5. Why LinkedIn won't fix it *(Product: why an incumbent can't copy us)*
- LinkedIn made **US$19.8B** last year. Microsoft's report says that revenue depends on "member engagement".
- More applications, more scrolling, more Premium upsells: the problem *is* the business model.
- Carryover only earns money when an employer funds a **real** hiring challenge. A ghost job costs the employer money, so it doesn't happen.

## 6. The product: five mechanisms *(Product: superior solution)*
1. **Paid Sprint:** a 4-hour real-world task. The employer funds it *before* it opens. Every candidate who submits is paid ($100 in the pilot).
2. **Curveball:** halfway through, the same twist hits everyone (a driver calls in sick). You see how people adapt, which AI can't fake on a résumé.
3. **Blind review:** employers see "Candidate Cobalt", never a name, school or photo, and score against a rubric set in advance.
4. **Proof Card:** the reviewed work and feedback become a verified credential the candidate **keeps, even if rejected**. Other employers accept it, so candidates don't redo the test.
5. **Mutual Reveal:** names are revealed and messaging unlocks only when **both** sides agree.

Plus trust rules LinkedIn doesn't have: a **salary range is required**, listings **auto-expire after 14 days**, every employer shows its **on-time decision record**, skill gaps link to **courses and certifications**, and there's **no feed, no likes, no cold DMs**.

## 7. LinkedIn vs Carryover *(Product: incentive to switch)*
| | LinkedIn | Carryover |
|---|---|---|
| First impression | Résumé, keywords, connections | Blind, paid work sample |
| Candidate's time | Unpaid tests, often ghosted | Paid for every submitted Sprint |
| After rejection | Nothing | Proof Card you reuse elsewhere |
| Ghost jobs | 70% of fake-job posters use it | Sprints must be funded; listings expire |
| Salary | Optional | Required on every listing |
| Bias | Name, photo, school up front | Hidden until Mutual Reveal |
| Feed | Engagement algorithm | None, a hiring tool only |
| Employer cost | Recruiter Lite ~US$170/mo (reported) | $19.99 CAD/mo + $30 per Sprint seat |

**Why candidates switch:** they get paid, keep their work, and get a decision.
**Why employers switch:** real evidence instead of AI spam, $19.99/mo instead of ~US$170/mo, and Ontario's posting rules built in.

## 8. Live demo *(Live Demo)*
Follow `DEMO.md` exactly. Headline: **"Watch a rejected candidate get an interview somewhere else without redoing anything."**

## 9. Market *(Financials: market size from real data)*
- **TAM:** 1,079,188 Canadian small employers × $240/yr = **$259M/yr**
- **SAM:** 410,154 Ontario small employers × $240/yr = **$98M/yr**
- **SOM (Year 3):** 1,000 paying employers = 0.24% of Ontario's small employers
- Source: ISED Key Small Business Statistics 2025. The TAM counts subscriptions only, so Sprint fees are extra.

> "We sized this from government business counts, not from 'one percent of LinkedIn'."

## 10. First users and expansion *(Financials: clear first group and path)*
- **Employers first:** small Waterloo Region operations businesses (dispatch, logistics, warehousing, customer support). Their work is easy to test in 4 hours, and LinkedIn Recruiter is priced for big companies.
- **Candidates first:** Waterloo, Laurier and Conestoga students and new grads with no connections who can *show* what they can do.
- **Path:** Waterloo Region pilot (Y1) → Ontario (Y2) → Canada (Y3) → US states passing ghost-job laws (NY, NJ, PA bills).

## 11. Business model and unit economics *(Financials: price, cost, margin)*
- **Candidates:** always free. An optional **Plus** plan costs $6.99/mo.
- **Employers:** **Recruiter** at $19.99/mo, or **Enterprise Starter** at $39.99/mo.
- **One Sprint:** the employer pays **$650**. **$500 goes straight to five candidates**, and **$150** is our hosting fee. The fee covers **$60** in direct costs, leaving **$90 (60%)**.
- Subscriptions run about **80%** gross margin (we assume 20% direct cost).
- **Per paying employer:** about $31/mo gross profit (subscription plus 2 Sprints a year). At 4% monthly churn, LTV is about **$775** against a target **CAC of $100**: **7.7× LTV/CAC**, paid back in about **3 months**. *These are assumptions, not results.*

## 12. Three-year projection *(Financials: realistic and appealing)*
| | Year 1 · Waterloo | Year 2 · Ontario | Year 3 · Canada |
|---|---|---|---|
| Paying employers | 40 | 300 | 1,000 |
| Sprints run | 60 | 600 | 2,500 |
| **Revenue** | **$32K** | **$270K** | **$1.06M** |
| Gross margin | 74% | 73% | 73% |
| Operating result | −$71K | −$62K | **+$125K** |
| **Paid to candidates** | $30K | $300K | **$1.25M** |

> "By year three we've paid candidates more than we've earned ourselves. That's the point."

## 13. Close *(Pitching, ties to the Video)*
**You didn't get the job. You shouldn't lose the work.**

> "LinkedIn connects a billion people and still can't tell you whether a job is real. Carryover can, because every Sprint is funded, every candidate is paid, and every piece of work is kept. Thank you."
