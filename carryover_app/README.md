# Carryover — desktop prototype (Streamlit)

> One paid audition. More than one shot.

A working, clickable prototype of the Carryover spec: paid sprints, a server-timed Curveball, blind review,
Proof Cards that survive rejection, mutual reveal and interview invitations. Browse openings before
sign-in, search by skill or city, and filter for paid sprints. Selecting **Sign in to apply** returns
candidates to the same role after authentication, provided it is still open.

![Carryover home, with the illustrated trail and jobs from the demo](../docs/carryover-home.png)

The UI uses locally bundled Newsreader and DM Sans fonts (SIL Open Font License; see `assets/`),
original illustrated landscapes, portraits and company marks. `identity.py` supplies shared markup and
inlines `assets/carryover.css`, `assets/workspace.css` and the current page’s art without a CDN or a front-end build. The app follows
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
Python environment in `%USERPROFILE%\cv` (e.g. `C:\Users\you\cv`), installs the requirements once and starts the app.

Doing it by hand: use `python -m pip ...` and `python -m streamlit run app.py` (plain `pip`/`streamlit`
are often not on PATH). If pip fails with *"The filename or extension is too long"*, that is the
Microsoft Store Python path limit; install into a short virtual environment instead:

```powershell
python -m venv C:\cv
C:\cv\Scripts\python -m pip install -r requirements.txt
C:\cv\Scripts\python -m streamlit run app.py
```

Opens at http://localhost:8501. Data is saved to `carryover_data.json` next to `app.py`, so work survives a
refresh. Application chats use `carryover_data.chat.db` next to it (SQLite, included with Python).
Use **Me → Demo settings → Reset demo data** from a demo login to clear **all** accounts, chats, reports,
uploads and activity in this local instance. Do not use real personal data.

Demo logins (password `demo1234`): `candidate@carryover.demo`, `employer@carryover.demo` — or use the demo
buttons on the home or sign-in page. Open two browser windows (one per role) to run the demo side by side; they share the same data.

## Signed-in home

![Signed-in candidate workspace with saved roles and upcoming dates](../docs/carryover-workspace.png)

Search in the top bar, bookmark a job and open **Me → Saved jobs**. The candidate home prioritises openings
that accept existing Proof Cards, then uses published requirements and deadlines. The employer home shows
blind submissions, company activity, hiring deadlines and listing controls. Use **Me** to switch demo companies.
The bell is for hiring events and actions, separate from messages. You can mark notifications read or unread,
filter for requests and accept or decline without leaving Notifications.

## Deploy on Streamlit Community Cloud

Community Cloud deletes local files whenever the app restarts, sleeps or redeploys, so the hosted app
stores its data in Postgres instead of `carryover_data.json`. Storage lives in `storage.py`:

- **A database URL is configured:** the shared state goes in the `carryover_state` table and sprint
  attachments go in `carryover_files`. Chat, safety reports and a change counter use `carryover_chat`, `carryover_safety` and
  `carryover_chat_version`. Tables are created automatically on first start.
- **No database URL:** the app uses the local JSON file and uploads folder, so local development is unchanged.

1. **Create a free Postgres database.** Either:
   - **[Neon](https://neon.tech):** create a project and copy the connection string.
   - **[Supabase](https://supabase.com):** Project → **Connect** → copy the **Session pooler** string
     (port 5432). The "Direct connection" string is IPv6-only and may not be reachable from Streamlit
     Cloud.
2. **Create the app** at [share.streamlit.io](https://share.streamlit.io) → **Create app** →
   repo `iMRAN143307/NeoDevLeague`, branch `main`, main file path **`carryover_app/app.py`**.
   Dependencies install from `carryover_app/requirements.txt`.
3. **Add the secret** under **Advanced settings → Secrets** (or later in App settings → Secrets):

   ```toml
   [database]
   url = "postgresql://USER:***@HOST:5432/DBNAME?sslmode=require"
   ```

   For a local test against the same database, put that in `carryover_app/.streamlit/secrets.toml`.
   That file is git-ignored; never commit it. `CARRYOVER_DATABASE_URL` and `DATABASE_URL`
   environment variables also work.
4. **Deploy.** The first visit seeds the demo data. **Reset demo data** clears the database tables.

If the URL is wrong or the database is unreachable, the app shows an error and stops. It does not
silently fall back to the file, which would lose data on the next restart.

A copy of `.streamlit/config.toml` is kept in the repository root because Community Cloud runs from
the root. If you change the theme, update both copies.

## Demo script (about 5 minutes)

1. **Candidate** → Jobs → *Logistics Coordinator* → **Apply For Paid Sprint** → **Start Sprint**
   (accelerated demo mode: one sprint hour = two minutes).
2. Write a plan → **Release Curveball now** (driver off sick, refrigerated order before noon) → revise → confirm → **Submit Work**.
3. **Employer** (Northbound Freight) → Candidates → compare *Candidate Cobalt* and *Candidate Ochre* blind →
   score both → **Finalise evaluation** → shortlist one, mark the other **Not selected**.
4. **Candidate** → Me → Payments (stipend paid) → Proof Cards (card issued, no rejection shown).
5. Candidate → *Operations Coordinator* at Harbourline → **Apply With Existing Proof** — no new assessment.
6. Employer → **Me → Switch company** to Harbourline → Candidates → shortlist → **Request mutual reveal**.
7. Candidate → Notifications → **Accept reveal**. Employer → Candidates → Pipeline → **Send interview invitation**. Candidate accepts.
8. In **Messaging**, open the Operations Coordinator conversation on each side. Send a note and reply.
   On desktop you can also expand the bottom-right dock. Chat and read receipts refresh every few seconds
   on Home, Notifications and Messaging. Use **Safety** in a thread to block, unblock or flag a message.

The blind-review example Cobalt has no login or chat. Use the actual candidate account in both applications
above. Opening two terminals on separate machines creates independent local data, not a shared conversation.

## Tests

```bash
pip install pytest
pytest -q tests
```

The tests drive the real script through Streamlit's `AppTest`, including the full story above.
To also run the whole suite against the Postgres backend, point it at a **throwaway** database. The tests
drop and recreate its tables:

```bash
TEST_DATABASE_URL=postgresql://user:***@localhost/carryover_test pytest -q tests
```

## Honest limits

- Payments are simulated. Verification of companies and certifications is a labelled demo button.
- Passwords are hashed (PBKDF2) but this is a prototype, not a hardened multi-user server.
- Hiring state (excluding chat) is one JSON document and the last save wins. Sessions reload newer data before every
  interaction, but two people saving in the same instant can overwrite each other. That's fine for a
  demo. A real launch needs proper tables per entity.
- Direct text chat requires a shared application and mutual reveal. No public contact directory or cold messages.
  The two parties are the applicant and the hiring team for that listing. A block is specific to that application.
  Messages are limited to 2,000 characters and 10 sends per minute per side per thread. Reports flag the last
  incoming message in the `carryover_safety` table and block the thread. There is no hosted moderation service.
- Supplemental links and files are withheld during blind review. Do not put personal details in open text;
  automated redaction and production-grade file sanitisation are not provided.
- All companies, people and scenarios are fictional.
