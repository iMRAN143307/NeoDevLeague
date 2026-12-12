#!/usr/bin/env python3
"""End-to-end tests for the Carryover server.

Starts ./carryover (or $CARRYOVER_BIN) on a free port with a fresh database,
then drives the full product flow plus security/robustness checks over HTTP.

    python3 tests/test_api.py            # from the repo root, after `make`
"""
import datetime
import hashlib
import http.cookiejar
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.environ.get("CARRYOVER_BIN", os.path.join(ROOT, "carryover"))
WEB = os.path.join(ROOT, "web")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Client:
    """One browser-like user: own cookie jar, sends the CSRF header."""

    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, path, data=None, headers=None, csrf=True, raw_body=None):
        hdrs = dict(headers or {})
        body = None
        if data is not None or raw_body is not None:
            body = raw_body if raw_body is not None else urllib.parse.urlencode(data).encode()
            hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
            if csrf:
                hdrs.setdefault("X-Requested-With", "carryover")
        req = urllib.request.Request(self.base + path, data=body, headers=hdrs,
                                     method="POST" if body is not None else "GET")
        try:
            with self.opener.open(req, timeout=10) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def j(self, path, data=None, **kw):
        status, _, raw = self.call(path, data, **kw)
        return status, json.loads(raw) if raw else {}


def raw_http(port, payload, read=True):
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    s.sendall(payload)
    out = b""
    if read:
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            out += chunk
    s.close()
    return out


class CarryoverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="carryover-test-")
        cls.db = os.path.join(cls.tmp, "test.db")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.log = open(os.path.join(cls.tmp, "server.log"), "w")
        cls.proc = subprocess.Popen([BIN, "--db", cls.db, "--port", str(cls.port), "--web", WEB],
                                    stdout=cls.log, stderr=cls.log)
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base + "/health", timeout=1).read()
                break
            except Exception:
                time.sleep(0.05)
        else:
            raise RuntimeError("server did not start")
        cls.today = datetime.datetime.now(datetime.timezone.utc).date()

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        cls.log.close()
        with open(os.path.join(cls.tmp, "server.log")) as f:
            log = f.read()
        if "ERROR: AddressSanitizer" in log or "runtime error:" in log:
            print(log)
            raise AssertionError("sanitizer reported an error (see log above)")

    # ------------------------------------------------------------ helpers
    def sql(self, query, args=()):
        con = sqlite3.connect(self.db, timeout=10)
        try:
            cur = con.execute(query, args)
            rows = cur.fetchall()
            con.commit()
            return rows
        finally:
            con.close()

    n = 0

    def new_user(self, role, name=None, company="Acme Robotics"):
        CarryoverTest.n += 1
        c = Client(self.base)
        email = f"{role}{CarryoverTest.n}@example.com"
        data = {"role": role, "email": email, "password": "correct horse battery",
                "display_name": name or f"{role.title()} Person {CarryoverTest.n}"}
        if role == "employer":
            data["company"] = company
        st, body = c.j("/api/register", data)
        self.assertEqual(st, 201, body)
        c.email, c.name, c.user = email, data["display_name"], body["user"]
        return c

    def sprint_data(self, **over):
        d = {"title": "Build a CSV validator", "role_title": "Backend Engineer",
             "brief": "Write a small tool that validates CSV uploads and reports errors clearly.",
             "curveball": "Halfway through: the files are now 10x larger and arrive gzipped.",
             "curveball_after_min": "0", "skills": "Python, SQL, testing, python",
             "salary_min": "90000", "salary_max": "120000", "stipend": "150",
             "deadline": (self.today + datetime.timedelta(days=14)).isoformat()}
        d.update(over)
        return d

    def make_sprint(self, emp, **over):
        st, body = emp.j("/api/sprints", self.sprint_data(**over))
        self.assertEqual(st, 200, body)
        return body["sprint"]

    def start_and_submit(self, cand, sprint_id, **extra):
        st, body = cand.j(f"/api/sprints/{sprint_id}/start", {})
        self.assertEqual(st, 201, body)
        sid = body["submission_id"]
        data = {"work": "My solution streams the file and validates rows lazily; handled gzip curveball.",
                "link": "https://example.com/repo"}
        data.update(extra)
        st, body = cand.j(f"/api/submissions/{sid}/submit", data)
        self.assertEqual(st, 200, body)
        return sid

    # -------------------------------------------------------------- tests
    def test_01_health_and_static(self):
        c = Client(self.base)
        st, h, raw = c.call("/health")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["status"], "ok")
        for path, ctype in [("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css"),
                            ("/favicon.svg", "image/svg+xml")]:
            st, h, raw = c.call(path)
            self.assertEqual(st, 200, path)
            self.assertTrue(h["Content-Type"].startswith(ctype), path)
            self.assertIn("default-src 'self'", h["Content-Security-Policy"])
            self.assertEqual(h["X-Content-Type-Options"], "nosniff")
            self.assertGreater(len(raw), 100)
        for path in ["/carryover.c", "/../server/carryover.c", "/web/app.js", "/%2e%2e/Makefile", "/index.htm"]:
            self.assertEqual(c.call(path)[0], 404, path)

    def test_02_register_login_logout(self):
        c = Client(self.base)
        bad = [
            ({"role": "admin", "email": "a@b.co", "password": "12345678", "display_name": "x"}, "role"),
            ({"role": "candidate", "email": "nope", "password": "12345678", "display_name": "x"}, "email"),
            ({"role": "candidate", "email": "a@b.co", "password": "short", "display_name": "x"}, "password"),
            ({"role": "candidate", "email": "a@b.co", "password": "12345678", "display_name": ""}, "display_name"),
            ({"role": "employer", "email": "a@b.co", "password": "12345678", "display_name": "x"}, "company"),
        ]
        for data, word in bad:
            st, body = c.j("/api/register", data)
            self.assertEqual(st, 400, data)
            self.assertIn(word, body["error"])

        u = self.new_user("candidate")
        st, body = u.j("/api/me")
        self.assertEqual(st, 200)
        self.assertEqual(body["user"]["email"], u.email)
        self.assertNotIn("pw_hash", body["user"])

        st, body = Client(self.base).j("/api/register", {"role": "candidate", "email": u.email.upper(),
                                                         "password": "whatever12", "display_name": "dup"})
        self.assertEqual(st, 409)

        # stored hash is real PBKDF2-HMAC-SHA256
        salt, pw_hash, iters = self.sql("SELECT pw_salt, pw_hash, pw_iter FROM users WHERE email = ?", (u.email,))[0]
        expect = hashlib.pbkdf2_hmac("sha256", b"correct horse battery", bytes.fromhex(salt), iters).hex()
        self.assertEqual(pw_hash, expect)
        self.assertEqual(iters, 100000)

        c2 = Client(self.base)
        self.assertEqual(c2.j("/api/login", {"email": u.email, "password": "wrong password"})[0], 401)
        self.assertEqual(c2.j("/api/login", {"email": "ghost@example.com", "password": "whatever12"})[0], 401)
        st, body = c2.j("/api/login", {"email": u.email, "password": "correct horse battery"})
        self.assertEqual(st, 200)
        cookie = next(ck for ck in c2.jar if ck.name == "co_session")
        self.assertEqual(len(cookie.value), 64)
        self.assertTrue(cookie.has_nonstandard_attr("HttpOnly"))
        # only the hash of the token is stored
        self.assertEqual(self.sql("SELECT COUNT(*) FROM sessions WHERE token_hash = ?", (cookie.value,))[0][0], 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM sessions WHERE token_hash = ?",
                                  (hashlib.sha256(cookie.value.encode()).hexdigest(),))[0][0], 1)

        self.assertEqual(c2.j("/api/logout", {})[0], 200)
        self.assertEqual(c2.j("/api/me")[0], 401)

    def test_03_csrf_and_auth_required(self):
        u = self.new_user("candidate")
        st, body = u.j("/api/profile", {"display_name": "x", "headline": "", "skills": ""}, csrf=False)
        self.assertEqual(st, 403)
        st, body = u.j("/api/profile", {"display_name": "x", "headline": "", "skills": ""},
                       headers={"Origin": "https://evil.example"})
        self.assertEqual(st, 403)
        st, body = u.j("/api/profile", {"display_name": "Same Origin", "headline": "", "skills": ""},
                       headers={"Origin": self.base})
        self.assertEqual(st, 200, body)
        anon = Client(self.base)
        for path in ["/api/me", "/api/sprints", "/api/vault", "/api/my/submissions", "/api/sprints/1"]:
            self.assertEqual(anon.j(path)[0], 401, path)
        self.assertEqual(anon.j("/api/sprints", self.sprint_data())[0], 401)
        self.assertEqual(anon.call("/api/me", raw_body=b"", csrf=False)[0], 403)  # POST without header

    def test_04_profile_skills_normalized(self):
        u = self.new_user("candidate")
        st, body = u.j("/api/profile", {"display_name": "  Ada  ", "headline": "Data engineer",
                                        "skills": " Python, SQL ,python,, Rust "})
        self.assertEqual(st, 200, body)
        self.assertEqual(body["user"]["skills"], "python,sql,rust")
        self.assertEqual(body["user"]["display_name"], "Ada")
        st, body = u.j("/api/profile", {"display_name": "Ada", "headline": "",
                                        "skills": ",".join(f"s{i}" for i in range(21))})
        self.assertEqual(st, 400)
        st, body = u.j("/api/profile", {"display_name": "Ada", "headline": "", "skills": "x" * 41})
        self.assertEqual(st, 400)

    def test_05_sprint_validation_and_roles(self):
        emp = self.new_user("employer")
        cand = self.new_user("candidate")
        self.assertEqual(cand.j("/api/sprints", self.sprint_data())[0], 403)
        cases = {
            "salary_max": self.sprint_data(salary_min="100", salary_max="50"),
            "deadline": self.sprint_data(deadline=(self.today - datetime.timedelta(days=1)).isoformat()),
            "real date": self.sprint_data(deadline="2027-02-30"),
            "within a year": self.sprint_data(deadline=(self.today + datetime.timedelta(days=400)).isoformat()),
            "curveball": self.sprint_data(curveball=""),
            "stipend": self.sprint_data(stipend="0"),
            "skill": self.sprint_data(skills=" , "),
            "curveball_after_min": self.sprint_data(curveball_after_min="-5"),
            "brief": self.sprint_data(brief="too short"),
        }
        for word, data in cases.items():
            st, body = emp.j("/api/sprints", data)
            self.assertEqual(st, 400, (word, body))
            self.assertIn(word.split()[0], body["error"], word)
        s = self.make_sprint(emp)
        self.assertEqual(s["skills"], "python,sql,testing")
        self.assertEqual(s["is_open"], 1)
        self.assertIn("curveball", s)  # owner sees it
        self.assertIsNotNone(s["curveball"])
        self.assertEqual(emp.j(f"/api/sprints/{s['id']}/start", {})[0], 403)

    def test_06_full_flow(self):
        emp = self.new_user("employer", company="Northwind")
        other_emp = self.new_user("employer", company="Globex")
        cand = self.new_user("candidate", name="Grace Hopper")
        cand.j("/api/profile", {"display_name": "Grace Hopper", "headline": "", "skills": "python, sql"})
        s = self.make_sprint(emp)

        # candidates never see the curveball before starting
        st, body = cand.j("/api/sprints")
        listed = [x for x in body["sprints"] if x["id"] == s["id"]][0]
        self.assertIsNone(listed["curveball"])
        st, body = cand.j(f"/api/sprints/{s['id']}")
        self.assertIsNone(body["sprint"]["curveball"])

        sid = self.start_and_submit(cand, s["id"])
        self.assertEqual(cand.j(f"/api/sprints/{s['id']}/start", {})[0], 409)
        st, body = cand.j(f"/api/submissions/{sid}/submit", {"work": "x" * 50})
        self.assertEqual(st, 409)

        st, body = cand.j("/api/my/submissions")
        mine = [x for x in body["submissions"] if x["submission_id"] == sid][0]
        self.assertTrue(mine["curveball"].startswith("Halfway"))
        self.assertTrue(mine["anon_label"].startswith("Candidate "))
        self.assertIsNone(mine["employer_contact_email"])

        # blind review: no name or email anywhere in what the employer receives
        st, _, raw = emp.call(f"/api/sprints/{s['id']}/submissions")
        self.assertEqual(st, 200)
        self.assertNotIn(b"Grace", raw)
        self.assertNotIn(cand.email.encode(), raw)
        subs = json.loads(raw)["submissions"]
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0]["candidate"], mine["anon_label"])
        self.assertIsNone(subs[0]["candidate_name"])

        # other employers and candidates cannot see or act on it
        self.assertEqual(other_emp.j(f"/api/sprints/{s['id']}/submissions")[0], 404)
        self.assertEqual(cand.j(f"/api/sprints/{s['id']}/submissions")[0], 403)
        self.assertEqual(other_emp.j(f"/api/submissions/{sid}/review", {"score": "5", "feedback": "x" * 30})[0], 404)
        self.assertEqual(cand.j(f"/api/submissions/{sid}/review", {"score": "5", "feedback": "x" * 30})[0], 404)
        self.assertEqual(other_emp.j(f"/api/submissions/{sid}/paid", {})[0], 404)
        self.assertEqual(other_emp.j(f"/api/submissions/{sid}/reveal", {})[0], 404)

        # review -> Proof Card
        self.assertEqual(emp.j(f"/api/submissions/{sid}/review", {"score": "6", "feedback": "x" * 30})[0], 400)
        self.assertEqual(emp.j(f"/api/submissions/{sid}/review", {"score": "4", "feedback": "short"})[0], 400)
        st, body = emp.j(f"/api/submissions/{sid}/review",
                         {"score": "4", "feedback": "Clean streaming design; handled the gzip curveball well."})
        self.assertEqual(st, 200, body)
        code = body["card_code"]
        self.assertRegex(code, r"^[A-HJ-NP-Z2-9]{12}$")
        self.assertEqual(emp.j(f"/api/submissions/{sid}/review",
                               {"score": "1", "feedback": "trying to overwrite the review"})[0], 409)

        st, body = cand.j("/api/vault")
        self.assertEqual([c["code"] for c in body["cards"]], [code])
        self.assertEqual(body["cards"][0]["score"], 4)
        self.assertEqual(body["cards"][0]["company"], "Northwind")

        # verification only when public
        anon = Client(self.base)
        self.assertEqual(anon.j(f"/api/verify/{code}")[0], 404)
        self.assertEqual(other_emp.j(f"/api/cards/{code}/visibility", {"public": "1"})[0], 404)
        self.assertEqual(cand.j(f"/api/cards/{code}/visibility", {"public": "1"})[0], 200)
        st, body = anon.j(f"/api/verify/{code}")
        self.assertEqual(st, 200)
        self.assertEqual(body["card"]["candidate_name"], "Grace Hopper")
        self.assertNotIn("email", json.dumps(body))
        self.assertEqual(cand.j(f"/api/cards/{code}/visibility", {"public": "0"})[0], 200)
        self.assertEqual(anon.j(f"/api/verify/{code}")[0], 404)
        self.assertEqual(anon.j("/api/verify/short")[0], 404)

        # stipend + accountability stats
        self.assertEqual(emp.j(f"/api/submissions/{sid}/paid", {})[0], 200)
        self.assertEqual(emp.j(f"/api/submissions/{sid}/paid", {})[0], 409)
        st, body = cand.j(f"/api/sprints/{s['id']}")
        sp = body["sprint"]
        self.assertEqual((sp["employer_submissions"], sp["employer_reviewed"], sp["employer_paid"]), (1, 1, 1))
        self.assertIsNotNone(sp["employer_avg_review_hours"])

        # Mutual Reveal + consent-based messaging
        self.assertEqual(cand.j(f"/api/submissions/{sid}/messages")[0], 403)
        self.assertEqual(emp.j(f"/api/submissions/{sid}/messages", {"body": "hi"})[0], 403)
        self.assertEqual(cand.j(f"/api/submissions/{sid}/reveal", {})[0], 404)
        self.assertEqual(cand.j(f"/api/submissions/{sid}/reveal-response", {"accept": "1"})[0], 409)
        self.assertEqual(emp.j(f"/api/submissions/{sid}/reveal", {})[0], 200)
        self.assertEqual(emp.j(f"/api/submissions/{sid}/reveal", {})[0], 409)
        self.assertEqual(emp.j(f"/api/submissions/{sid}/reveal-response", {"accept": "1"})[0], 404)
        self.assertEqual(cand.j(f"/api/submissions/{sid}/reveal-response", {"accept": "yes"})[0], 400)
        self.assertEqual(cand.j(f"/api/submissions/{sid}/reveal-response", {"accept": "1"})[0], 200)
        st, body = emp.j(f"/api/sprints/{s['id']}/submissions")
        self.assertEqual(body["submissions"][0]["candidate_name"], "Grace Hopper")
        self.assertEqual(body["submissions"][0]["candidate_email"], cand.email)
        st, body = cand.j("/api/my/submissions")
        mine = [x for x in body["submissions"] if x["submission_id"] == sid][0]
        self.assertEqual(mine["employer_contact_email"], emp.email)

        st, body = emp.j(f"/api/submissions/{sid}/messages", {"body": "Loved your work. Free for a call?"})
        self.assertEqual(st, 201, body)
        st, body = cand.j(f"/api/submissions/{sid}/messages", {"body": "Yes! Tuesday works."})
        self.assertEqual(st, 201)
        self.assertEqual([m["mine"] for m in body["messages"]], [0, 1])
        self.assertEqual(other_emp.j(f"/api/submissions/{sid}/messages")[0], 404)
        self.assertEqual(cand.j(f"/api/submissions/{sid}/messages", {"body": "   "})[0], 400)

        # second Sprint: attach the Proof Card as carried-over evidence
        s2 = self.make_sprint(other_emp, title="Design a rate limiter")
        st, body = cand.j(f"/api/sprints/{s2['id']}/start", {})
        sid2 = body["submission_id"]
        self.assertEqual(cand.j(f"/api/submissions/{sid2}/submit",
                                {"work": "token bucket per key with redis " * 2, "cards": "AAAAAAAAAAAA"})[0], 400)
        self.assertEqual(cand.j(f"/api/submissions/{sid2}/submit",
                                {"work": "token bucket per key with redis " * 2, "cards": "bad"})[0], 400)
        self.assertEqual(cand.j(f"/api/submissions/{sid2}/submit",
                                {"work": "token bucket per key with redis " * 2, "link": "javascript:alert(1)"})[0], 400)
        st, body = cand.j(f"/api/submissions/{sid2}/submit",
                          {"work": "token bucket per key with redis " * 2, "cards": f"{code}, {code}"})
        self.assertEqual(st, 200, body)
        self.assertEqual(self.sql("SELECT cards FROM submissions WHERE id = ?", (sid2,))[0][0], code)
        st, body = other_emp.j(f"/api/submissions/{sid2}/cards")
        self.assertEqual(st, 200)
        self.assertEqual([c["code"] for c in body["cards"]], [code])
        self.assertEqual(emp.j(f"/api/submissions/{sid2}/cards")[0], 404)
        # the second employer still cannot see the name
        st, _, raw = other_emp.call(f"/api/sprints/{s2['id']}/submissions")
        self.assertNotIn(b"Grace", raw)

    def test_07_curveball_timing(self):
        emp = self.new_user("employer")
        cand = self.new_user("candidate")
        s = self.make_sprint(emp, curveball_after_min="30")
        st, body = cand.j(f"/api/sprints/{s['id']}/start", {})
        sid = body["submission_id"]
        st, body = cand.j("/api/my/submissions")
        mine = [x for x in body["submissions"] if x["submission_id"] == sid][0]
        self.assertIsNone(mine["curveball"])
        self.assertEqual(mine["curveball_at"] - mine["started_at"], 1800)
        st, body = cand.j(f"/api/submissions/{sid}/submit", {"work": "an early answer that skips the curveball"})
        self.assertEqual(st, 409)
        self.assertIn("Curveball", body["error"])
        self.sql("UPDATE submissions SET started_at = started_at - 1801 WHERE id = ?", (sid,))
        st, body = cand.j("/api/my/submissions")
        mine = [x for x in body["submissions"] if x["submission_id"] == sid][0]
        self.assertTrue(mine["curveball"].startswith("Halfway"))
        self.assertEqual(cand.j(f"/api/submissions/{sid}/submit", {"work": "now handling the curveball properly"})[0], 200)

    def test_08_close_and_deadline(self):
        emp = self.new_user("employer")
        a, b, c = self.new_user("candidate"), self.new_user("candidate"), self.new_user("candidate")
        s = self.make_sprint(emp)
        sid_a = a.j(f"/api/sprints/{s['id']}/start", {})[1]["submission_id"]
        self.assertEqual(a.j(f"/api/sprints/{s['id']}/close", {})[0], 403)
        self.assertEqual(Client(self.base).j(f"/api/sprints/{s['id']}/close", {})[0], 401)
        st, body = emp.j(f"/api/sprints/{s['id']}/close", {})
        self.assertEqual(st, 200)
        self.assertEqual(body["sprint"]["is_open"], 0)
        self.assertEqual(b.j(f"/api/sprints/{s['id']}/start", {})[0], 409)
        self.assertNotIn(s["id"], [x["id"] for x in b.j("/api/sprints")[1]["sprints"]])
        self.assertEqual(b.j(f"/api/sprints/{s['id']}")[0], 404)
        # already-started candidates may still finish before the deadline
        self.assertEqual(a.j(f"/api/submissions/{sid_a}/submit", {"work": "finished after close, before deadline"})[0], 200)

        s2 = self.make_sprint(emp)
        sid_c = c.j(f"/api/sprints/{s2['id']}/start", {})[1]["submission_id"]
        yesterday = (self.today - datetime.timedelta(days=1)).isoformat()
        self.sql("UPDATE sprints SET deadline = ? WHERE id = ?", (yesterday, s2["id"]))
        st, body = c.j(f"/api/submissions/{sid_c}/submit", {"work": "too late but trying anyway"})
        self.assertEqual(st, 409)
        self.assertIn("deadline", body["error"])
        self.assertEqual(b.j(f"/api/sprints/{s2['id']}/start", {})[0], 409)
        self.assertIn(s2["id"], [x["id"] for x in c.j("/api/sprints")[1]["sprints"]])  # participant still sees it

    def test_09_decline_reveal(self):
        emp = self.new_user("employer")
        cand = self.new_user("candidate")
        s = self.make_sprint(emp)
        sid = self.start_and_submit(cand, s["id"])
        self.assertEqual(emp.j(f"/api/submissions/{sid}/reveal", {})[0], 200)
        self.assertEqual(cand.j(f"/api/submissions/{sid}/reveal-response", {"accept": "0"})[0], 200)
        st, body = emp.j(f"/api/submissions/{sid}/reveal", {})
        self.assertEqual(st, 409)
        self.assertIn("declined", body["error"])
        self.assertEqual(cand.j(f"/api/submissions/{sid}/messages")[0], 403)
        st, body = emp.j(f"/api/sprints/{s['id']}/submissions")
        self.assertIsNone(body["submissions"][0]["candidate_email"])

    def test_10_injection_and_encoding(self):
        emp = self.new_user("employer")
        evil = "<script>alert(1)</script> \"quotes\" \\ back'slash; DROP TABLE users;--"
        s = self.make_sprint(emp, title=evil[:120])
        st, h, raw = emp.call(f"/api/sprints/{s['id']}")
        self.assertTrue(h["Content-Type"].startswith("application/json"))
        self.assertEqual(json.loads(raw)["sprint"]["title"], evil[:120])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM users")[0][0] > 0, True)
        # unicode round-trips, invalid UTF-8 and NUL are rejected
        st, body = emp.j("/api/profile", {"display_name": "Zoë 🚀 李", "headline": "", "company": "Ünïcode GmbH"})
        self.assertEqual(st, 200, body)
        self.assertEqual(body["user"]["display_name"], "Zoë 🚀 李")
        st, _, _ = emp.call("/api/profile", raw_body=b"display_name=%C3%28&company=x")
        self.assertEqual(st, 400)
        st, _, _ = emp.call("/api/profile", raw_body=b"display_name=a%00b&company=x")
        self.assertEqual(st, 400)
        st, _, _ = emp.call("/api/profile", raw_body=b"display_name=bad%zz&company=x")
        self.assertEqual(st, 400)
        st, _, _ = emp.call("/api/profile", raw_body=b"display_name=line%0Abreak&company=x")
        self.assertEqual(st, 400)
        st, _, _ = emp.call("/api/profile", raw_body=b"&".join(b"f%d=1" % i for i in range(40)))
        self.assertEqual(st, 400)

    def test_11_malformed_http(self):
        p = self.port
        self.assertIn(b" 400 ", raw_http(p, b"GARBAGE\r\n\r\n"))
        self.assertIn(b" 400 ", raw_http(p, b"GET / HTTP/2.0\r\n\r\n"))
        self.assertIn(b" 400 ", raw_http(p, b"GET nopath HTTP/1.1\r\n\r\n"))
        self.assertIn(b" 400 ", raw_http(p, b"POST /api/login HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"))
        self.assertIn(b" 400 ", raw_http(p, b"POST /api/login HTTP/1.1\r\nContent-Length: -1\r\n\r\n"))
        self.assertIn(b" 413 ", raw_http(p, b"POST /api/login HTTP/1.1\r\nContent-Length: 999999999\r\n\r\n"))
        self.assertIn(b" 413 ", raw_http(p, b"GET / HTTP/1.1\r\nX-Big: " + b"a" * 20000 + b"\r\n\r\n"))
        self.assertIn(b" 400 ", raw_http(p, b"GET /" + b"a" * 1500 + b" HTTP/1.1\r\n\r\n"))
        self.assertIn(b" 405 ", raw_http(p, b"DELETE /api/me HTTP/1.1\r\n\r\n"))
        # unknown API routes do not reveal themselves to anonymous clients
        self.assertIn(b" 401 ", raw_http(p, b"GET /api/nothing HTTP/1.1\r\n\r\n"))
        self.assertEqual(self.new_user("candidate").j("/api/nothing")[0], 404)
        self.assertIn(b" 200 ", raw_http(p, b"GET /health?x=1 HTTP/1.1\r\n\r\n"))
        big = b"a=" + b"x" * (300 * 1024)
        self.assertIn(b" 413 ", raw_http(p, b"POST /api/login HTTP/1.1\r\nContent-Length: %d\r\n\r\n" % len(big)))
        # forged / garbage cookies are just "not logged in"
        self.assertIn(b" 401 ", raw_http(p, b"GET /api/me HTTP/1.1\r\nCookie: co_session=" + b"f" * 64 + b"\r\n\r\n"))
        self.assertIn(b" 401 ", raw_http(p, b"GET /api/me HTTP/1.1\r\nCookie: ;;; co_session=; x\r\n\r\n"))

    def test_12_slow_client_does_not_block(self):
        slow = socket.create_connection(("127.0.0.1", self.port))
        slow.sendall(b"GET /health HTTP/1.1\r\n")  # never finishes the headers
        try:
            t0 = time.time()
            results = []

            def hit():
                results.append(urllib.request.urlopen(self.base + "/health", timeout=5).status)

            threads = [threading.Thread(target=hit) for _ in range(30)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(results, [200] * 30)
            self.assertLess(time.time() - t0, 3)
        finally:
            slow.close()

    def test_13_session_expiry(self):
        u = self.new_user("candidate")
        self.assertEqual(u.j("/api/me")[0], 200)
        self.sql("UPDATE sessions SET expires_at = 0 WHERE user_id = ?", (u.user["id"],))
        self.assertEqual(u.j("/api/me")[0], 401)

    def test_14_concurrent_writes(self):
        emp = self.new_user("employer")
        s = self.make_sprint(emp)
        cands = [self.new_user("candidate") for _ in range(12)]
        errors = []

        def go(c):
            try:
                self.start_and_submit(c, s["id"])
            except AssertionError as e:
                errors.append(e)

        threads = [threading.Thread(target=go, args=(c,)) for c in cands]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        st, body = emp.j(f"/api/sprints/{s['id']}/submissions")
        self.assertEqual(len(body["submissions"]), 12)
        self.assertEqual(len({x["candidate"] for x in body["submissions"]}), 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
