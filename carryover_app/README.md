# Carryover — desktop prototype (Streamlit)

> One paid audition. More than one shot.

A working, clickable prototype of the Carryover spec: paid sprints, a server-timed Curveball, blind review,
Proof Cards that survive rejection, mutual reveal and interview invitations. Ink black `#111111`,
cream `#F3EEE3`, sage `#6B7F63`. No gradients, no feed.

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

Demo logins (password `demo1234`): `candidate@carryover.demo`, `employer@carryover.demo` — or use the sidebar
buttons. Open two browser windows (one per role) to run the demo side by side; they share the same data.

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
