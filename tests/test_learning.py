"""Check the lesson contract, practice draws, navigation, and retained login rules."""
import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient


class LearningModulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        import sys
        previous = {name: os.environ.get(name) for name in ("SITE_DB_PATH", "STUDY_SESSION_SECRET")}
        cls.addClassCleanup(cls.restore_env, previous)
        os.environ["SITE_DB_PATH"] = str(Path(temp.name) / "learning.db")
        os.environ["STUDY_SESSION_SECRET"] = "module-test-secret-with-at-least-32-chars"
        loaded = sys.modules.get("backend.main")
        if loaded is not None:
            old_path = loaded.DB_PATH
            cls.addClassCleanup(setattr, loaded, "DB_PATH", old_path)
            loaded.DB_PATH = Path(os.environ["SITE_DB_PATH"])
        from backend.main import app
        cls.app = app

    @staticmethod
    def restore_env(previous):
        for name, original in previous.items():
            if original is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = original

    def test_each_module_page_has_distinct_nav_entry(self):
        with TestClient(self.app, base_url="https://study.test", follow_redirects=False) as c:
            for url in ["/", "/knowledge", "/knowledge/euclidean-kkt", "/ode", "/complex-functions"]:
                r = c.get(url)
                self.assertEqual(r.status_code, 200, url)
                self.assertEqual(r.text.count('class="module-nav-link"'), 2, url)
                self.assertIn('href="/ode"', r.text)
                self.assertIn('href="/complex-functions"', r.text)
            self.assertIn('data-module="ode"', c.get("/ode").text)
            self.assertIn('data-module="complex"', c.get("/complex-functions").text)
            self.assertEqual(c.get("/problems-page").status_code, 303)
            self.assertEqual(c.get("/problems").status_code, 401)
            self.assertEqual(c.get("/mypage").status_code, 303)

    def test_course_schema_and_sources(self):
        with TestClient(self.app, base_url="https://study.test") as c:
            for name in ["ode", "complex"]:
                slug = f"/api/learning/{name}"
                payload = c.get(slug).json()
                self.assertGreaterEqual(len(payload["sections"]), 7, name)
                self.assertGreaterEqual(payload["total"], 24, name)
                self.assertNotIn("problems", payload, "Bank must be drawn one question at a time")
                self.assertEqual(sum(t["count"] for t in payload["topics"]), payload["total"])
                self.assertGreaterEqual(len(payload["references"]), 2)
                self.assertTrue(any(urlsplit(s.get("url", "")).scheme == "https" for s in payload["references"]))
                for section in payload["sections"]:
                    self.assertTrue(section["title"] and section["body"])
                    self.assertTrue(section["example"]["prompt"] and section["example"]["solution"])
            self.assertEqual(c.get("/api/learning/unknown").status_code, 404)

    def test_draw_exhaustion_filtering_and_uniqueness(self):
        with TestClient(self.app, base_url="https://study.test") as c:
            for name in ["ode", "complex"]:
                endpoint = f"/api/learning/{name}"
                lesson = c.get(endpoint).json()
                bank = json.loads((Path(__file__).resolve().parents[1] / "learning-content" / f"{name}.json").read_text())
                counts = Counter(p.get("category", p["topic"]) for p in bank["problems"])
                self.assertEqual(len(counts), 10 if name == "complex" else 8)
                self.assertGreaterEqual(min(counts.values()), 3)
                self.assertEqual({t["name"]:t["count"] for t in lesson["topics"]}, dict(counts))
                self.assertEqual(len({p["prompt"] for p in bank["problems"]}), lesson["total"])
                seen = []
                params = {}
                for _ in range(lesson["total"] + 1):
                    r = c.get(endpoint + "/practice", params=params)
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(r.headers["Cache-Control"], "no-store")
                    d = r.json()
                    self.assertEqual(d["total"], lesson["total"])
                    p = d["problem"]
                    self.assertTrue(p["prompt"] and p["solution"])
                    self.assertRegex(p["id"], r"^[a-zA-Z0-9_-]{1,80}$")
                    if len(seen) == lesson["total"]:
                        self.assertTrue(d["restarted"])
                        self.assertNotEqual(p["id"], seen[-1], "No immediate repeat at a new round")
                    else:
                        self.assertFalse(d["restarted"])
                        self.assertNotIn(p["id"], seen)
                    seen.append(p["id"])
                    params = {"seen": ",".join(seen), "previous": seen[-1]}
                topic = lesson["topics"][0]
                d = c.get(endpoint + "/practice", params={"topic": topic["name"]}).json()
                self.assertEqual(d["problem"].get("category", d["problem"]["topic"]), topic["name"])
                self.assertEqual(d["total"], topic["count"])
                self.assertEqual(c.get(endpoint + "/practice", params={"topic": "NOT A TOPIC"}).status_code, 404)
                self.assertEqual(c.get(endpoint + "/practice", params={"seen": "x" * 5000}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
