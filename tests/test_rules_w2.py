"""Threshold/exception expectations from plan 5.4, 5.7 and chapter 6."""

import unittest
import json
from pathlib import Path

from tests.test_cursor_distance import snapshot_at
from worker.rules import r01, r02, r03, r04, r05, r06, r07, r10
from worker.rules.engine import axe_target_size_result, evaluate_axe, evaluate_step
from worker.schemas import ElementSnapshot


def target(size=20, **changes):
    data = snapshot_at(0, 0).model_dump()
    data.update(bbox={"x": 0, "y": 0, "width": size, "height": size},
                in_first_view=True, first_view_scroll_px=0)
    data.update(changes)
    return ElementSnapshot.model_validate(data)


def neighbor(center_x):
    return {"role": "button", "name": "Other", "bbox": {
        "x": center_x - 10, "y": 0, "width": 20, "height": 20,
    }}


class RulesW2Tests(unittest.TestCase):
    def test_r01_wide_neighbor_bbox_and_benchmark_labels(self):
        labels = json.loads((Path(__file__).resolve().parents[1] /
                            "benchmark/labels/sb-admin-2.json").read_text())
        self.assertIn({"rule": "R01", "target": "#customCheck"}, labels["cases"]["small"])
        self.assertEqual(labels["cases"]["baseline"], [])
        # Small center (8,10), link starts at y=19.2: distance 9.2 < 12,
        # even though the 345px-wide link's center is far away.
        for height in (20, 30):
            item = target(bbox={"x": 0, "y": 0, "width": 16, "height": 20},
                          nearby_targets=[{"role": "link", "name": "Forgot Password",
                                           "bbox": {"x": 0, "y": 19.2, "width": 345, "height": height}}])
            self.assertEqual(r01.evaluate(item).rule_id, "R01")
        for distance, fails in ((11.9, True), (12, False), (12.1, False)):
            item = target(20, nearby_targets=[{"role": "link", "name": "Wide",
                          "bbox": {"x": 0, "y": 10 + distance, "width": 345, "height": 30}}])
            self.assertEqual(r01.evaluate(item) is not None, fails)
        self.assertIsNone(r01.evaluate(target(44)))

    def test_r01_spacing_boundaries_inline_and_recommendation(self):
        # Target center (10,10): distance 23 => overlapping radius-12 circles.
        crowded = target(20, nearby_targets=[neighbor(33)])
        self.assertEqual(r01.evaluate(crowded).severity, "high")
        # Distance 24 => just tangent, spacing exception applies.
        self.assertIsNone(r01.evaluate(target(20, nearby_targets=[neighbor(34)])))
        self.assertIsNone(r01.evaluate(target(20)))
        self.assertIsNone(r01.evaluate(target(20, inline_in_text=True), axe_violation=True))
        self.assertEqual(r01.evaluate(target(24)).severity, "low")
        self.assertEqual(r01.evaluate(target(43), mobile=True).severity, "medium")
        self.assertIsNone(r01.evaluate(target(44)))
        self.assertIsNone(r01.evaluate(crowded, axe_violation=False))
        self.assertEqual(r01.evaluate(target(20), axe_violation=True).severity, "high")

    def test_r02_r10_only_axe_violations(self):
        self.assertEqual(r02.evaluate("color-contrast").rule_id, "R02")
        self.assertIsNone(r02.evaluate("color-contrast-enhanced"))
        for rule in ("button-name", "link-name", "label", "select-name"):
            self.assertEqual(r10.evaluate(rule).rule_id, "R10")
        self.assertIsNone(r10.evaluate("region"))
        self.assertTrue(r10.evaluate("label", is_reference=True).is_reference)

    def test_r03_only_click_and_noise_filtered_no_change(self):
        self.assertEqual(r03.evaluate("click", "no_change").rule_id, "R03")
        for effect in ("dom_mutation", "modal_change", "url_change"):
            self.assertIsNone(r03.evaluate("click", effect))
        self.assertIsNone(r03.evaluate("type", "no_change"))
        with self.assertRaises(ValueError):
            r03.evaluate("click", "unknown")

    def test_r04_and_r05_use_collector_and_core_decisions(self):
        data = target().model_dump()
        data.update(occluded=True, occluder={
            "tag": "div", "role": None, "name": "Banner", "bbox": data["bbox"],
        })
        self.assertEqual(r04.evaluate(ElementSnapshot.model_validate(data)).rule_id, "R04")
        self.assertIsNone(r04.evaluate(target()))
        self.assertEqual(r05.evaluate("loop").severity, "high")
        for reason in (None, "success", "budget_exceeded", "gave_up"):
            self.assertIsNone(r05.evaluate(reason))

    def test_r06_first_target_criterion(self):
        # ADR 0009: 화면이 로드된 뒤 처음 행동하는 대상(click·type·select)이 로드 시 첫 화면 밖이면 R06
        outside = target(in_first_view=False, first_view_scroll_px=120)
        # 첫 행동이 화면 밖 → R06 (측정값은 보이게 하는 데 필요한 스크롤)
        self.assertEqual(r06.evaluate(outside, action="click", is_first_target=True).measured, 120)
        # 첫 행동이 type이고 화면 밖 → R06
        self.assertEqual(r06.evaluate(outside, action="type", is_first_target=True).rule_id, "R06")
        # 첫 화면 안 → 없음
        self.assertIsNone(r06.evaluate(target(), action="click", is_first_target=True))
        # 두 번째 행동이 화면 밖 → 없음 (첫 행동은 화면 안의 다른 대상)
        tracker = r06.FirstTargetTracker()
        url = "http://127.0.0.1:8766/register.html"
        self.assertTrue(tracker.is_first_target(url, "type"))
        second = tracker.is_first_target(url, "click")
        self.assertFalse(second)
        self.assertIsNone(r06.evaluate(outside, action="click", is_first_target=second))

    def test_r06_late_and_horizontal_targets(self):
        # 로드 때 없던 요소(null)는 로드 시 첫 화면 밖이라고 볼 수 없다. 가로로만 밖이면 스크롤 0이어도 밖이다
        self.assertIsNone(r06.evaluate(target(in_first_view=False, first_view_scroll_px=None),
                                       action="click", is_first_target=True))
        self.assertIsNotNone(r06.evaluate(target(in_first_view=False, first_view_scroll_px=0),
                                          action="click", is_first_target=True))

    def test_r06_counts_first_target_again_on_each_screen(self):
        # 화면이 바뀔 때마다(내비게이션·SPA 라우트 변경) 첫 행동 대상을 다시 센다. 대상 행동은 click·type·select
        tracker = r06.FirstTargetTracker()
        steps = [("http://a.test/sign-in", "scroll"),   # 대상 행동이 아니다
                 ("http://a.test/sign-in", "type"),     # 이 화면의 첫 행동
                 ("http://a.test/sign-in", "click"),
                 ("http://a.test/products", "click"),   # 화면이 바뀐 뒤 첫 행동
                 ("http://a.test/products", "select")]
        self.assertEqual([tracker.is_first_target(url, action) for url, action in steps],
                         [False, True, False, True, False])
        tracker.new_screen()  # 같은 주소를 다시 불러온 페이지 로드
        self.assertTrue(tracker.is_first_target("http://a.test/products", "click"))

    def test_step_r06_follows_first_target_flag(self):
        outside = target(44, in_first_view=False, first_view_scroll_px=120)
        first = evaluate_step(outside, step_id=3, action="type", effect_type="dom_mutation", is_first_target=True)
        later = evaluate_step(outside, step_id=4, action="type", effect_type="dom_mutation", is_first_target=False)
        self.assertEqual([c.rule_id for c in first], ["R06"])
        self.assertEqual(later, [])

    def test_r07_top_tenth_width_boundary_ties_and_unmeasurable(self):
        # 10 targets: the largest ID alone is the upper 10%. Small = short side under 24px (ADR 0012).
        result = r07.evaluate([target(23.9)] * 10, list(range(1, 11)))
        self.assertEqual([i for i, item in enumerate(result) if item], [9])
        self.assertIsNone(r07.evaluate([target(24)], [10])[0])
        self.assertIsNone(r07.evaluate([target(20)], [0])[0])
        self.assertEqual(r07.evaluate([target(0)], [None]), [None])
        self.assertEqual(len([v for v in r07.evaluate([target()] * 2, [2, 2]) if v]), 2)
        with self.assertRaises(ValueError):
            r07.evaluate([target()], [])
        with self.assertRaises(ValueError):
            r07.evaluate([target()], [float("inf")])

    def test_r07_short_side_under_24px(self):
        # ADR 0012: 짧은 변 24px 미만(WCAG 2.5.8)만 지적한다. 기대값은 PM이 확정한 표다 (2026-12-02).
        # 대상이 하나뿐이면 그 대상이 경로의 상위 10%다.
        def flagged(width, height):
            item = target(bbox={"x": 0, "y": 0, "width": width, "height": height})
            return r07.evaluate([item], [5])[0] is not None
        self.assertTrue(flagged(23.9, 100))
        self.assertFalse(flagged(24, 100))   # 경계: 24는 지적하지 않는다
        self.assertTrue(flagged(100, 23.9))  # 가로·세로 중 짧은 변으로 본다
        self.assertFalse(flagged(167, 30))   # play33 선택 상자
        self.assertTrue(flagged(116, 20))    # point-nine RESERVATION: 판정과 다르지만 지적한다
        for width, height in ((279, 17), (20, 20), (13, 13), (8, 14), (6.5, 15)):
            self.assertTrue(flagged(width, height), (width, height))

    def test_r07_top_tenth_count_and_easy_path(self):
        # 대상 10개, 난이도 1~10, 모두 20x20: 상위 10%인 마지막 하나만
        result = r07.evaluate([target(20)] * 10, list(range(1, 11)))
        self.assertEqual([i for i, item in enumerate(result) if item], [9])
        # 대상 11개면 상위 ceil(11/10)=2개
        result = r07.evaluate([target(20)] * 11, list(range(1, 12)))
        self.assertEqual([i for i, item in enumerate(result) if item], [9, 10])
        # 모두 쉬운 경로(가장 어려운 이동이 1.2bit)에서도 상위 10%는 지적된다. 절대 하한은 발표 뒤에 정한다 (ADR 0012)
        result = r07.evaluate([target(20)] * 3, [0.4, 0.8, 1.2])
        self.assertEqual([i for i, item in enumerate(result) if item], [2])

    def test_step_bindings_and_axe_incomplete_not_promoted(self):
        items = evaluate_step(target(44), step_id=12, action="click", effect_type="no_change",
                              is_first_target=True)
        self.assertEqual([item.rule_id for item in items], ["R03"])
        self.assertEqual(items[0].step_id, 12)
        node = {"path_keys": [0], "is_reference": False, "in_viewport": True, "target": ["#a"]}
        results = {"violations": [], "passes": [], "incomplete": [
            {"id": "color-contrast", "nodes": [node]},
        ]}
        self.assertEqual(evaluate_axe(results, {0: 12}), [])
        self.assertIsNone(axe_target_size_result(results, 0))
        results["passes"] = [{"id": "target-size", "nodes": [node]}]
        self.assertFalse(axe_target_size_result(results, 0))
        results["violations"] = [{"id": "button-name", "nodes": [node]}]
        self.assertEqual(evaluate_axe(results, {0: 12}, {12: target()})[0].step_id, 12)
        with self.assertRaises(KeyError):
            evaluate_axe(results, {})
