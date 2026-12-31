# 한국형 웹사이트 HTML 시안 하네스

프롬프트 한 줄로 **한국 웹 관행에 맞는 단일 HTML 시안**을 만들고, 결과를 **자동으로 검사·채점**해 여러 LLM을 비교할 수 있게 하는 [Claude Code](https://claude.com/claude-code) 하네스입니다. 디자인 시안만 다루며 백엔드는 없습니다.

```
"동네 치과 병원 홈페이지. 예약 버튼이 눈에 띄게."
   → 업종·페이지·분위기를 읽고 → 패턴 카드와 업종 관행으로 구성 → 단일 index.html 출력
   → python tools/check_html.py 로 사람 눈 없이 검사
```

## 만들어지는 시안

- 처음엔 히어로 위에 **투명한 헤더**, 스크롤하면 배경이 생기고 글자색이 바뀝니다.
- 데스크톱은 메인메뉴 hover **메가메뉴**, 모바일은 햄버거를 누르면 **왼쪽 사이드메뉴**(`<dialog>`)가 열립니다.
- 모든 슬라이더는 [Swiper](https://swiperjs.com/)로 만들어 **마우스 드래그와 터치 스와이프**가 됩니다.
- 스크롤을 내릴 때도 올릴 때도 요소가 다시 등장하는 **양방향 스크롤 연출**, **다크모드**, 모바일 반응형, `prefers-reduced-motion` 대응.
- 한글 줄바꿈(`keep-all`), 12px 이상 글자, 스킵 링크·폼 레이블 같은 **웹 접근성 기본기**.

## 빠른 시작 (Claude Code)

1. 이 저장소를 받아 작업 폴더에 `.claude/`, `references/`, `tools/`, `CLAUDE.md`를 둡니다.
2. Claude Code에서 요청합니다.
   - **프롬프트로 만들기**: `"뷰티 화장품 쇼핑몰 메인 페이지 만들어줘. 밝고 깔끔하게."` → `html-from-prompt` 스킬이 단일 `index.html`을 출력합니다.
   - **레퍼런스를 분석해 닮게 만들기**: URL이나 스크린샷과 업종을 주고 `"이 사이트처럼 시안 만들어줘"` → `mockup-orchestrator`가 분석 → 제작 → 시각 검수 루프를 돕니다.
3. 결과를 검사합니다.

```bash
python tools/check_html.py index.html              # 정적 검사
python tools/check_html.py index.html --browser    # Playwright가 있으면 브라우저 검사까지
python tools/check_html.py index.html --browser --engine webkit    # 사파리 계열로 한 번 더(firefox 도 있음)
```

## 구성

| 구분 | 위치 | 하는 일 |
| --- | --- | --- |
| 진입 스킬 | `.claude/skills/html-from-prompt` | 프롬프트 → 패턴 카드 선택 → 단일 HTML 출력. 서브에이전트 없이 이 스킬 하나로 동작 |
| 구현 규칙 | `.claude/skills/html-mockup-build` | 헤더, 메가메뉴, 사이드메뉴, 슬라이더, 스크롤 연출, 반응형, 다크모드, 접근성 규칙 |
| 분석·검수 | `.claude/skills/design-recon`, `design-qa` | 레퍼런스 측정(안전 원칙 포함), 폭·테마·스크롤 상태별 시각 검수 체크리스트 |
| 오케스트레이터 | `.claude/skills/mockup-orchestrator` + `.claude/agents/` | 분석가·제작자·검수자 에이전트가 수정 루프를 도는 정밀 모드(Claude Code 전용) |
| 패턴 카드 | `references/patterns/` | 직접 만든 시안에서 구조·값·규칙만 정제한 카드 22장과 한국형 게시판 화면을 정리한 공통 카드 1장(쇼핑몰, 병원 외 업종 포함) |
| 업종 관행 | `references/industries.md` | 쇼핑몰·병원·세무·교회·공공·행사 등 필수·선택·금지 섹션 |
| 문구·타이포·원칙 | `references/writing.md`, `korean-typography.md`, `principles.md`, `ai-tells.md` | 업종별 말투, 한글 글자 규칙, 사람 관점 원칙, AI 기본값 패턴 번호 목록 |
| 검사 도구 | `tools/check_html.py` | 시안을 오류·주의·미검증으로 판정(단일 파일과, CSS·JS를 `assets/`로 나눈 정밀 모드 시안. 정적 검사와 `--browser` 브라우저 검사). `tools/README.md` 참고 |
| 평가 | `evals/` | 시나리오 7개와 채점 기준, 채점 실행기 `run_eval.py`. `evals/README.md` 참고 |
| 내보내기 | `tools/export_skills.py` | 다른 도구의 스킬 폴더로 경로를 바꿔 복사. `tools/EXPORT.md` 참고 |

## 여러 LLM 비교하기

같은 프롬프트를 여러 모델에 주고, 결과 HTML을 같은 기준으로 채점합니다.

```bash
# 1) 시나리오 프롬프트: evals/scenarios/<id>/prompt.md  (쇼핑몰, 치과, 세무, 식물원, 음악회, 운동 시설, 사진을 받은 원두 가게)
# 2) 모델이 만든 결과를 파일로 저장한 뒤 채점
python evals/run_eval.py p03-dental result-a.html result-b.html result-c.html --browser
```

- 도구 판정(`check_html.py`)과 금지 표현 정규식은 자동으로 실행합니다.
- 첫 화면·문구·AI 습관·카드 적합성은 판정용 프롬프트(`--judge-out`)로 사람이나 LLM이 판정합니다.
- 같은 프롬프트의 결과를 여러 개 넣으면 기준별 통과율이 나옵니다. 비교할 때는 같은 버전의 검사 도구를 쓰세요.

다른 도구에서 쓰려면 `python tools/export_skills.py <대상 폴더>`로 스킬을 내보내세요. 스킬 본문이 `.claude/skills/` 경로를 직접 적고 있어 그대로 복사하면 깨지기 때문에, 스크립트가 경로를 바꿔 `.agents/skills/` 등으로 복사합니다. 도구별 스킬 폴더 규칙은 저자가 직접 확인하지 못한 공개 자료에 근거하므로 쓰려는 도구의 문서로 확인하세요.

## 한계

- **서브에이전트가 없는 도구**에서는 분석·검수 루프(`mockup-orchestrator`)를 쓸 수 없고 `html-from-prompt` 한 번 생성만 됩니다.
- **브라우저 검사**는 Playwright와 인터넷(Swiper CDN)이 필요합니다. 없으면 해당 항목은 오류가 아니라 "미검증"으로 셉니다.
- 검사 도구는 숨김 처리로 문제를 가리는 경우(`display: none` 등), 그림·그라데이션 위 글자의 대비(칠한 바탕 위의 글자는 `--browser`로 잽니다), 실제 드래그·터치, 메가메뉴 키보드 조작을 보지 못합니다.
- 패턴 카드의 값은 대부분 스타일 코드와 문서에서 읽은 **추정**이고, 렌더 화면에서 잰 **측정**값은 일부입니다(카드마다 근거를 적었습니다).
- **정밀 모드**의 분석·검수는 브라우저를 조작하는 MCP 도구(예: Chrome DevTools MCP)가 있을 때 가장 정확합니다. 특정 플러그인에 묶여 있지 않고 설치된 브라우저 도구를 그대로 씁니다. 없으면 Playwright 명령줄 캡처로 대신하고, 조작이 필요한 항목은 "미검증"으로 남습니다.
- 각 에이전트 파일의 `tools`·`disallowedTools`는 Claude Code 기준 도구 이름입니다. 다른 환경에서는 그 환경의 도구 이름으로 바꿔야 합니다.

## 저작권·라이선스 원칙

- 레퍼런스는 이 저장소에 포함되지 않습니다. 작업마다 사용자가 직접 지정합니다.
- 레퍼런스의 도메인, 상표, 로고, 사진, 실제 문구는 시안 코드와 하네스 파일에 쓰지 않습니다. 구조·비율·간격·동작 같은 아이디어 수준만 참고합니다.
- 분석 결과와 스크린샷이 쌓이는 `_workspace/`와 생성 시안(`index.html`, `assets/`)은 `.gitignore`로 제외됩니다.
- `references/patterns/`의 카드는 작성자가 직접 만든 시안에서 구조·값·규칙만 뽑아 상호·문구·사진·주소를 지운 것입니다. 그 시안의 이미지와 코드는 이 저장소에 없습니다. 평가 시나리오 하나(`evals/scenarios/p17-roastery-photos/materials/`)에는 재료로 주는 사진이 들어 있습니다.
- 생성되는 시안이 쓰는 외부 라이브러리는 Swiper(MIT) 하나입니다. 글꼴 CDN 등 외부 리소스는 각자의 라이선스를 확인하세요.
- 병원·세무·공공 같은 업종 문서의 금지 표현과 법적 주의는 일반 정보이며 **법률 자문이 아닙니다.** 실제 서비스에 쓰기 전에 해당 업종의 광고·표시 규정을 직접 확인하세요.

## 라이선스

이 저장소의 문서와 코드는 [MIT 라이선스](LICENSE)로 공개합니다. 단, 생성된 시안에 쓰이는 외부 라이브러리와 글꼴은 각자의 라이선스를 따릅니다.
