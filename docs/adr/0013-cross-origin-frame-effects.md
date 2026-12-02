# 0013. 다른 출처 iframe이 있어도 행동의 반응을 판정한다

- **날짜:** 2026-12-03 (PM 결정)
- **근거 기록:** [worker/driver/effects.py](../../worker/driver/effects.py), [worker/driver/effect_observer.js](../../worker/driver/effect_observer.js), [tests/test_effect_frames.py](../../tests/test_effect_frames.py), [worker/driver/EFFECTS.md](../../worker/driver/EFFECTS.md)

## 배경

- 12/3 스테이징에서 gdgoc-ku.com 행사 페이지를 잰 실행 95·96·98·100의 시도 12번이 모두 `EffectObservationError@perform`(`Frame context or visibility incomplete without a classifiable URL change`)으로 끝났다. 앞의 두 단계(메뉴 이동)는 저장됐고, 행사 페이지에서 한 첫 행동(스크롤, 목차 누르기)에서 끝났다.
- 원인은 페이지 아래의 댓글 위젯(giscus)이다. 위젯은 다른 출처 iframe이고, 그 안의 관찰기는 `window.frameElement`가 없어 자기가 페이지 어디에 놓였는지 알 수 없다. 기존 코드는 이때 관찰 전체를 "불완전"으로 표시했다. 보이는 요소가 있는 다른 출처 iframe이 하나라도 있으면, 주소가 바뀌지 않는 행동은 iframe이 화면 밖에 있어도 모두 오류가 됐다.
- 로컬에서 워커와 같은 브라우저(Playwright 1.56.0)와 실제 위젯으로 같은 경로를 돌려 같은 오류 문구를 재현했다. 위젯 주소를 막으면 오류가 나지 않았다.
- 사진 크기와 공유 메모리(`--disable-dev-shm-usage`)는 원인이 아니었다. 옵션을 넣고 잰 실행 98도 실패했고, 사진이 열리지 않는 10월 페이지(실행 100)도 같은 오류였다.

## 결정

- 다른 출처 iframe 안의 관찰기는 iframe 자기 화면을 기준으로 보이는 변화를 판정하고, 결과에 `frameLocal`을 표시한다.
- 밖(Python)에서 그 iframe 요소가 화면 안에 보이는지 확인한다. 새 문서로 이동한 하위 iframe에 쓰던 확인(`_frame_shown`)과 같다.
  - 보이면 그 iframe의 변화를 같은 출처 iframe처럼 센다.
  - 숨겨졌거나 화면 밖이면 세지 않는다.
  - iframe 요소를 찾을 수 없으면 그대로 오류다.
- 회전·기울임 변형이 걸린 iframe은 그대로 "불완전"(오류)이다.

## 이유와 영향

- 댓글 위젯, 영상, 지도처럼 다른 출처 iframe은 실제 사이트에 흔하다. 그것 하나 때문에 시도 전체가 오류로 끝나는 것보다, 사용자가 볼 수 있는 범위에서 판정하는 쪽이 측정 목적에 맞다.
- 이미 끝까지 간 측정의 판정은 바뀌지 않는다. 기존 코드에서 이 경우는 주소 변경이거나 오류였다. 주소 변경은 지금도 가장 먼저 판정하고, 달라지는 것은 오류로 끝나던 경우뿐이다.
- `tests/test_effect_frames.py`의 "화면에 보이는 다른 출처 iframe 안의 글자가 바뀜" 기대값을 오류에서 화면 변화(dom_mutation)로 바꾼다. 화면 밖, 숨김, 변화 없음 경우의 테스트를 더한다.
- `worker/schemas.py`, `apps/api/openapi.yaml`, 수집기는 바꾸지 않는다. 다른 출처 iframe 안의 요소를 에이전트가 고르는 것은 여전히 범위 밖이다([ADR 0011](0011-w3-plan-gaps.md)).

## 한계

- iframe이 화면에 일부만 걸쳐 있으면 잘려서 안 보이는 부분의 변화도 셀 수 있다.
- iframe 안에서 저절로 바뀌는 내용(광고, 재생 중인 영상)이 관찰 3초와 겹치면 "반응 있음"으로 기록될 수 있다. 같은 출처 iframe과 같은 성질이다.
- 평가 기준 커밋(`a4fedb5`)의 발표 수치는 다시 재지 않는다.
