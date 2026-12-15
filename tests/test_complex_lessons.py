"""Contract tests for the illustrated complex-functions lessons."""
import json
import math
import unittest
from pathlib import Path
from xml.etree import ElementTree

from backend import learning


ROOT = Path(__file__).resolve().parents[1]


class ComplexLessonsTest(unittest.TestCase):
    def test_chapters_and_original_practice_ids(self):
        course = learning.course("complex")
        self.assertEqual(len(course["sections"]), 10)
        self.assertGreater(len(course["problems"]), 32)
        self.assertEqual(
            [p["id"] for p in course["problems"][:32]],
            [f"cx-{n:02d}" for n in range(1, 33)],
        )
        overview = learning.overview("complex")
        self.assertEqual(overview["total"], len(course["problems"]))
        for title in ("複素フーリエ級数", "ラプラス変換"):
            self.assertGreaterEqual(next(t["count"] for t in overview["topics"] if t["name"] == title), 3)
            self.assertEqual(learning.practice_topic(learning.draw("complex", topic=title)["problem"]), title)

    def test_figures_have_valid_svg_assets_and_accessible_descriptions(self):
        overview = learning.overview("complex")
        diagrams = [s["figure"] for s in overview["sections"] if "figure" in s]
        allowed = {"paths", "annulus", "residue", "fourier", "laplace"}
        self.assertEqual({d["key"] for d in diagrams}, allowed)
        self.assertEqual(len(diagrams), len(allowed))
        js = (ROOT / "static/learning.js").read_text()
        for diagram in diagrams:
            self.assertIn(json.dumps(diagram["key"]), js)
            self.assertTrue(diagram["alt"] and diagram["caption"])
            markup = ElementTree.parse(ROOT / "static" / "complex-figures" / (diagram["key"] + ".svg"))
            self.assertEqual(markup.getroot().attrib["viewBox"], "0 0 440 226")

    def test_worked_residue_fourier_and_laplace_results(self):
        for radius, expected in [(0.5, 0j), (2, -math.pi * 1j), (4, 0j)]:
            total = 0j
            for k in range(1024):
                z = radius * complex(math.cos(k * math.tau / 1024), math.sin(k * math.tau / 1024))
                total += 1j * z / ((z - 1) * (z - 3)) * math.tau / 1024
            self.assertAlmostEqual(abs(total - expected), 0)
        for k in range(16):
            t = k * math.tau / 16
            expected = 2 + math.cos(t) - 2 * math.sin(2 * t)
            E = complex(math.cos(t), math.sin(t))
            actual = 2 + (E + 1 / E) / 2 + 1j * (E**2 - E**-2)
            self.assertAlmostEqual(abs(actual - expected), 0)
        for s in (0.5, 1, 1 + 2j, 3 + 4j):
            self.assertAlmostEqual(abs(3 / (s + 2) + 1 / ((s + 2) * (s + 1))
                                       - (1 / (s + 1) + 2 / (s + 2))), 0)

