# worker/collect/

- **담당 역할:** 수집·매칭
- **하는 일:** 페이지 주입 JS. 요소 목록 수집(역할·접근 가능한 이름은 esbuild로 번들한 dom-accessibility-api로 계산), 측정 훅 스냅샷, Shadow DOM·iframe·가림 처리.
- **참고:** 개발계획서 3.1, 4.2, 5.1

## 사용법

```bash
npm ci && npm run build:collect   # src/collect.js + dom-accessibility-api → dist/collect.js (git 제외)
pip install -r requirements-dev.txt && python -m playwright install chromium
python -m unittest tests.test_collect
```

```python
from worker.collect.collector import record_first_view, observe, snapshot

await record_first_view(page)       # 페이지 로드 직후 1회 (이동할 때마다 다시)
items = await observe(page)         # [{el_id, tag, role, name, landmark, label_text, bbox, occluded, sort}]
snap = await snapshot(page, el_id)  # ElementSnapshot (click·type 직전)
```

- `observe()`는 뷰포트 안의 보이는 요소를 **가려진 요소까지** 돌려준다. LLM에 보낼 목록(가려진 요소 포함·`"(가려짐)"` 표시, 최대 30개, [ADR 0010](../../docs/adr/0010-w3-integration-decisions.md))은 에이전트 코어가 이 결과를 잘라 만들고, 반환 형식은 에이전트 코어와 정한다.
- 아직 안 하는 것: 다른 출처 iframe, 닫힌 shadow root (W2 SPA 스트레스 테스트 뒤 보완).
- 수집 대상(`INTERACTIVE`): `a`, `button`, `input`, `select`, `textarea`, `[onclick]`, `tabindex`가 0 이상인 요소, 역할 속성
  `button`·`link`·`tab`·`checkbox`·`menuitem`, 그리고 #75에서 더한 `option`·`menuitemcheckbox`·`menuitemradio`·`radio`·
  `switch`·`combobox`·`treeitem`·`slider`·`spinbutton`·`searchbox`·`textbox`. 역할은 `role` 속성으로만 고른다(native
  `<option>`은 `<select>`로 다룬다). cmdk CommandItem(tabindex 없음)·Radix SelectItem(tabindex=-1)처럼 키보드 포커스를
  목록이 관리하는 옵션도 보이면 수집한다. `benchmark/baseline_llm.py`와 `human-study/collect.js`의 목록은 각자 고정이라 바꾸지 않았다.
- 손 모양 커서 요소(11/29): 위 목록에 없어도 계산된 `cursor`가 `pointer`로 시작되는 가장 바깥 요소(부모는 pointer가 아님)를
  수집한다. 역할·onclick 없이 JS로 클릭을 붙인 달력 날짜 칸·화살표(play33 Air Datepicker)가 대상이다. 조작 요소 안에 있거나
  조작 요소를 품은 것, `label`은 제외한다. 이름이 없으면 `label_text`는 자기 글자부터 본다(날짜 칸 "3").
  개발 앱 4개 기준판 8과업의 시작 화면(스크롤 전체) 목록은 이 변경 전후가 같았다.
- `wait_for_first_elements`: 첫 화면 요소가 0개면 최대 3초 기다리고, 문서가 아직 로딩 중(`readyState`가 `complete` 전)이면
  최대 30초까지 기다린다. 오아시스는 load(약 10초) 뒤에야 화면을 보여 줘서, 3초 뒤 로딩 원만 보고 반복·오류로 끝났다.
- `sort`: 에이전트가 30개를 고를 때만 쓰는 정렬 전용 필드(#75). `overlay`는 가장 가까운 조상에 열린 겹침 층
  (`dialog[open]`, `[role=dialog]`, `[role=alertdialog]`, `[aria-modal="true"]`, `[role=listbox]`, `[role=menu]`)이 있는지,
  `text_input`은 텍스트 입력칸(input text·email·search·password·tel·url·number, textarea, 역할 textbox·searchbox·combobox)인지다.
  ElementSnapshot·매칭 지문에는 들어가지 않고 LLM 항목에서도 뺀다(`worker/agent/observation.py`).
- `state`(ADR 0011 11번): 표시용 상태. 해당하는 것만 true/false로 넣는다. `filled`(텍스트 입력칸·textarea·contenteditable에 값이 있는지),
  `checked`(checkbox·radio, 역할 checkbox·radio·switch·menuitemcheckbox·menuitemradio의 `aria-checked`), `selected`(`aria-selected`. cmdk는 `aria-selected`를 커서가 놓인 항목에 붙이므로 `[cmdk-item]`에서는 넣지 않는다),
  `expanded`(`aria-expanded`), `disabled`(`disabled`, `aria-disabled`). 값(value 문자열)은 넣지 않는다. 요소 동일성(`identityOf`)·
  `state_hash`·매칭 지문·ElementSnapshot에는 들어가지 않는다. 에이전트는 이 값으로 줄 끝 표시를 만든다(`worker/agent/observation.py`).
- `wait_for_dom_quiet(page, quiet_ms=200, min_ms=400, max_ms=1500)`(ADR 0011 11번): 첫 화면 안정화 대기. 에이전트(`worker/agent/loop.py`)와
  재생(`worker/replay/runner.py`)이 `goto` 직후 `record_first_view` 앞에서 같은 인자로 부른다. 시작 후 400ms가 지났고, 마지막 DOM 변화(추가·삭제·
  속성 변경) 뒤 200ms 동안 조용하고, `document.readyState`가 complete면 끝난다. 1500ms가 되면 조건과 상관없이 끝난다.
  한계: 400ms 넘게 아무 변화가 없다가 그 뒤에 그려지는 내용은 첫 관찰에 안 잡힐 수 있다.
- 숨긴 native select 제외(ADR 0011 11번): 요소 자신이 `aria-hidden="true"`이고 1px 이하로 잘린 경우(`overflow:hidden`,
  `clip: rect(0 0 0 0)`, `clip-path: inset(50%)`)만 수집하지 않는다. Radix Select가 폼 안에 숨겨 둔 `<select>`가 1×1 요소로 수집돼
  R04 오탐이 나던 문제다. 조상의 `aria-hidden`(모달이 열렸을 때의 배경)과 aria-hidden이 없는 sr-only 입력칸은 그대로 수집한다.
- `__stepmeter.describe(el)`: 임의 요소의 지문 필드(`tag`·`role`·`name`·`label_text`·`landmark`)를 `observe()`와 같은 계산으로 돌려준다. 사람 데이터 수집(`human-study/collect.js`)이 참가자가 누른 좌표의 실제 요소에 쓴다. `observe()` 결과와 에이전트 쪽 동작은 바꾸지 않는다 (#43).

## 번호 대상 해석

`resolve_element(page, el_id)`는 마지막 `observe()`의 **원래 요소**를 Playwright ElementHandle로 반환한다. 호출자가 `dispose()`해야 한다. 프레임 내부 요소는 실제 owner frame으로 handle을 옮겨 클릭 좌표를 맞춘다. DOM 연결이 끊기거나 이름·역할·주요 식별 속성·select 옵션 순서가 바뀌면 stale 오류를 내며 다른 번호로 조용히 대체하지 않는다. 스크롤·가상 목록 재활용·라우트 변경 후에는 새 `observe()`를 사용한다. 동일한 속성을 가진 레코드 교체까지 완전히 검출하는 것은 아니다.

SPA 정량 검증과 합성 회귀: [benchmark/spa/README.md](../../benchmark/spa/README.md). 실제 3개 SPA 합격과 합성 테스트 통과는 구분한다.

### Styled native controls

A transparent native checkbox/radio may still be the actual visible widget's hit
target. The collector includes it only when it has a visible associated label,
visible ancestors, pointer events, and a visible sibling SVG/image/canvas indicator
fully inside its input rectangle. It preserves the native input's role, name,
geometry and opacity. A Material Kit drawer regression and numbered Driver
integration tests cover this pattern.

W3: 보이는 연결 label로 조작하는 체크박스·라디오도 지원한다
([ADR 0010](../../docs/adr/0010-w3-integration-decisions.md) 9번).
`observe()`·`resolve_element()`의 의미 대상은 원래 input이다. 가림은 실제 label
표면에서 검사하고, 드라이버는 `click_point()`가 검증한 최상위 좌표로 실제 마우스를
누른다(force 클릭/JS checked 변경 없음). 비활성 컨트롤은 조작하지 않는다.
label 연결·정체성이 바뀌면 기존 번호는 stale이다. label 안의 독립 링크/버튼은
체크박스 조작으로 대신 누르지 않는다. 투명 막도 pointer-events가 있으면 가림이다.

input 사각형 중심이 label 또는 절대 배치된 `::before` 안이면 native bbox를
유지한다(Bootstrap의 16×20px input 포함). input이 display:none/화면 밖 등으로
표면을 나타내지 못하면 보이는 label의 bbox를 쓴다. 빈 label은 절대 배치된
`::before` 사각형을 사용한다. 역할·이름·style·bg_chain은 input 기준이다.
복잡한 transform을 건 pseudo-element의 정밀 기하는 지원하지 않는다.
체크 상태 효과는 보이는 native/MUI/label pseudo indicator가 있을 때 관찰한다.
표시가 전혀 없는 투명 input의 checked 속성만 바뀐 경우는 시각 반응으로 세지 않는다.

검증: `tests.test_collect_labels`, `tests.test_collect_styled_controls`,
`tests.test_effect_native_controls`, `tests.test_agent_core`.
실제 SB Admin 기준선·small 변이 재현:
`python -m benchmark.verify_collect_labels` (빌드는 `benchmark.build_variant`로 준비).
가림 보강·특징 추출·검증과 협업 전달 사항은
[W3 기록](../../docs/w3-collection-features.md)을 참고한다.

### W4 SVG 조작 지점 예외 (기본 활성)

미치 도쿄처럼 떨어진 섬을 포함한 SVG는 bbox 중심이 바다여서 가림으로 잡힌다.
PM 확인에 따라 SVG 조작 지점 예외를 기본으로 켠다(`docs/element_snapshot_spec.md`).
`globalThis.__stepmeterSvgGeometry=false`면 순수 중심점 판정으로 되돌린다.
SVG 도형 또는 상호작용 g의 자식 도형에서 중심에 가까운 실제 조작 지점을 고른다.
31×31 고정 격자를 쓰므로 매우 가늘거나 작은 도형은 놓칠 수 있고 중심으로 되돌아간다.
독립적인 자식 컨트롤은 부모 g의 조작 표면에 포함하지 않는다.

기하 선택에는 전체 `elementsFromPoint` 목록을 써서 덮개 아래 도형도 찾고,
선택 후 기존 최상단 hit-test로 실제 가림을 판정한다. 덮개를 피하는 지점을 찾아
누르지 않는다. 선택한 지점은 observe·snapshot·Driver 번호 클릭이 같이 쓴다.
label·일반 HTML은 기존 중심점 정책을 유지한다. 다른 출처 iframe·닫힌 shadow root와
복잡하게 변환된 iframe 좌표 지원은 늘리지 않는다.

검증: `python -m unittest tests.test_collect_svg -v`.
공개 미치의 도쿄 진입만 재현: `python -m benchmark.verify_collect_svg --output data/michi-new`.
모델·Enter·drag는 사용하지 않으며 전체 과업 성공 검증이 아니다.
[W4 기록·스크린샷](../../docs/w4-issue-scoring.md)에 실측과 승인 대기 사항을 적었다.

## ADR 0010에 따른 할 일

- LLM에 보내는 요소 목록에 가려진 요소(`occluded=True`)도 빼지 않고 넣으며 `"(가려짐)"`으로 표시한다 (ADR 0010)
- 가려진 요소도 최대 30개 제한 안에 포함한다 (ADR 0010)

## ADR 0011에 따른 할 일

결정 내용은 [ADR 0011](../../docs/adr/0011-w3-plan-gaps.md)에 있다.

- 다른 출처 iframe과 닫힌 shadow root 보완은 이번 일정에서 하지 않고 한계로 둔다. 개발 앱 0차 실행에서 수집 누락 때문에 실패한 케이스가 나오면 그때 다룬다 (ADR 0011 4번)
