# Carryover — desktop prototype (Streamlit)

> One paid audition. More than one shot.

A working, clickable prototype of the Carryover spec: paid sprints, a server-timed Curveball, blind review,
Proof Cards that survive rejection, mutual reveal and interview invitations. Browse openings before
sign-in, search by skill or city, and filter for paid sprints. Selecting **Sign in to apply** returns
candidates to the same role after authentication, provided it is still open.

![Carryover home, with the illustrated trail and jobs from the demo](../docs/carryover-home.png)

The UI uses locally bundled Newsreader and DM Sans fonts (SIL Open Font License; see `assets/`),
an original landscape illustration and company marks. `identity.py` supplies shared markup and
inlines `assets/carryover.css` and its assets without a CDN or a front-end build. The app follows
your system colour preference. The black, purple and cyan night palette is in `assets/night.css` and
`.streamlit/config.toml`. Start Streamlit from this directory so its native controls match.

## Run it (VS Code)

```bash
cd carryover_app
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

### Windows

Double-click `run_windows.bat` (or run `.\run_windows.bat` in PowerShell from this folder). It creates a
Python environment in `%LOCALAPPDATA%\cvenv`, installs the requirements once and starts the app.

Doing it by hand: use `python -m pip ...` and `python -m streamlit run app.py` (plain `pip`/`streamlit`
are often not on PATH). If pip fails with *"The filename or extension is too long"*, that is the
Microsoft Store Python path limit; install into a short virtual environment instead:

```powershell
python -m venv C:\cv
C:\cv\Scripts\python -m pip install -r requirements.txt
C:\cv\Scripts\python -m streamlit run app.py
```

Opens at http://localhost:8501. Data is saved to `carryover_data.json` next to `app.py`, so work survives a
refresh. Use **Reset demo data** in the sidebar to start clean.

Demo logins (password `demo1234`): `candidate@carryover.demo`, `employer@carryover.demo` — or use the demo
buttons on the home or sign-in page. Open two browser windows (one per role) to run the demo side by side; they share the same data.

## Demo script (about 5 minutes)

1. **Candidate** → Opportunities → *Logistics Coordinator* → **Apply For Paid Sprint** → **Start Sprint**
   (accelerated demo mode: one sprint hour = two minutes).
2. Write a plan → **Release Curveball now** (driver off sick, refrigerated order before noon) → revise → confirm → **Submit Work**.
3. **Employer** (Northbound Freight) → Candidates → compare *Candidate Cobalt* and *Candidate Ochre* blind →
   score both → **Finalise evaluation** → shortlist one, mark the other **Not selected**.
4. **Candidate** → Payments (stipend paid) → Proof Cards (card issued, no rejection shown).
5. Candidate → *Operations Coordinator* at Harbourline → **Apply With Existing Proof** — no new assessment.
6. Employer → switch company to Harbourline → Candidates → shortlist → **Request mutual reveal**.
7. Candidate → Inbox → **Accept reveal**. Employer → Pipeline → **Send interview invitation**. Candidate accepts.

## Tests

```bash
pip install pytest
pytest -q tests
```

The tests drive the real script through Streamlit's `AppTest`, including the full story above.

## Honest limits

- Payments are simulated. Verification of companies and certifications is a labelled demo button.
- Passwords are hashed (PBKDF2) but this is a local single-machine prototype, not a secure multi-user server.
- All companies, people and scenarios are fictional.
