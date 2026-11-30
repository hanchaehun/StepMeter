"""benchmark/baseline_dev.py: 개발 앱 베이스라인의 채점 단위 (브라우저·LLM 없이).

워커 Docker 이미지(infra/Dockerfile.worker)에는 이 스크립트와 개발 앱 정답 전체가 없다. 그 안에서는 건너뛰고,
저장소 전체를 받는 CI python 작업에서 돈다.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / 'benchmark/baseline_dev.py').exists():
    raise unittest.SkipTest('benchmark/baseline_dev.py가 없는 이미지')

from benchmark import baseline_dev  # noqa: E402
from benchmark.run_development import load_cases  # noqa: E402

LABELS = [{'rule': 'R02', 'target': 'form.user a.btn-primary'}]


class PathTests(unittest.TestCase):
    def test_every_task_has_a_path(self):
        tasks = {(case['app_id'], case['id']) for case in load_cases()}
        self.assertEqual(tasks, set(baseline_dev.PATHS))

    def test_label_marks_added(self):
        self.assertIn("'a[href],button,label,", baseline_dev.MARK_JS)


class UnitTests(unittest.TestCase):
    def test_same_rule_label_gives_label_target(self):
        self.assertEqual(baseline_dev.unit('R02', LABELS, '/register.html', 'a > b'),
                         ('R02', 'form.user a.btn-primary'))

    def test_other_rule_or_no_label_gives_own_name(self):
        self.assertEqual(baseline_dev.unit('R01', LABELS, '/register.html', 'a > b'), ('R01', '/register.html|a > b'))
        self.assertEqual(baseline_dev.unit('R02', None, '/', 'x'), ('R02', '/|x'))


class PredictionTests(unittest.TestCase):
    def test_axe_rows_without_rule_are_skipped_and_duplicates_count_once(self):
        screen = {'path': '/p', 'axe': [
            {'rule': 'R02', 'labels': LABELS, 'name': 'n1'},
            {'rule': 'R02', 'labels': LABELS, 'name': 'n2'},
            {'rule': None, 'labels': None, 'name': 'n3'},
            {'rule': 'R10', 'labels': [], 'name': 'n4'},
        ]}
        predictions = baseline_dev.axe_predictions({'a/b': {'screens': [screen, screen]}})
        self.assertEqual(predictions['cases']['a/b'], [
            {'rule': 'R02', 'target': 'form.user a.btn-primary'}, {'rule': 'R10', 'target': '/p|n4'}])

    def test_llm_answer_maps_screen_and_number(self):
        screens = [{'path': '/p', 'marks': [{'number': 1, 'labels': LABELS, 'name': 'btn'}]},
                   {'path': '/q', 'marks': [{'number': 1, 'labels': [], 'name': 'link'}]}]
        items = [{'screen': 1, 'number': 1, 'rule': 'R02'}, {'screen': 2, 'number': 1, 'rule': 'R01'},
                 {'screen': 3, 'number': 1, 'rule': 'R01'}, {'screen': 1, 'number': 9, 'rule': 'R01'}]
        self.assertEqual(baseline_dev.llm_keys(items, screens),
                         {('R02', 'form.user a.btn-primary'), ('R01', '/q|link')})

    @unittest.skipUnless(len(list((ROOT / 'benchmark/labels').glob('*.json'))) >= 4, '개발 앱 정답 전체가 없는 이미지')
    def test_truth_covers_all_cases(self):
        truth = baseline_dev.load_truth()
        self.assertEqual(len(truth), 32)
        self.assertEqual(sum(len(rows) for rows in truth.values()), 24)


if __name__ == '__main__':
    unittest.main()
