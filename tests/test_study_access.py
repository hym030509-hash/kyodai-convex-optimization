"""Verify archive access and per-account records on a temporary database."""
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient


class StudyAccessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        p = Path(cls.work.name) / "test.db"
        previous = {name: os.environ.get(name) for name in ("SITE_DB_PATH", "STUDY_SESSION_SECRET")}
        cls.addClassCleanup(cls.restore_env, previous)
        os.environ["SITE_DB_PATH"] = str(p)
        os.environ["STUDY_SESSION_SECRET"] = "temporary-test-only-session-secret-1000"
        from backend import main
        from scripts.import_problem_year import FIELDS

        cls.server = main
        main.DB_PATH = p
        main.init_study_tables()
        with sqlite3.connect(p) as db:
            db.executescript("""
                CREATE TABLE problems (id TEXT PRIMARY KEY, year TEXT, problem TEXT, type TEXT,
                    difficulty TEXT, common_text TEXT, problem_text TEXT, solution_text TEXT, latex_source TEXT);
                CREATE TABLE problem_topics (problem_id TEXT, topic TEXT);
                CREATE TABLE problem_keywords (problem_id TEXT, keyword TEXT);
            """)
            seed = [q for path in main.DATA_DIR.glob("H*.json")
                    for q in json.loads(path.read_text(encoding="utf-8"))]
            db.executemany("INSERT INTO problems VALUES (?,?,?,?,?,?,?,?,?)",
                           [tuple(q.get(field) for field in FIELDS) for q in seed])

    @staticmethod
    def restore_env(previous):
        for name, original in previous.items():
            if original is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = original

    def client(self):
        return TestClient(self.server.app, base_url="https://study.test", follow_redirects=False)

    def signup_and_login(self, c, username, target):
        attrs = {"username": username, "password": "temporary-example-password", "next": target}
        r = c.post("/register", data=attrs, headers={"Origin": "https://study.test"})
        self.assertEqual(r.status_code, 303)
        r = c.post("/login", data=attrs, headers={"Origin": "https://study.test"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["Location"], target)
        self.assertIn("study_session=", r.headers["Set-Cookie"])
        self.assertIn("secure", r.headers["Set-Cookie"].lower())
        self.assertIn("httponly", r.headers["Set-Cookie"].lower())

    def test_guest_pages_redirect_without_exam_text(self):
        with self.client() as c:
            self.assertEqual(c.get("/").status_code, 200)
            self.assertIn("ログイン", c.get("/").text)
            for path in ("/problems-page", "/problems-page?year=2012", "/problems-page?view=all",
                         "/problem/H25-iv", "/mypage"):
                r = c.get(path)
                self.assertEqual(r.status_code, 303, path)
                target = urlsplit(r.headers["Location"])
                self.assertEqual(target.path, "/login")
                self.assertEqual(parse_qs(target.query)["next"], [path])
                self.assertEqual(r.headers["Cache-Control"], "private, no-store")
                self.assertNotIn("解答例", r.text)
            self.assertIn('value="/problems-page?year=2012"', c.get("/login?next=%2Fproblems-page%3Fyear%3D2012").text)

    def test_original_mock_sets_are_linked_and_private(self):
        with self.client() as c:
            guest = c.get("/mock-exams")
            self.assertEqual(guest.status_code, 303)
            self.assertEqual(guest.headers["Cache-Control"], "private, no-store")
            self.assertNotIn("単体への射影", guest.text)
            self.assertNotIn("最急降下法とジグザグ", guest.text)
            self.signup_and_login(c, "mock-exam-user", "/mock-exams")
            self.assertIn('href="/mock-exams"', c.get("/problems-page").text)
            mock = c.get("/mock-exams")
            self.assertEqual(mock.status_code, 200)
            self.assertEqual(mock.headers["Cache-Control"], "private, no-store")
            for number, title in (
                ("01", "制約つき二次計画"),
                ("02", "単体への射影とその安定性"),
                ("03", "最急降下法とジグザグ"),
            ):
                self.assertIn(title, mock.text)
                self.assertIn(f'href="#mock-{number}"', mock.text)
                for subpart in ("i", "ii", "iii", "iv"):
                    self.assertIn(f'id="mock-{number}-{subpart}"', mock.text)
                    self.assertIn(f'href="#mock-{number}-{subpart}"', mock.text)
            self.assertEqual(mock.text.count("<details>"), 12)
            self.assertEqual(mock.text.count("<summary>解答・解説を表示</summary>"), 12)
            self.assertEqual(len(c.get("/problems").json()), 31)
            c.get("/logout")
            self.assertEqual(c.get("/mock-exams").status_code, 303)

    def test_guest_api_denies_both_catalog_and_records(self):
        with self.client() as c:
            for path in ("/problems", "/problems/H23-i", "/metadata", "/study-dashboard",
                         "/my-mistakes", "/mypage-stats", "/year-progress", "/recent-solved",
                         "/is-mistake/H23-i", "/is-solved/H23-i"):
                r = c.get(path)
                self.assertEqual(r.status_code, 401, path)
                self.assertEqual(r.json(), {"detail": "Login required"})
                self.assertEqual(r.headers["Cache-Control"], "private, no-store")
            for path in ("/add-mistake/H23-i", "/mark-solved/H23-i", "/remove-mistake/H23-i"):
                self.assertEqual(c.post(path).status_code, 401)
            self.assertEqual(c.get("/mistake-topic-stats").status_code, 404)

    def test_next_exam_uses_latest_year_and_is_per_account(self):
        with self.client() as a, self.client() as b:
            self.signup_and_login(a, "next-exam-first", "/mypage")
            self.signup_and_login(b, "next-exam-second", "/mypage")
            self.assertEqual(a.get("/study-dashboard").json()["next_exam"]["problem_id"], "H29-i")
            a.post("/mark-solved/H24-i")
            a.post("/mark-solved/H24-ii")
            self.assertEqual(a.get("/study-dashboard").json()["next_exam"]["problem_id"], "H24-iii")
            self.assertEqual(b.get("/study-dashboard").json()["next_exam"]["problem_id"], "H29-i")
            for problem in ("H24-iii", "H24-iv", "H24-v"):
                a.post(f"/mark-solved/{problem}")
            self.assertEqual(a.get("/study-dashboard").json()["next_exam"]["problem_id"], "H29-i")
            for problem in a.get("/problems").json():
                a.post("/mark-solved/" + problem["id"])
            self.assertIsNone(a.get("/study-dashboard").json()["next_exam"])
            self.assertEqual(b.get("/study-dashboard").json()["next_exam"]["problem_id"], "H29-i")

    def test_return_target_only_allows_local_study_pages(self):
        with self.client() as c:
            self.signup_and_login(c, "target-test", "/problems-page?year=2012")
            for other in ("//external.example", "https://external.example", "/admin"):
                r = c.get("/login", params={"next": other})
                self.assertEqual(r.headers["Location"], "/mypage")
            self.assertEqual(c.get("/login", params={"next": "/problems-page?year=2012#H24-iii"}).headers["Location"],
                             "/problems-page?year=2012#H24-iii")

    def test_module_practice_records_and_review_mode_are_per_account(self):
        prefix = "/api/learning"
        records = "/api/learning-records"
        with self.client() as guest, self.client() as a, self.client() as b:
            self.assertEqual(guest.get(f"{records}/ode").status_code, 401)
            self.assertEqual(guest.get(f"{prefix}/ode/practice?mode=review").status_code, 401)
            self.assertEqual(guest.post(f"{records}/ode/ode-1", data={"state": "review"}).status_code, 401)
            self.assertEqual(guest.get(f"{prefix}/ode/practice").status_code, 200)
            self.signup_and_login(a, "practice-a", "/ode?mode=unseen#practice")
            self.signup_and_login(b, "practice-b", "/complex-functions")
            total = a.get(f"{prefix}/ode").json()["total"]
            question = a.get(f"{prefix}/ode/practice").json()["problem"]
            problem_id = question["id"]
            self.assertEqual(a.get(f"{prefix}/ode/practice?mode=review").json()["problem"], None)
            self.assertEqual(a.post(f"{records}/ode/does-not-exist", data={"state": "review"}).status_code, 404)
            self.assertEqual(a.post(f"{records}/ode/{problem_id}", data={"state":"bad"}).status_code, 422)
            saved = a.post(f"{records}/ode/{problem_id}", data={"state": "review"}).json()
            self.assertEqual(saved["review"], 1)
            self.assertEqual(a.get(f"{prefix}/ode/practice?mode=review").json()["problem"]["id"], problem_id)
            self.assertEqual(a.get(f"{prefix}/ode/practice?mode=unseen").json()["total"], total - 1)
            self.assertEqual(b.get(f"{records}/ode").json()["records"], {})
            self.assertIsNone(b.get(f"{prefix}/ode/practice?mode=review").json()["problem"])
            self.assertEqual(a.post(f"{records}/ode/{problem_id}", data={"state":"solved"}).json()["solved"], 1)
            result = a.get("/study-dashboard").json()
            self.assertEqual(result["total"]["solved"], 0)
            self.assertEqual(result["learning"][0]["solved"], 1)
            self.assertEqual(result["learning"][0]["review"], 0)
            self.assertEqual(a.post(f"{records}/ode/{problem_id}", data={"state":"clear"}).json()["records"], {})
            self.assertEqual(a.get(f"{prefix}/ode/practice?mode=unseen").json()["total"], total)
            self.assertEqual(a.get(f"{records}/ode").headers["Cache-Control"], "private, no-store")

    def test_legacy_shared_wrong_answers_are_preserved_not_attributed(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "legacy.db"
            with sqlite3.connect(p) as db:
                db.executescript("""
                    CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT);
                    CREATE TABLE mistakes (user_id INTEGER, problem_id TEXT, created_at TEXT,
                                           PRIMARY KEY (user_id, problem_id));
                    INSERT INTO users VALUES (1, 'first', 'test'), (2, 'second', 'test');
                    INSERT INTO mistakes VALUES (1, 'H23-i', '2026-01-01'),
                                                (2, 'H24-i', '2026-01-02');
                """)
            with patch.object(self.server, "DB_PATH", p), patch.dict(os.environ, STUDY_LEGACY_SHARED_USER="1"):
                self.server.init_study_tables()
                self.server.init_study_tables()
            with sqlite3.connect(p) as db:
                self.assertEqual(db.execute("SELECT user_id, problem_id FROM study_mistakes").fetchall(),
                                 [(2, "H24-i")])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM mistakes").fetchone(), (2,))

    def test_records_are_private_complete_consistent_and_persistent(self):
        with self.client() as a, self.client() as b:
            self.signup_and_login(a, "study-a", "/mypage")
            self.signup_and_login(b, "study-b", "/mypage")
            archive = a.get("/problems").json()
            self.assertEqual(len(archive), 31)
            self.assertEqual(a.get("/problems/H24-iii").json()["solution_text"],
                             next(x["solution_text"] for x in archive if x["id"] == "H24-iii"))
            self.assertEqual(a.get("/problems/unknown").status_code, 404)
            self.assertEqual(a.post("/mark-solved/unknown").status_code, 404)
            self.assertEqual(a.post("/add-mistake/unknown").status_code, 404)
            self.assertEqual(a.post("/add-mistake/H24-ii", headers={"Origin": "https://other.test"}).status_code, 403)
            for q in ["H23-i", "H23-ii", "H23-iii", "H23-iv", "H24-i", "H25-iv"]:
                self.assertEqual(a.post("/mark-solved/" + q).json(), {"success": True})
            a.post("/mark-solved/H23-i")  # Repeat is idempotent.
            a.post("/add-mistake/H25-iv")
            a.post("/add-mistake/H25-iv")
            a.post("/add-mistake/H24-ii")
            b.post("/add-mistake/H26-i")
            ad = a.get("/study-dashboard").json()
            bd = b.get("/study-dashboard").json()
            self.assertEqual(ad["total"], {"problems": 31, "solved": 6, "mistakes": 2, "rate": 19.4})
            self.assertEqual(bd["total"]["solved"], 0)
            self.assertEqual({m["problem_id"] for m in bd["mistakes"]}, {"H26-i"})
            self.assertEqual(len(ad["solved"]), 6)
            self.assertEqual(next(y for y in ad["years"] if y["year"] == "2011")["rate"], 100.0)
            self.assertEqual(a.get("/is-mistake/H25-iv").json(), {"saved": True})
            self.assertEqual(b.get("/is-mistake/H25-iv").json(), {"saved": False})
            a.post("/remove-mistake/H25-iv")
            self.assertEqual(a.get("/study-dashboard").json()["total"]["mistakes"], 1)
            self.assertEqual(a.get("/is-solved/H25-iv").json(), {"solved": True})
            a.get("/logout")
            self.assertEqual(a.get("/study-dashboard").status_code, 401)
            a.post("/login", data={"username": "study-a", "password": "temporary-example-password"})
            self.assertEqual(a.get("/study-dashboard").json()["total"]["solved"], 6)


if __name__ == "__main__":
    unittest.main()
