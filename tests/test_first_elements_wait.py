"""첫 화면 요소 기다리기 (worker/collect/collector.py wait_for_first_elements).

오아시스는 load가 끝나야(약 10초, 스테이징은 더 느림) 화면을 보여 줘서, 요소 0개를 3초만 기다리면
로딩 원만 보고 시도가 반복(loop)이나 오류로 끝났다. 기대값: 문서가 로딩 중이면 loading_max_ms까지,
로딩이 끝난 빈 화면은 지금처럼 max_ms까지만 기다린다.
"""

from __future__ import annotations

import time
import unittest
from unittest.mock import patch

from worker.collect import collector


class FakePage:
    def __init__(self, loading_until):
        self.loading_until = loading_until

    async def evaluate(self, _script):
        return time.monotonic() < self.loading_until


def elements_after(seconds):
    shown = time.monotonic() + seconds

    async def fake_observe(_page):
        return [{"el_id": 1}] if time.monotonic() >= shown else []
    return fake_observe


class FirstElementsWaitTests(unittest.IsolatedAsyncioTestCase):
    async def test_waits_past_max_while_document_is_loading(self):
        page = FakePage(loading_until=time.monotonic() + 5)
        with patch.object(collector, "observe", elements_after(0.6)):
            shown = await collector.wait_for_first_elements(page, max_ms=200, step_ms=50, loading_max_ms=2000)
        self.assertTrue(shown)

    async def test_loaded_empty_page_still_stops_at_max(self):
        page = FakePage(loading_until=0)
        start = time.monotonic()
        with patch.object(collector, "observe", elements_after(0.6)):
            shown = await collector.wait_for_first_elements(page, max_ms=200, step_ms=50, loading_max_ms=2000)
        self.assertFalse(shown)
        self.assertLess(time.monotonic() - start, 0.5)

    async def test_loading_wait_has_an_upper_bound(self):
        page = FakePage(loading_until=time.monotonic() + 60)
        start = time.monotonic()
        with patch.object(collector, "observe", elements_after(60)):
            shown = await collector.wait_for_first_elements(page, max_ms=100, step_ms=50, loading_max_ms=400)
        self.assertFalse(shown)
        self.assertLess(time.monotonic() - start, 1.0)


if __name__ == "__main__":
    unittest.main()
