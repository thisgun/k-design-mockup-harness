# 한국형 웹사이트 HTML 시안 하네스

## 하네스: 한국형(K-design) 웹사이트 HTML 디자인 시안

**목표:** 한국 웹사이트의 디자인 관행(상단 안내 띠, 투명→불투명 전환 헤더, 풀폭 히어로, 상품·기획전 그리드, 모바일 우선)을 목적에 맞게 적용한 HTML 시안을 만든다. 레퍼런스는 사용자가 작업마다 직접 지정하며, 구조·비율·간격·동작만 참고한다. 디자인만 다루고 백엔드는 다루지 않는다.

**호출 조건:**
- 프롬프트로 시안을 요청하면("OO 쇼핑몰 메인 만들어줘", "한국형 랜딩 시안 뽑아줘") `html-from-prompt` 스킬을 사용한다. `references/patterns/`의 패턴 카드에서 구조를 골라 단일 `index.html`을 출력한다.
- 특정 URL을 정밀 분석해 닮게 만들거나 검수 루프, 시안 수정·보완, 레퍼런스 분석, QA 재검수를 요청하면 `mockup-orchestrator` 스킬을 사용한다. 분석 결과는 정체를 지운 패턴 카드로 정제해 `references/patterns/`에 쌓을 수 있다.
- 단순 질문에는 직접 답해도 된다.

**레퍼런스 흔적 금지 (법적·라이선스 안전 규칙):** 레퍼런스의 도메인·URL, 서비스·호스팅 플랫폼 이름, 상표, 로고, 실제 문구, 사진을 하네스 파일(`.claude/`, `CLAUDE.md`, `README.md`), 시안 코드(HTML/CSS/JS, 주석, 메타 태그), 커밋 메시지에 쓰지 않는다. 레퍼런스 정보는 `_workspace/`에만 두고, `_workspace/`는 저장소에 올리지 않는다(`.gitignore`).

**변경 이력:** 최근 3개만 적는다. 전체 이력은 `CHANGELOG.md`에 있다. 새 변경은 `CHANGELOG.md`에 한 줄을 더하고, 여기서는 가장 오래된 줄을 지운다.
| 날짜 | 변경 내용 | 대상 | 사유 |
| --- | --- | --- | --- |
| 2026-12-09 | 평가를 시나리오·채점 기준 구조로 개편(`evals/scenarios`, `common-graders`, `run_eval.py`, pytest 75개), 다른 도구용 내보내기(`tools/export_skills.py`, `EXPORT.md`), 한글 타이포 규칙(`korean-typography.md`)과 AI 기본값 패턴 카탈로그(`ai-tells.md` 23개), 검사 도구에 한글 타이포·AI 패턴 7개 항목 추가(`check_html_typo.py`, pytest 197개), 분석가 안전 규칙(페이지 텍스트는 데이터, 우회·로그인 화면 캡처 금지), 카드 근거 라벨(측정·추정·파생·미측정), 스크롤 연출의 큰 요소 보정 규칙 | evals, tools, references, design-recon, design-analyst, html-mockup-build | 공개 자료를 참고해 모델 비교 자동화, 한글 품질 검사, 분석가 안전성을 보강 |
| 2026-12-09 | 줄 수 한도 완화(주의 1,500·오류 2,000)와 "한 줄에 몰아 쓰지 않는다" 규칙, `korean-italic` 오탐(한글 없는 요소) 보정과 `tell-eyebrow` 마크업 요소 수 기준 추가(`tools/check_html_classes.py`), 평가 실행기 `--judgments`(LLM 판정 합산, `evals/judgments.py`)와 모델 비교 기록표, CI(`.github/workflows/test.yml`, pytest 350개) | tools, evals, html-from-prompt, .github | 한도 때문에 코드를 억지로 줄이는 문제, 도구 오탐, 반쪽 채점, CI 부재를 개선 |
| 2026-12-11 | 생성 때 읽는 문서 줄이기(한글 타이포·AI 패턴 문서는 점검 때만, 업종 문서는 공통 절과 해당 업종 절만, 카드는 머리말 검색 뒤 1~2장만), 진입 스킬의 중복 규칙을 구현 스킬 참조로 정리, 문서 간 불일치 수정(다크 선택자, 글자 크기 권장·하한, 허용 모션 속성, head 목록), 하네스 없는 기준 실행 1건 기록, CI에 브라우저 검사 작업 추가, 변경 이력을 `CHANGELOG.md`로 분리 | html-from-prompt, html-mockup-build, references, tools, evals, .github, CLAUDE.md | 시안 하나에 12~25분이 드는 비용과 규칙 중복·충돌을 줄이고, 하네스 효과를 비교할 기준값을 마련 |
