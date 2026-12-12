# Handoff — live state of Carryover

Update this file in the same pull request as any change that a demo, pitch or judge would notice.

Last updated: 2026-12-12

## Shipped in `main`

- Illustrated public site: home, explore jobs, role detail, how it works, sign-in, sign-up, verify a card.
- Candidate workspace: home with matching jobs and deadlines, saved jobs, applications, sprints,
  Proof Cards, certifications, payments, notifications.
- Employer workspace: home with review queue, listings, sprints, blind review, pipeline, billing,
  company profile, notifications.
- Private messaging between applicant and hiring team, unlocked by Mutual Reveal, with unread
  counts, read receipts, per-application blocking and reporting.
- Storage: Postgres on Streamlit Community Cloud, local JSON + SQLite chat otherwise.
- Fixed cream/ink/sage theme, no dark mode.
- No "prototype" wording anywhere in the app or READMEs.

## Live demo

- Quick Cloudflare tunnel to the RunPod host, served from `/workspace/carryover-live` on port 8700.
- The URL changes whenever the tunnel restarts. Check `/workspace/carryover-run/url.txt` on the host.
- Data lives in Postgres on that host; **Reset demo data** in the app wipes it for everyone.

## Open items

- **Video.** 45-second brand film requested. Site frames are captured. HappyWan b-roll generation is
  held: the audio track lives only on the owner's Mac, and the OpenRouter balance (about $3.44) only
  covers a 480p render. Nothing has been generated or charged.
- Payments are simulated; no Stripe integration.
- Email verification, password reset and login rate limiting are not implemented.
- Certification verification is a labelled demo action.
- Hiring state is one JSON document with last-write-wins; fine for a demo, not for real volume.

## Conventions for agents

- Branch from `main`, open a pull request, and describe what you verified in the body.
- Never merge without a human review unless the owner asked for it.
- Never commit secrets (`carryover_app/.streamlit/secrets.toml`, `.env`, API keys).
- Screenshots committed to `docs/` must show fictional demo data only.
