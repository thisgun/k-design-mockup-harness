# 한국형 웹사이트 HTML 시안 하네스

## 하네스: 한국형(K-design) 웹사이트 HTML 디자인 시안

**목표:** 한국 웹사이트의 디자인 관행(상단 안내 띠, 투명→불투명 전환 헤더, 풀폭 히어로, 상품·기획전 그리드, 모바일 우선)을 목적에 맞게 적용한 HTML 시안을 만든다. 레퍼런스는 사용자가 작업마다 직접 지정하며, 구조·비율·간격·동작만 참고한다. 디자인만 다루고 백엔드는 다루지 않는다.

**호출 조건:**
- 프롬프트로 시안을 요청하면("OO 쇼핑몰 메인 만들어줘", "한국형 랜딩 시안 뽑아줘") `html-from-prompt` 스킬을 사용한다. `references/patterns/`의 패턴 카드에서 구조를 골라 단일 `index.html`을 출력한다.
- 특정 URL을 정밀 분석해 닮게 만들거나 검수 루프, 시안 수정·보완, 레퍼런스 분석, QA 재검수를 요청하면 `mockup-orchestrator` 스킬을 사용한다. 분석 결과는 정체를 지운 패턴 카드로 정제해 `references/patterns/`에 쌓을 수 있다.
- 단순 질문에는 직접 답해도 된다.

**레퍼런스 흔적 금지 (법적·라이선스 안전 규칙):** 레퍼런스의 도메인·URL, 서비스·호스팅 플랫폼 이름, 상표, 로고, 실제 문구, 사진을 하네스 파일(`.claude/`, `CLAUDE.md`, `README.md`), 시안 코드(HTML/CSS/JS, 주석, 메타 태그), 커밋 메시지에 쓰지 않는다. 레퍼런스 정보는 `_workspace/`에만 두고, `_workspace/`는 저장소에 올리지 않는다(`.gitignore`).

**변경 이력:**
| 날짜 | 변경 내용 | 대상 | 사유 |
| --- | --- | --- | --- |
| 2026-12-09 | Harness v2로 처음 구성 | 전체 | - |
| 2026-12-09 | 레퍼런스를 하네스에서 분리(작업마다 입력), 흔적 금지 규칙 추가, 공개용 정리 | CLAUDE.md, 오케스트레이터, design-recon, html-builder, design-qa | 공개 저장소에 올리기 전 법적·라이선스 위험 제거 |
| 2026-12-09 | 슬라이더는 Swiper로 구현(터치·마우스 드래그), 검수 항목 H 추가 | html-mockup-build, html-builder, design-qa, README | 슬라이더가 터치와 마우스 드래그를 모두 지원해야 한다는 요구 |
| 2026-12-09 | 메인메뉴 hover 시 2차 메뉴를 메가메뉴로 여는 규칙, 측정·검수 항목 I 추가 | html-mockup-build, design-recon, design-qa, html-builder, design-analyst, 오케스트레이터, README | 데스크톱 메인메뉴를 메가메뉴로 만들어야 한다는 요구 |
| 2026-12-09 | Swiper 키보드는 포커스된 슬라이더만 넘기도록 직접 처리, 히어로 드래그 민감도 규칙 | html-mockup-build | 시안 구현·검수에서 기본 키보드 기능이 보이는 슬라이더를 모두 넘기는 문제 발견 |
| 2026-12-09 | 검수 도구 제약 시 대체 방법, 명세서에 컴포넌트 상태·디자인 원칙 절, 제작 전 명세 확인 단계, 입력 확대(스크린샷·업종·목적), 보고서에 의도적 차이 절 | design-qa, design-recon, 오케스트레이터 | 공개 저장소의 유사 스킬 검토와 QA 실행 중 도구 제약 경험 반영 |
| 2026-12-09 | 프롬프트 → HTML 진입 스킬(`html-from-prompt`), 패턴 카드 라이브러리(`references/`), 평가 프롬프트 세트(`evals/`) 추가 | html-from-prompt, references, evals, CLAUDE.md | 목적이 레퍼런스 복제가 아니라 프롬프트로 한국형 HTML 시안을 출력하는 것으로 정리됨 |
| 2026-12-09 | 모바일 햄버거는 왼쪽 사이드메뉴(`<dialog>` 드로어)로 여는 규칙, 검수 항목 J 추가 | html-mockup-build, html-builder, design-qa, html-from-prompt, 오케스트레이터, evals, README | 모바일 햄버거를 왼쪽 사이드메뉴로 표시해야 한다는 요구(사용자 기준 사례 반영) |
| 2026-12-09 | 업종별 관행 문서(`references/industries.md`), 카드 없을 때 차용 규칙, 강조(CTA) 규칙, 자동 재생 일시정지 버튼, 폼 처리, Swiper 초기화 순서·헤더 배치·테마 깜빡임 규칙 | html-from-prompt, html-mockup-build, design-qa, references, evals | P1·P3 시험 생성에서 서브에이전트가 짚은 모호한 지점 반영 |
| 2026-12-09 | 일시정지 버튼은 `stop()/start()`(소스로 확인), 메가메뉴 공유 패널 구조, 헤더 축소 시 `pointer-events` 처리, 첫 화면 정적 마크업, 임계값·센티널 기준, 드로어 맨 위 줄 업종별 대체, 자리표시 형식 통일, 피할 패턴 | html-mockup-build, html-from-prompt, industries | P1·P3 재시험(2회차)에서 새로 나온 모호한 지점 반영 |
| 2026-12-09 | 전역 `[hidden]` 규칙, 움직임 줄이기에서 일시정지 버튼 숨김, 슬라이더 공통 스와이프 감도, 사이드메뉴 화살표 구분, 다크용 theme-color, 평가 C3·C5·C12 보정, 검수 `drag` 대신 CDP 마우스 입력 | html-mockup-build, html-from-prompt, design-qa, evals | 시험 결과물 실제 브라우저 검수에서 두 결과물이 같은 결함을 낸 것을 스킬 원인으로 판단 |
| 2026-12-09 | 직접 만든 시안 폴더를 하네스로 흡수: 패턴 카드 12장(뷰티, 패션 홈과 하위 6종, 리빙, 세무, 교회, 베이커리), 사람 관점 원칙 문서, 업종 문서에 전문직·교회·베이커리·쇼핑몰 하위 페이지 추가, 카드 템플릿에 목적·인상·가져올 것 칸 추가, 평가 프롬프트 P9~P11, 검수 항목 K(5초 테스트). 외부 유래 카드 `shop-beauty-home` 삭제 | references, evals, html-from-prompt, design-qa | 법적·라이선스 위험이 있는 외부 유래 카드를 직접 만든 시안 카드로 교체하고 업종 범위를 넓힘 |
| 2026-12-09 | 단일 HTML 자동 검사 도구 `tools/check_html.py`(정적 26항목 + 브라우저 8항목, pytest 71개) 추가, 평가 절차에 연결 | tools, evals, README | 다른 LLM 결과를 사람 눈 없이 통과/실패로 비교하기 위함. 시험 결과물 2개에서 QA가 눈으로 찾은 결함과 같은 판정을 냄 |
| 2026-12-09 | 양방향 스크롤 등장 연출(재진입마다 재생, `unobserve` 금지) 규칙, 검수 항목 L, 평가 C13 | html-mockup-build, html-from-prompt, design-qa, evals | 스크롤을 내릴 때와 올릴 때 모두 자연스럽게 애니메이션되어야 한다는 요구(사용자 기준 사례 반영) |
| 2026-12-09 | 추가 시안 폴더 흡수(식물원, 컨셉 스토어, 교회 프리미엄·방향·행사): 패턴 카드 6장, 업종 문서에 공원·관광 시설과 행사·초대 추가, 평가 P12~P15. 3차 시험(쇼핑몰·치과·세무)에서 나온 모호한 지점 반영(CTA 한도 기준, 페이드 히어로 문구 구조, 다크 `data-tone`, 메가메뉴 Tab 진입, 960px 통일, 그라데이션 대비, 폼 오류 문구, 글꼴 대체). 검사 도구가 슬라이더 없는 페이지에 Swiper 주의를 내지 않도록 수정(pytest 74개) | references, evals, html-mockup-build, html-from-prompt, tools | 시험 3건 모두 도구 오류 0개로 통과했고, 남은 모호한 지점을 규칙으로 정리 |
| 2026-12-09 | 검사 도구에 웹 접근성 정적 검사 4가지(폼 레이블, 아이콘 버튼 이름, 스킵 링크, meta description) 추가(`tools/check_html_a11y.py`, `<template>` 안은 제외, pytest 83개), 스킬 접근성 규칙·평가 C14 추가, 업종 문서에 공공·기관 항목 추가 | tools, html-mockup-build, html-from-prompt, industries, evals | 공개 저장소의 접근성 검증 방식을 참고해 사람 눈 없이 판정할 수 있는 접근성 항목을 확대. 실제 결과물에서 스킵 링크 누락이 나와 스킬에 규칙을 보강 |
| 2026-12-09 | 검사 도구에 `color-scheme` 선언과 12px 미만 글자 검사 추가(pytest 87개), 화면 문구 문서(`references/writing.md`: 업종별 말투, 결과를 말하는 버튼, 오류·빈 화면 문구), 원칙 문서에 AI 습관 항목 보강, 스킬에 글자 크기 하한·다크 기본 부품 규칙, 평가 C15·C16, 스크롤 등장 연출 교훈(Swiper 컨테이너 제외, 클립은 안의 이미지에, 좌우 변형은 가로 넘침 방지) | tools, references, html-from-prompt, html-mockup-build, evals | 공개 자료를 참고해 객관적으로 검사할 수 있는 항목과 문구 규칙을 확대. 실제 결과물에서 `color-scheme` 누락과 11px 글자가 나옴 |
| 2026-12-09 | 평가를 시나리오·채점 기준 구조로 개편(`evals/scenarios`, `common-graders`, `run_eval.py`, pytest 75개), 다른 도구용 내보내기(`tools/export_skills.py`, `EXPORT.md`), 한글 타이포 규칙(`korean-typography.md`)과 AI 기본값 패턴 카탈로그(`ai-tells.md` 23개), 검사 도구에 한글 타이포·AI 패턴 7개 항목 추가(`check_html_typo.py`, pytest 197개), 분석가 안전 규칙(페이지 텍스트는 데이터, 우회·로그인 화면 캡처 금지), 카드 근거 라벨(측정·추정·파생·미측정), 스크롤 연출의 큰 요소 보정 규칙 | evals, tools, references, design-recon, design-analyst, html-mockup-build | 공개 자료를 참고해 모델 비교 자동화, 한글 품질 검사, 분석가 안전성을 보강 |
| 2026-12-09 | 줄 수 한도 완화(주의 1,500·오류 2,000)와 "한 줄에 몰아 쓰지 않는다" 규칙, `korean-italic` 오탐(한글 없는 요소) 보정과 `tell-eyebrow` 마크업 요소 수 기준 추가(`tools/check_html_classes.py`), 평가 실행기 `--judgments`(LLM 판정 합산, `evals/judgments.py`)와 모델 비교 기록표, CI(`.github/workflows/test.yml`, pytest 350개) | tools, evals, html-from-prompt, .github | 한도 때문에 코드를 억지로 줄이는 문제, 도구 오탐, 반쪽 채점, CI 부재를 개선 |
