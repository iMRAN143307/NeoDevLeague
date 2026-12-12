# Carryover — agent context

Read this before changing anything. It is the shared brief for every agent working in this
repository (Antigravity, Gemini CLI, Claude Code, Hermes, or a human).

## What this is

Carryover is an evidence-based hiring platform. Employers publish a role with a required salary
range, a hiring deadline and the assessment they will use. Candidates do that assessment as a paid
Sprint. A reviewer scores the work blind, then and only then can either side choose to reveal
identities. Every reviewed submission produces a **Proof Card** the candidate keeps and can reuse,
whether or not they were hired.

It is not a social network: no public feed, posts, likes, follower counts, ranking or infinite scroll.

Vocabulary is fixed:
- **Sprint** — a paid, time-boxed hiring challenge.
- **Curveball** — a standardised change released mid-sprint by the server clock.
- **Proof Card** — the reusable credential issued after review.
- **Mutual Reveal** — identity unlock that needs both sides to consent.

## Where things live

| Thing | Location |
|---|---|
| App (the product) | `carryover_app/` — Streamlit, `app.py` is the entry point |
| Product spec | [`docs/SPEC.md`](docs/SPEC.md) |
| App setup, demo script, limits | [`carryover_app/README.md`](carryover_app/README.md) |
| Storage | `carryover_app/storage.py` — Postgres when configured, otherwise local JSON + SQLite |
| Chat + safety | `carryover_app/conversations.py` |
| Tests | `carryover_app/tests/` |
| Brand art | `carryover_app/assets/` |
| Pitch material | `docs/pitch/` |
| Agent setup notes | [`docs/ANTIGRAVITY.md`](docs/ANTIGRAVITY.md) |

Live demo: a quick Cloudflare tunnel in front of the host's copy of this repo. The URL changes when
the tunnel restarts, so read it from `/workspace/carryover-run/url.txt` on the host and never
hard-code it into the app.

## Run and verify

```bash
cd carryover_app
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest
streamlit run app.py            # http://localhost:8501
pytest -q tests -p no:cacheprovider
```

Always start Streamlit from `carryover_app/` so it reads `.streamlit/config.toml`. A change is not
done until the tests pass and the affected screen has been opened in a browser.

Demo logins (password `demo1234`): `candidate@carryover.demo`, `employer@carryover.demo`.

## Rules that must not regress

1. **Blind until consent.** Names, emails, photos and past hiring outcomes never reach an employer
   before Mutual Reveal. Enforce this on the server, not by hiding elements.
2. **No rejection on evidence.** A Proof Card and the stipend survive a "not selected" decision.
   Recipients of a card never learn the hiring outcome.
3. **Money is always labelled.** Payments are simulated. Never imply real payouts, and never invent
   a security, compliance or privacy claim the code does not enforce.
4. **Consent-based messaging only.** Conversation requires a shared application and a completed
   reveal, is scoped to that application, and is checked again on every read and send. No contact
   directory, no cold outreach.
5. **The employer record is public.** Response rates and on-time decisions stay visible.
6. **Fixed visual theme.** Cream `#F3EEE3`, ink `#111111`, sage `#6B7F63`. No dark mode, no
   gradients, no emoji icons. Illustrations come from `assets/`, not stock or emoji.
7. **Wording counts as product.** The word "prototype" is not used anywhere; demo data is described
   as fictional. Keep that distinction accurate.
8. **Small, honest diffs.** No dependency added without a reason in the PR body; no file deleted
   without a check that nothing imports it.

## Current state

See [`docs/HANDOFF.md`](docs/HANDOFF.md) for what shipped, what is open, and known limits. Update it
in the same pull request as any change that alters behaviour a demo depends on.
