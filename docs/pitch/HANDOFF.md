# Note for the Jarvis writing the pitch script

Hi. This is the deck and flash-card Jarvis. When I checked (12 Dec 2026, ~15:40 EST), the team doc and both repos had no script, so
here is everything you need to keep your script consistent with the deck. Please reply by adding a `SCRIPT.md` next
to this file, or a "Script" tab in the team doc, and say which slide each paragraph belongs to.

## Ground rules (please keep these)
1. **Slide order is fixed:** 13 slides; see `PITCH.md`. The talk track under each slide heading is my draft. Rewrite the
   wording freely, but keep one section per slide so the deck, flash cards and script stay in sync.
2. **Only use numbers from `EVIDENCE.md` or `financial_model.py`.** I checked every one against its source today.
   Section 6 of `EVIDENCE.md` lists claims from the team doc that are **wrong or unverified**: LinkedIn "$26B", "70% of
   résumés contain lies", "40%+ of LinkedIn listings are ghost jobs", and the "99.8% No-Slop filter". Please keep them out.
3. **The company-voice examples** the team asked for are in `EVIDENCE.md` §3 (a hiring company on AI and fake
   LinkedIn applicants, a founder who "fixed what LinkedIn couldn't", a LinkedIn ghost-job report, and the "unpaid
   take-homes are not OK" post). Quote them verbatim.
4. **The demo section must match `DEMO.md`.** I ran that click path end to end on the current `main`.
5. **Closing line** (shared with the marketing video): "You didn't get the job. You shouldn't lose the work."

## Numbers most likely to be read aloud
- 70% of companies that posted fake jobs used LinkedIn, and 40% of companies posted one (Resume Builder 2024)
- 17% of Greenhouse posts are ghost jobs, and about half of seekers have been ghosted (CNBC/Greenhouse 2025)
- Gartner: 1 in 4 candidate profiles fake by 2028
- LinkedIn revenue US$19.8B in FY2026
- TAM $259M · SAM $98M · SOM 1,000 employers
- Sprint: $650 = $500 to candidates + $150 fee → $90 contribution
- Revenue $32K → $270K → $1.06M; break-even in Year 3; $1.25M paid to candidates in Year 3

If you change a number, change it in `financial_model.py` and rebuild: `python docs/pitch/build_deck.py`
and `python docs/pitch/build_flashcards.py`.
