# docs/adr/

구조를 바꾸는 결정을 배경, 결정, 대안으로 짧게 기록한다.

- **참고:** 개발계획서 15.1
- 기획서(docs/*.docx)와 다르면 ADR을 따른다.

| 번호 | 결정 |
|---|---|
| [0001](0001-no-irb.md) | 사람 실험은 IRB 심의를 받지 않는다 |
| [0002](0002-llm-models.md) | LLM은 Claude Haiku 5.5와 Sonnet 5.5만 쓴다 |
| [0003](0003-holdout-private.md) | 홀드아웃 앱은 public 저장소에 적지 않는다 |
| [0004](0004-test-account-after-m3.md) | 테스트 계정은 이번 일정(12/4까지)에서는 구현하지 않는다 |
| [0005](0005-access-code-projects.md) | 초대 코드별로 프로젝트를 분리한다 |
| [0006](0006-github-issues.md) | 팀원 간 질문·전달은 GitHub 이슈로 한다 |
| [0007](0007-w2-start-decisions.md) | W2 시작 전 정리한 결정 (요소 30개, 모델 2개, 홀드아웃 담당, 동결 날짜 등) |
| [0008](0008-schedule-to-1204.md) | 최종 발표를 12/4로 당기고 일정과 범위를 줄인다 |
| [0009](0009-r06-first-target.md) | R06은 화면마다 첫 행동 대상(click·type·select)만 본다 |
| [0010](0010-w3-integration-decisions.md) | W3 모듈 통합 전 계약 정리 (R04·R02·참고 이슈·지표 집계·스크린샷·axe·벤치마크) |
| [0011](0011-w3-plan-gaps.md) | W3 계획 보완 (비밀번호 칸 입력 조건, 검출로 세는 기준, 문헌값 KLM, 줄이는 범위, 계획에 더하는 일, 과업 조회, 재생이 끊긴 뒤 처리, Sonnet 평가 비용) |
| [0012](0012-r07-24px.md) | R07의 작은 타겟 기준을 32px에서 24px(WCAG 2.5.8)로 바꾼다. 눈에 띄는 정도는 발표 뒤 별도 신호로 다룬다 |
| [0013](0013-cross-origin-frame-effects.md) | 다른 출처 iframe(댓글 위젯 등)이 있어도 행동의 반응을 판정한다. iframe 요소가 화면에 보일 때만 그 안의 변화를 센다 |
