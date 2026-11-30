"""개발 앱 베이스라인: axe 단독과 LLM 스크린샷 (개발계획서 8.3, ADR 0011 2번, 담당: LLM·프롬프트).

baseline_axe.py, baseline_llm.py는 W2 연습용 가입 페이지(conversion) 전용이다. 이 파일은 같은 두 방법을
개발 앱 4개 32케이스(tasks.json)에 맞춰, 에이전트 채점(score_development.py)과 같은 단위와 같은 일치 기준으로 잰다.

    python -m benchmark.baseline_dev capture          # 빌드(benchmark/builds) 필요. axe 예측·채점까지 끝낸다
    python -m benchmark.baseline_dev ask              # capture 결과로 LLM에 묻고 채점한다. .env의 API 키 사용
    python -m benchmark.baseline_dev ask --model claude-haiku-5-5 --repeat 1

정한 것
- 과업 경로: 케이스마다 사람이 과업을 하듯 고정된 순서로 누르고 입력한다(아래 PATHS). 앱별 verify 스크립트와 같은
  선택자를 쓴다. 누를 수 없는 요소(가려짐 등)는 2초 뒤 포기하고 다음 행동으로 간다. 화면마다 axe를 돌리고
  번호표 스크린샷을 찍는다.
- 단위: (케이스, 규칙, 일치 키). 찾은 요소가 정답 선택자의 요소와 같거나 그 안에 있고 규칙이 같으면 일치 키는
  정답 선택자다(score_development.py와 같은 기준). 아니면 "주소 경로|요소 이름"이다(NAME_JS). 케이스 키는 "앱/케이스"다.
- axe: target-size → R01, color-contrast → R02, 이름 규칙 → R10 (baseline_axe.AXE_TO_RULE). axe는 과업 경로를
  모르므로 화면 안의 모든 위반을 예측에 넣는다. R03·R04·R06은 axe로 찾을 수 없다.
- LLM: 한 케이스의 스크린샷을 한 번에 보내고 baseline_v2 프롬프트로 묻는다. 번호표가 붙은 요소(상호작용 요소)만
  답할 수 있다(W2 대상에 label을 더함). 케이스마다 --repeat번 묻고, 절반 넘게 나온 (규칙, 요소)만 남긴 다수결과
  한 번이라도 나온 합집합을 둘 다 채점한다. StepMeter는 시도 3번의 이슈를 합쳐 채점한다.
- 경로가 과업을 끝냈는지(tasks.json의 check)를 capture.json에 남긴다. 정상판은 모두 끝나야 경로가 맞다.
- 정답은 일치 확인에만 쓰고 LLM에는 보내지 않는다.
- 산출물은 benchmark/evidence/baseline-dev/ (git 제외).
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit

from benchmark.baseline_axe import AXE_TO_RULE, normalize_target
from benchmark.baseline_llm import MARK_JS as W2_MARK_JS
from benchmark.baseline_llm import (MAX_TOKENS, PROMPT_VERSION, RULES, UNMARK_JS, load_env_file, majority,
                                    parse_answer, read_array)
from benchmark.eval import score
from benchmark.run_development import build_root, load_cases

# 번호표 대상: W2와 같은 상호작용 요소에 label을 더한다. 대비 결함이 입력칸 이름표(label) 글자에 있는 케이스
# (material-kit-react/contrast)를 LLM이 번호로 짚을 수 있게 하려는 것이다.
MARK_JS = W2_MARK_JS.replace("'a[href],button,", "'a[href],button,label,")
assert MARK_JS != W2_MARK_JS

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / 'benchmark'
OUTPUT = BENCH / 'evidence/baseline-dev'
AXE = ROOT / 'node_modules/axe-core/axe.min.js'
AXE_OPTIONS = {'rules': {'target-size': {'enabled': True}}}
WAIT = 2000  # 누르기·입력을 포기하기까지 (ms)

# 요소 하나가 어떤 정답 요소와 같거나 그 안에 있는지 (score_development.score_case와 같은 기준)
MATCH_JS = """([sel, labels]) => {
  let el = null;
  try { el = document.querySelector(sel); } catch (e) { return null; }
  if (!el) return null;
  return labels.filter(l => [...document.querySelectorAll(l.target)].some(n => n === el || n.contains(el)));
}"""

# 정답 밖 요소의 이름. axe·번호표 선택자는 Radix가 렌더마다 새로 붙이는 id(#radix-_r_1b_)를 쓸 수 있어,
# 같은 요소가 화면마다 다른 이름이 되지 않게 자동 id를 빼고 태그·순서로 길을 만든다. 표의 줄 안이면 줄 글자를 붙인다.
NAME_JS = r"""sel => {
  let el = null;
  try { el = document.querySelector(sel); } catch (e) { return sel; }
  if (!el) return sel;
  const auto = id => !id || /[:_]r_|radix|^mui-|^:/.test(id);
  const row = el.closest('tr');
  const stop = row || document.body;
  const parts = [];
  for (let n = el; n && n !== stop && n.nodeType === 1; n = n.parentElement) {
    if (!auto(n.id)) { parts.unshift('#' + CSS.escape(n.id)); break; }
    const same = n.parentElement ? [...n.parentElement.children].filter(c => c.tagName === n.tagName) : [n];
    parts.unshift(n.tagName.toLowerCase() + (same.length > 1 ? `:nth-of-type(${same.indexOf(n) + 1})` : ''));
  }
  const text = row ? (row.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 40) : '';
  return (row ? `tr "${text}" > ` : '') + parts.join(' > ');
}"""

# verify 스크립트와 같은 선택자
SB_REGISTER = 'form.user a.btn-primary'
MK_TOGGLE = '.MuiInputBase-root:has(input[name="password"]) button:first-of-type'
SH_INVITE_USER = 'main button:has(svg.lucide-mail-plus)'
SH_INVITE_SUBMIT = 'button[form="user-invite-form"]'
SH_STATUS = 'button[data-slot="popover-trigger"]:first-of-type'
RSC_ADD = '.product-action button:first-of-type'


async def attempt(action) -> None:
    """사람처럼 한 번 해 보고, 안 되면(가려짐·없음) 넘어간다."""
    try:
        await action
    except Exception:
        pass


async def sb_register(page, shot):
    await shot('회원가입 화면을 처음 연 모습 (스크롤 전)')
    for selector, value in (('#exampleFirstName', 'Minsu'), ('#exampleLastName', 'Kim'),
                            ('#exampleInputEmail', 'study@example.com'), ('#exampleInputPassword', 'Study1234'),
                            ('#exampleRepeatPassword', 'Study1234')):
        await attempt(page.locator(selector).fill(value, timeout=WAIT))
    await shot('이름·이메일·비밀번호와 확인 칸을 입력한 뒤')
    await attempt(page.locator(SB_REGISTER).click(timeout=WAIT))
    await page.wait_for_timeout(1500)
    await shot("'Register Account'를 누른 뒤")


async def sb_login(page, shot):
    await shot('로그인 화면을 처음 연 모습 (스크롤 전)')
    await attempt(page.locator('#exampleInputEmail').fill('study@example.com', timeout=WAIT))
    await attempt(page.locator('#exampleInputPassword').fill('Study1234', timeout=WAIT))
    await attempt(page.get_by_text('Remember Me', exact=True).click(timeout=WAIT))
    if not await page.locator('#customCheck').is_checked():  # 글자가 안 눌리면 체크박스를 직접 누른다
        await attempt(page.locator('#customCheck').check(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot("이메일·비밀번호를 입력하고 'Remember Me'를 누른 뒤")


async def mk_sign_in(page, shot):
    await shot('로그인 화면을 처음 연 모습 (스크롤 전)')
    await attempt(page.locator('input[name=email]').fill('study@example.com', timeout=WAIT))
    await attempt(page.locator('input[name=password]').fill('Study1234', timeout=WAIT))
    await shot('이메일과 비밀번호를 바꿔 입력한 뒤')
    await attempt(page.locator(MK_TOGGLE).click(timeout=WAIT))
    await page.wait_for_timeout(1000)
    await shot('비밀번호 칸의 보기 버튼을 누른 뒤')


async def mk_products(page, shot):
    await shot('상품 목록 화면을 처음 연 모습 (스크롤 전)')
    await attempt(page.get_by_role('button', name='Sort By:').click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot("'Sort By'를 눌러 정렬 메뉴를 연 뒤")
    await attempt(page.get_by_role('menuitem', name='Price: Low-High').click(timeout=WAIT))
    await attempt(page.get_by_role('button', name='Filters', exact=True).click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot("'Price: Low-High'를 고르고 'Filters'를 연 뒤")
    await attempt(page.get_by_role('radio', name='Apparel').check(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot("Category에서 'Apparel'을 고른 뒤")


async def sh_tasks(page, shot):
    await shot('작업 목록 화면을 처음 연 모습 (스크롤 전)')
    await attempt(page.locator(SH_STATUS).click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot("'Status' 필터를 누른 뒤")
    await attempt(page.get_by_role('option', name='Todo').click(timeout=WAIT))
    await attempt(page.keyboard.press('Escape'))
    await page.wait_for_timeout(500)
    await shot("'Todo'를 고르고 필터를 닫은 뒤")
    row_menu = page.locator('tbody tr', has_text='TASK-8202').locator('button[data-slot="dropdown-menu-trigger"]')
    await attempt(row_menu.click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot('TASK-8202 줄의 메뉴 버튼을 누른 뒤')
    await attempt(page.get_by_role('menuitem', name='Edit').click(timeout=WAIT))
    await page.wait_for_timeout(1000)
    await shot("메뉴에서 'Edit'을 누른 뒤")


async def sh_users(page, shot):
    await shot('사용자 목록 화면을 처음 연 모습 (스크롤 전)')
    await attempt(page.locator(SH_INVITE_USER).click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot("'Invite User'를 누른 뒤")
    await attempt(page.get_by_label('Email').fill('study@example.com', timeout=WAIT))
    await attempt(page.get_by_role('combobox').click(timeout=WAIT))
    await attempt(page.get_by_role('option', name='Admin', exact=True).click(timeout=WAIT))  # Superadmin과 구분
    await page.wait_for_timeout(500)
    await shot("이메일을 입력하고 Role에서 'Admin'을 고른 뒤")
    await attempt(page.locator(SH_INVITE_SUBMIT).click(timeout=WAIT))
    await page.wait_for_timeout(1500)
    await shot("'Invite'를 누른 뒤")


async def rsc_search(page):
    search = page.locator('input[type=search]')
    await attempt(search.click(timeout=WAIT))
    await attempt(search.fill('Broccoli', timeout=WAIT))
    await page.wait_for_timeout(500)


async def rsc_products(page, shot):
    await shot('상품 목록 화면을 처음 연 모습 (스크롤 전)')
    await rsc_search(page)
    await shot("검색창에 'Broccoli'를 입력한 뒤")
    for _ in range(2):
        await attempt(page.locator(RSC_ADD).first.click(timeout=WAIT))
        await page.wait_for_timeout(500)
    await shot("'ADD TO CART'를 두 번 누른 뒤")
    await attempt(page.locator('a.cart-icon').click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot('장바구니 아이콘을 눌러 장바구니를 연 뒤')


async def rsc_remove(page, shot):
    await shot('상품 목록 화면을 처음 연 모습 (스크롤 전)')
    await rsc_search(page)
    await attempt(page.locator(RSC_ADD).first.click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await attempt(page.locator('a.cart-icon').click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot("'Broccoli'를 검색해 담고 장바구니를 연 뒤")
    await attempt(page.get_by_role('button', name='Remove Broccoli - 1 Kg').click(timeout=WAIT))
    await page.wait_for_timeout(500)
    await shot('장바구니에서 Broccoli 삭제 버튼을 누른 뒤')


# (앱, tasks.json의 과업 id) → 과업 경로
PATHS = {
    ('sb-admin-2', 'register'): sb_register,
    ('sb-admin-2', 'login'): sb_login,
    ('material-kit-react', 'sign-in'): mk_sign_in,
    ('material-kit-react', 'products'): mk_products,
    ('shadcn-admin', 'tasks'): sh_tasks,
    ('shadcn-admin', 'users'): sh_users,
    ('react-shopping-cart', 'products'): rsc_products,
    ('react-shopping-cart', 'remove'): rsc_remove,
}


def load_truth() -> dict[str, list[dict]]:
    """케이스 키("앱/케이스") → 정답 목록. score_development.py와 같은 승인 조건."""
    truth, cache = {}, {}
    for case in load_cases():
        app = case['app_id']
        if app not in cache:
            labels = json.loads((BENCH / 'labels' / f'{app}.json').read_text(encoding='utf-8'))
            if labels['review_status'] != 'approved':
                raise ValueError('PM approval required')
            cache[app] = labels['cases']
        truth[f"{app}/{case['case_id']}"] = cache[app][case['label_case']]
    return truth


def unit(rule: str, labels: list[dict] | None, path: str, name: str) -> tuple[str, str]:
    """(규칙, 일치 키). 같은 규칙의 정답 요소와 같거나 그 안이면 정답 선택자, 아니면 '주소 경로|요소 이름'."""
    for label in labels or []:
        if label['rule'] == rule:
            return rule, label['target']
    return rule, f'{path}|{name}'


async def capture_case(browser, case: dict, truth: list[dict], images: Path) -> dict:
    from benchmark.serve import serve

    key = f"{case['app_id']}/{case['case_id']}"
    screens = []
    with serve(build_root(case)) as origin:
        page = await browser.new_page(viewport={'width': 1280, 'height': 800})

        async def shot(description: str) -> None:
            await page.add_script_tag(path=str(AXE))
            path = urlsplit(page.url).path
            result = await page.evaluate('async options => await axe.run(document, options)', AXE_OPTIONS)
            violations = []
            for violation in result['violations']:
                rule = AXE_TO_RULE.get(violation['id'])
                for node in violation['nodes']:
                    target = normalize_target(node['target'])
                    labels = await page.evaluate(MATCH_JS, [target, truth]) if rule else None
                    violations.append({'axe': violation['id'], 'rule': rule, 'target': target, 'labels': labels,
                                       'name': await page.evaluate(NAME_JS, target)})
            marks = await page.evaluate(MARK_JS)
            image = await page.screenshot(type='jpeg', quality=70)
            await page.evaluate(UNMARK_JS)
            for mark in marks:
                mark['labels'] = await page.evaluate(MATCH_JS, [mark['selector'], truth])
                mark['name'] = await page.evaluate(NAME_JS, mark['selector'])
            name = f"{key.replace('/', '__')}-{len(screens) + 1}.jpg"
            (images / name).write_bytes(image)
            screens.append({'description': description, 'path': path, 'image': name,
                            'axe': violations, 'marks': marks})

        await page.goto(origin + case['path'])
        await page.wait_for_load_state('networkidle')
        await page.wait_for_timeout(500)
        await PATHS[(case['app_id'], case['id'])](page, shot)
        # 경로가 과업을 실제로 끝냈는지 (tasks.json의 check). 정상판은 True여야 경로가 맞다
        completed = await page.evaluate(f"() => Boolean({case['check']})")
        await page.close()
    return {'task': case['description'], 'completed': completed, 'screens': screens}


def axe_predictions(captured: dict) -> dict:
    cases = {}
    for key, case in captured.items():
        found = set()
        for screen in case['screens']:
            for row in screen['axe']:
                if row['rule']:
                    found.add(unit(row['rule'], row['labels'], screen['path'], row['name']))
        cases[key] = [{'rule': r, 'target': t} for r, t in sorted(found)]
    return {'split': 'development', 'cases': cases}


def write(name: str, data) -> None:
    (OUTPUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def scored(truth: dict, predictions: dict) -> dict:
    return score({'split': 'development', 'review_status': 'approved', 'cases': truth}, predictions)


def report(title: str, result: dict) -> None:
    micro = result['micro']
    print(f"{title}: 정탐 {micro['tp']} / 오탐 {micro['fp']} / 미탐 {micro['fn']}  "
          f"precision {micro['precision']}  recall {micro['recall']}")
    for rule, m in result['rules'].items():
        print(f"  {rule}: tp {m['tp']} fp {m['fp']} fn {m['fn']}")


async def capture_all() -> None:
    from playwright.async_api import async_playwright

    truth = load_truth()
    images = OUTPUT / 'images'
    images.mkdir(parents=True, exist_ok=True)
    captured = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            for case in load_cases():
                key = f"{case['app_id']}/{case['case_id']}"
                captured[key] = await capture_case(browser, case, truth[key], images)
                print(key, len(captured[key]['screens']), 'screens', 'completed' if captured[key]['completed'] else 'not completed')
        finally:
            await browser.close()
    write('capture.json', captured)
    predictions = axe_predictions(captured)
    write('axe-predictions.json', predictions)
    result = scored(truth, predictions)
    write('axe-score.json', result)
    report('axe 단독', result)


def user_text(case: dict) -> str:
    lines = [f"과업: {case['task']}", '', '화면 설명:']
    lines += [f'{i}. {s["description"]}' for i, s in enumerate(case['screens'], start=1)]
    return '\n'.join(lines)


def llm_keys(items: list[dict], screens: list[dict]) -> set[tuple[str, str]]:
    """(화면, 번호, 규칙) 답을 채점 단위로 바꾼다. 없는 화면·번호는 버린다."""
    keys = set()
    for item in items:
        index = item['screen'] - 1
        if not 0 <= index < len(screens):
            continue
        mark = next((m for m in screens[index]['marks'] if m['number'] == item['number']), None)
        if mark:
            keys.add(unit(item['rule'], mark['labels'], screens[index]['path'], mark['name']))
    return keys


async def ask_all(model: str, repeat: int) -> None:
    from worker.llm import JsonlCallLog, LLMRequest, ask_and_log, make_adapter
    from worker.llm.prompts import load_prompt

    captured = json.loads((OUTPUT / 'capture.json').read_text(encoding='utf-8'))
    adapter = make_adapter(model)
    if hasattr(adapter, 'max_tokens'):
        adapter.max_tokens = MAX_TOKENS
    log = JsonlCallLog(ROOT / 'data/llm_calls.jsonl')
    system = load_prompt(PROMPT_VERSION)
    cases, union, raw, total = {}, {}, {}, 0.0
    for key, case in captured.items():
        images = [(OUTPUT / 'images' / s['image']).read_bytes() for s in case['screens']]
        request = LLMRequest(purpose='baseline', prompt_version=PROMPT_VERSION, system=system,
                             user_text=user_text(case), image_jpeg=images[0], extra_images_jpeg=tuple(images[1:]))
        runs, answers = [], []
        for _ in range(repeat):
            result = await ask_and_log(adapter, request, log)
            total += result.cost_usd or 0
            answers.append({'text': result.text, 'cost_usd': result.cost_usd,
                            'readable': read_array(result.text) is not None})
            runs.append(llm_keys([i for i in parse_answer(result.text) if i['rule'] in RULES], case['screens']))
        cases[key] = majority(runs)
        union[key] = [{'rule': r, 'target': t} for r, t in sorted(set().union(*runs))]
        raw[key] = answers
        print(key, cases[key])
    suffix = model.replace('claude-', '')
    write(f'llm-{suffix}-raw.json', raw)
    truth = load_truth()
    # 다수결(W2와 같은 방식)과 합집합(3번 중 한 번이라도). StepMeter 채점은 한 케이스의 시도 3번에서 나온
    # 이슈를 모두 합쳐 세므로, 합집합이 같은 조건의 비교다.
    for mode, rows in (('majority', cases), ('union', union)):
        predictions = {'split': 'development', 'cases': rows}
        write(f'llm-{suffix}-{mode}-predictions.json', predictions)
        result = scored(truth, predictions)
        write(f'llm-{suffix}-{mode}-score.json', result)
        report(f'LLM 스크린샷 ({model}, {repeat}회 {"다수결" if mode == "majority" else "합집합"})', result)
    unreadable = sum(not a['readable'] for answers in raw.values() for a in answers)
    print(f'답 형식 오류: {unreadable}  비용: ${total:.4f}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('step', choices=('capture', 'ask'))
    parser.add_argument('--model', default='claude-sonnet-5-5')
    parser.add_argument('--repeat', type=int, default=3)
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.step == 'capture':
        asyncio.run(capture_all())
    else:
        load_env_file(ROOT / '.env')
        asyncio.run(ask_all(args.model, args.repeat))


if __name__ == '__main__':
    main()
