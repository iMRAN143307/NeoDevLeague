# Carryover

**One paid audition. More than one shot. Hire on evidence, not adjectives.**

**Run the current app:** [Carryover · Streamlit setup and demo](carryover_app/README.md). The C/SQLite notes below describe a separate implementation, not the files in this branch.

[![Explore the Carryover prototype](docs/carryover-home.png)](carryover_app/README.md)

Carryover is the CHCI NeoDev team's LinkedIn replacement: an evidence-based hiring platform, not a social network.
Spec: [`docs/SPEC.md`](docs/SPEC.md) (copied unchanged from NeoDevLeague).

## What's built

| Spec concept | How it works here |
|---|---|
| **Sprint** (paid hiring challenge) | Employers post a brief with a **required** salary range, stipend and hiring deadline. Listings auto-close after the deadline. |
| **Curveball** | A standardized twist set per Sprint. Each candidate gets it N minutes after they start; the server hides it until then and refuses submissions before it arrives. |
| **Blind review** | Employers see a random per-submission label ("Candidate 7KQ2M"), never the name or email. The label differs per Sprint, so employers can't link a candidate across Sprints. |
| **Proof Card** | Issued automatically whenever an employer reviews a submission (score 1-5 + written feedback), whether or not the candidate is hired. Immutable. |
| **Evidence Vault** | A candidate's private Proof Cards. Each can be made public, with a verification link (`/#/verify/CODE`), and attached to future Sprint submissions as carried-over evidence. |
| **Mutual Reveal** | The employer requests it and the candidate accepts or declines. Only after acceptance do both sides see each other's name and email. |
| **Consent-based communication** | Messaging only unlocks after Mutual Reveal. |
| **Employer accountability** | Every Sprint shows the employer's real record: % of submissions reviewed, % paid, average review time. |
| **Skill matching** | Candidates list skills, and Sprints are sorted by % match with matching skills highlighted. |
| **No social feed** | No posts, likes, followers, engagement algorithms or infinite scroll. |

## Run it

Needs a C compiler and SQLite ≥ 3.24 (macOS: `xcode-select --install`; Ubuntu: `sudo apt install build-essential libsqlite3-dev`).

```sh
make            # builds ./carryover
make run        # http://127.0.0.1:8787
make test       # end-to-end tests (needs python3)
make test-asan  # same tests under AddressSanitizer + UBSan
make install    # macOS only: launchd agent that starts at login
```

## Layout

```
server/carryover.c   HTTP server + JSON API + SQLite schema (single file, no deps beyond SQLite)
web/                 vanilla JS single-page app (no build step)
tests/test_api.py    end-to-end tests: full flow, permissions, blindness, security, concurrency
docs/                spec + API reference
legacy/              the original NeoDevLeague files, unchanged
```

## Security notes

- Passwords: PBKDF2-HMAC-SHA256, 100k iterations, random salt. Sessions: random 256-bit token in an HttpOnly + SameSite=Strict cookie, with only its SHA-256 stored.
- CSRF: every POST needs `X-Requested-With: carryover`, and cross-origin `Origin` headers are rejected.
- All SQL is parameterised. All input is validated as UTF-8 with length limits. The frontend never uses `innerHTML` for data, and a strict CSP is sent.
- Binds to `127.0.0.1` by default. For a public deployment, put it behind HTTPS (e.g. Caddy/nginx) and run with `--secure-cookies`.

## Not built yet (needs decisions or outside services)

- **Real payments:** "Mark stipend paid" is a manual record; there's no Stripe integration yet.
- **Certification verification:** the spec mentions verified certifications; only Proof Cards are verified right now.
- **Email verification, password reset, login rate limiting.**
- The spec file ends after section 3. Sections 4+ (MVP vs later split, etc.) were missing from the repo, so anything described only there isn't here.
