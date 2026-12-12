# Carryover API

Bodies are `application/x-www-form-urlencoded`; responses are JSON. Errors look like `{"error": "..."}`.
Every POST needs the header `X-Requested-With: carryover`. Auth uses the `co_session` cookie set by register/login.

## Public
- `GET  /health`
- `POST /api/register` with `role` (candidate|employer), `email`, `password`, `display_name`, `company` (employers)
- `POST /api/login` with `email`, `password`
- `POST /api/logout`
- `GET  /api/verify/<code>` for a public Proof Card

## Any signed-in user
- `GET  /api/me`
- `POST /api/profile` with `display_name`, `headline`, `skills` (candidates), `company` (employers)
- `GET  /api/sprints` lists open Sprints, plus your own/participated ones, with employer accountability stats
- `GET  /api/sprints/<id>`
- `GET|POST /api/submissions/<id>/messages` with `body`; only after Mutual Reveal is accepted

## Candidates
- `POST /api/sprints/<id>/start`
- `GET  /api/my/submissions` (the Curveball is included only once it has arrived)
- `POST /api/submissions/<id>/submit` with `work`, `link` (optional http(s) URL), `cards` (optional comma-separated Proof Card codes)
- `POST /api/submissions/<id>/reveal-response` with `accept` = 1|0
- `GET  /api/vault`
- `POST /api/cards/<code>/visibility` with `public` = 1|0

## Employers
- `POST /api/sprints` with `title`, `role_title`, `brief`, `curveball`, `curveball_after_min`, `skills`, `salary_min`, `salary_max`, `stipend`, `deadline` (YYYY-MM-DD)
- `POST /api/sprints/<id>/close` closes the Sprint to new candidates; people already working can still submit until the deadline
- `GET  /api/sprints/<id>/submissions` (blind)
- `GET  /api/submissions/<id>/cards` lists the Proof Cards the candidate attached
- `POST /api/submissions/<id>/review` with `score` 1-5, `feedback`; issues a Proof Card
- `POST /api/submissions/<id>/paid`
- `POST /api/submissions/<id>/reveal`
