"""손 모양 커서로만 클릭을 알리는 요소 수집 (worker/collect/README.md 수집 대상).

play33 예약 달력(Air Datepicker)은 역할·onclick·tabindex 없이 JS로 클릭을 붙인 div라 번호가 없어
날짜를 고를 수 없었다. 기대값은 README 규칙에서 정했다: 커서가 pointer로 시작되는 가장 바깥 요소만,
조작 요소 안·조작 요소를 품은 것·label은 제외, 이름이 없으면 자기 글자가 label_text다.
실행 전 `npm run build:collect` 필요.
"""

from __future__ import annotations

import unittest

from playwright.async_api import async_playwright

from worker.collect.collector import observe

PAGE = """<!doctype html><body style="margin:0;font:16px sans-serif">
<div id="cal" style="width:300px">
  <div style="cursor:pointer;width:32px;height:32px" data-action="next"><svg width="20" height="20"><path d="M4,4 L14,10 L4,16"/></svg></div>
  <div style="cursor:default;width:40px;height:30px">2</div>
  <div style="cursor:pointer;width:40px;height:30px">3</div>
</div>
<div style="cursor:pointer;width:200px;height:30px"><span>카드 안 글자</span></div>
<button style="cursor:pointer"><span>버튼 안</span></button>
<label for="agree" style="cursor:pointer">약관 동의</label><input id="agree" type="checkbox">
<div style="cursor:pointer;width:200px;height:30px"><a href="#x">감싼 링크</a></div>
</body>"""


class PointerTargetCollectTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.playwright = await async_playwright().start()
        self.addAsyncCleanup(self.playwright.stop)
        self.browser = await self.playwright.chromium.launch()
        self.addAsyncCleanup(self.browser.close)
        self.page = await self.browser.new_page(viewport={"width": 800, "height": 600})
        await self.page.set_content(PAGE)
        self.items = await observe(self.page)
        self.texts = [i["name"] or i["label_text"] for i in self.items]

    async def test_pointer_div_without_role_is_collected_with_its_own_text(self):
        day = next(i for i in self.items if i["label_text"] == "3")
        self.assertEqual((day["tag"], day["role"], day["name"]), ("div", None, ""))

    async def test_disabled_cell_without_pointer_is_not_collected(self):
        self.assertNotIn("2", self.texts)

    async def test_icon_only_arrow_is_collected_once(self):
        arrows = [i for i in self.items if i["tag"] == "div" and i["bbox"]["width"] == 32]
        self.assertEqual(len(arrows), 1)

    async def test_only_outermost_pointer_element(self):
        # 안쪽 span은 커서를 물려받을 뿐이라 따로 잡지 않는다
        self.assertEqual(self.texts.count("카드 안 글자"), 1)
        self.assertNotIn("span", [i["tag"] for i in self.items])

    async def test_controls_labels_and_wrappers_keep_existing_rules(self):
        self.assertIn("버튼 안", self.texts)  # 버튼은 지금처럼 한 번
        self.assertEqual([i["tag"] for i in self.items if i["name"] == "버튼 안"], ["button"])
        self.assertNotIn("label", [i["tag"] for i in self.items])
        self.assertEqual([i["tag"] for i in self.items if "감싼 링크" in (i["name"] or i["label_text"] or "")], ["a"])


if __name__ == "__main__":
    unittest.main()
