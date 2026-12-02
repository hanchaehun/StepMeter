import unittest
from playwright.async_api import async_playwright
from worker.driver.effects import EffectObserver, EffectObservationError


class FrameEffectTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pw = await async_playwright().start()
        self.addAsyncCleanup(self.pw.stop)
        self.browser = await self.pw.chromium.launch()
        self.addAsyncCleanup(self.browser.close)
        self.page = await self.browser.new_page(viewport={'width': 800, 'height': 600})
        self.observer = EffectObserver(self.page, window_ms=160)
        self.addAsyncCleanup(self.observer.aclose)

    async def prepare(self, style='top:550px'):
        await self.page.set_content('<iframe style="position:fixed;left:0;width:300px;height:300px;border:0;'+style+'" srcdoc="<p style=\'margin:0\' id=\'visible\'>old</p><p style=\'position:absolute;top:150px\' id=\'clipped\'>old</p>"></iframe>')
        self.frame = self.page.frames[1]
        await self.frame.locator('#clipped').wait_for(state='attached')

    async def test_partially_visible_frame_clips_child(self):
        await self.prepare()
        result = await self.observer.observe(lambda: self.frame.evaluate('clipped.textContent="new"'))
        self.assertEqual(result.effect_type, 'no_change')
        result = await self.observer.observe(lambda: self.frame.evaluate('visible.textContent="new"'))
        self.assertEqual(result.effect_type, 'dom_mutation')

    async def test_current_frame_geometry_not_initial_geometry(self):
        await self.prepare('top:0px')
        async def move_then_change():
            await self.page.locator('iframe').evaluate('(e)=>e.style.top="900px"')
            await self.frame.evaluate('visible.textContent="hidden now"')
        self.assertEqual((await self.observer.observe(move_then_change)).effect_type, 'no_change')
        async def show_then_change():
            await self.page.locator('iframe').evaluate('(e)=>e.style.top="0px"')
            await self.frame.evaluate('visible.textContent="visible now"')
        self.assertEqual((await self.observer.observe(show_then_change)).effect_type, 'dom_mutation')

    async def test_hidden_frame_becomes_visible_then_changes(self):
        await self.prepare('top:0px;display:none')
        async def action():
            await self.page.locator('iframe').evaluate('(e)=>e.style.display="block"')
            await self.frame.evaluate('visible.textContent="shown"')
        self.assertEqual((await self.observer.observe(action)).effect_type, 'dom_mutation')

    async def test_new_frame_with_modal_is_explicitly_incomplete(self):
        # 보이는 iframe이 새로 붙으면 화면 변화다. 새 iframe에는 관찰기가 없어 그 안의 모달은 modal_change가 아니다 (EFFECTS.md)
        await self.page.set_content('<main>stable</main>')
        async def action():
            await self.page.evaluate('const f=document.createElement("iframe"); f.srcdoc="<dialog open>new modal</dialog>"; document.body.append(f)')
        self.assertEqual((await self.observer.observe(action)).effect_type, 'dom_mutation')

    async def test_moving_frame_offscreen_then_removing_child_is_noise(self):
        await self.prepare('top:0px')
        async def action():
            await self.page.evaluate('document.querySelector("iframe").style.top="900px";document.querySelector("iframe").contentDocument.getElementById("visible").remove()')
        self.assertEqual((await self.observer.observe(action)).effect_type, 'no_change')

    async def cross_origin_frame(self, style):
        await self.page.route('https://frame.test/**', lambda route: route.fulfill(status=200, content_type='text/html', body='<p id="value">old</p>'))
        await self.page.set_content(f'<p id="main">stable</p><iframe src="https://frame.test/" style="position:absolute;left:0;width:300px;height:300px;border:0;{style}"></iframe>')
        frame = self.page.frames[1]
        await frame.locator('#value').wait_for(state='attached')
        return frame

    # 다른 출처 iframe(댓글 위젯, 영상, 지도 등)은 자기가 페이지 어디에 있는지 안에서 알 수 없다.
    # 그래서 iframe 요소가 화면(800x600)에 보이는지를 밖에서 확인해 판정한다 (EFFECTS.md)
    async def test_visible_cross_origin_frame_change_is_dom_mutation(self):
        frame = await self.cross_origin_frame('top:100px')
        result = await self.observer.observe(lambda: frame.evaluate('document.getElementById("value").textContent="changed"'))
        self.assertEqual(result.effect_type, 'dom_mutation')

    async def test_visible_cross_origin_frame_without_change_is_no_change(self):
        await self.cross_origin_frame('top:100px')
        result = await self.observer.observe(lambda: self.page.evaluate('1'))
        self.assertEqual(result.effect_type, 'no_change')

    async def test_offscreen_cross_origin_frame_is_noise(self):
        # 페이지 맨 아래 댓글 위젯처럼 화면 밖에 있으면 그 안의 변화는 사용자가 볼 수 없다
        frame = await self.cross_origin_frame('top:2000px')
        result = await self.observer.observe(lambda: frame.evaluate('document.getElementById("value").textContent="changed"'))
        self.assertEqual(result.effect_type, 'no_change')
        result = await self.observer.observe(lambda: self.page.evaluate('document.getElementById("main").textContent="changed"'))
        self.assertEqual(result.effect_type, 'dom_mutation')

    async def test_hidden_cross_origin_frame_is_noise(self):
        frame = await self.cross_origin_frame('top:100px;visibility:hidden')
        result = await self.observer.observe(lambda: frame.evaluate('document.getElementById("value").textContent="changed"'))
        self.assertEqual(result.effect_type, 'no_change')
