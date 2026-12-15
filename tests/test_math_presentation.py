import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEX = re.compile(r'\\\[.*?\\\]|\\\(.*?\\\)|\$\$.*?\$\$|\$[^$\n]+\$', re.S)
RAW = re.compile(r'[∑∫∈≤≥∇√≠⁻²³ᵃᵗ]')


class MathPresentationTest(unittest.TestCase):
    def test_instructional_text_uses_tex_for_high_signal_symbols(self):
        def audit(node, path):
            if isinstance(node, list):
                for n, value in enumerate(node):
                    audit(value, f'{path}[{n}]')
            elif isinstance(node, dict):
                for key, value in node.items():
                    if key != 'alt':  # plain-language screen reader description
                        audit(value, f'{path}.{key}')
            elif isinstance(node, str):
                self.assertIsNone(RAW.search(TEX.sub('', node)), path)

        for directory in ('data', 'learning-content'):
            for p in (ROOT / directory).glob('*.json'):
                audit(json.loads(p.read_text()), str(p.relative_to(ROOT)))

    def test_all_math_pages_have_viewport_and_scoped_overflow_css(self):
        for path in (ROOT / 'templates').glob('*.html'):
            source = path.read_text()
            if 'window.MathJax' in source:
                self.assertIn('name="viewport"', source, path.name)
                self.assertIn('/static/math-readability.css', source, path.name)

    def test_learning_modules_share_chapter_navigation(self):
        page = (ROOT / 'templates/learning_module.html').read_text()
        js = (ROOT / 'static/learning.js').read_text()
        for control in ('chapter-select', 'topic-nav', 'chapter-position', 'lesson-list'):
            self.assertIn('id="' + control + '"', page)
            self.assertIn('find("' + control + '")', js)
        self.assertIn('hashchange', js)
        self.assertIn('aria-current', js)

    def test_residue_formulas_are_stacked_and_easy_to_find(self):
        content = json.loads((ROOT / 'learning-content' / 'complex.json').read_text())
        section = next(x for x in content['sections'] if x['title'] == '孤立特異点と留数')
        self.assertTrue(section['structured'])
        self.assertIn('【留数を求める】', section['body'])
        self.assertIn(r"\frac{g(a)}{h'(a)}", section['body'])
        self.assertIn(r'\frac{F^{(m-1)}(a)}{(m-1)!}', section['body'])
        self.assertGreaterEqual(section['body'].count(r'\['), 5)
        self.assertIn("\\[\n", section['example']['prompt'])
        self.assertIn(r'\frac{(1+2z)e^z}{z^2}', section['example']['prompt'])

    def test_legacy_formulas_are_not_wrapped_in_nested_math(self):
        h27 = json.loads((ROOT / 'data' / 'H27.json').read_text())
        solution = next(x['solution_text'] for x in h27 if x['id'] == 'H27-ii')
        self.assertIn(r'$f(x^*) \leq f(x_c)$', solution)
        self.assertNotIn(r'$\textbf{', solution)
        convex = (ROOT / 'templates' / 'knowledge_convex_function.html').read_text()
        self.assertIn('<td>$x^3$</td>', convex)
