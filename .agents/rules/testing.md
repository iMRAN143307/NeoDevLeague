---
trigger: model_decision
description: "Use when running, writing or fixing Carryover tests, or when verifying a UI change end to end."
---
# Testing and verification

- `cd carryover_app && pytest -q tests -p no:cacheprovider`. All tests must pass before a pull request.
- Start Streamlit from `carryover_app/` so it picks up `.streamlit/config.toml`.
- Point `CARRYOVER_DATA` and `CARRYOVER_UPLOADS` at a temporary directory when testing by hand.
  Never run destructive checks against the shared demo data.
- `TEST_DATABASE_URL` runs the whole suite against Postgres and **drops tables**. Only ever point it
  at a throwaway database you created for testing.
- For interface work, open the real app in a browser at desktop and phone widths and confirm no
  horizontal overflow, no exception panel, and that primary flows still work.
- Playwright note: some controls render a hidden duplicate for accessibility. Target `.st-key-… button:visible`.
