# tools — 시안 자동 검사

하네스가 만든 **HTML 시안**(단일 파일, 또는 로컬 CSS·JS를 나눠 연결한 정밀 모드 시안)을 사람 눈 없이 통과/실패로 판정한다. 같은 프롬프트(`evals/prompts.md`)로 여러 LLM이 만든 결과를 같은 잣대로 비교하려는 용도다.

| 파일 | 하는 일 |
|---|---|
| `check_html.py` | 명령줄 진입점, HTML 읽기, 정적 검사, 보고 |
| `check_html_css.py` | CSS 주석·문자열 가리기, 중괄호 파서, 색 리터럴 찾기, JS 주석 지우기 |
| `check_html_assets.py` | 연결된 로컬 CSS(`@import` 포함)·JS를 HTML 제자리에 끼워 한 글로 만들고, 지적의 줄 번호를 원래 파일로 되돌린다 |
| `check_html_a11y.py` | 접근성·폼 정적 검사(폼 레이블, 아이콘 이름, 스킵 링크, meta description, 개인정보 폼의 동의) |
| `check_html_typo.py` | 한글 타이포·AI 기본값 패턴 정적 검사(아래 「주의 (정적, 한글 타이포·AI 기본값 패턴)」) |
| `check_html_classes.py` | 마크업 클래스 색인(클래스를 가진 요소의 태그·글자 내용), 단순 클래스·주어 선택자 해석. `korean-italic`·`tell-eyebrow`·`use-paint`가 쓴다 |
| `check_html_svg.py` | `<use>`로 부른 SVG 그림에 닿지 않는 칠 규칙 찾기(`use-paint`) |
| `check_html_browser.py` | `--browser` 검사(Playwright) |
| `check_html_page_color.py` | 글이 놓인 바탕의 색 재기(`b-page-color`) |
| `check_html_long_text.py` | 글 제목·상품 이름·작성자 이름을 긴 글로 바꿔 재기(`b-long-text`) |
| `tests/` | pytest 시험과 합성 픽스처(`fixtures/good.html` 1개, `bad-*.html` 4개) |

정적 검사는 파이썬 표준 라이브러리만 쓴다(3.10 이상). 브라우저 검사만 Playwright가 필요하다.

## 사용법

```
python tools/check_html.py <파일.html> [--browser [--engine chromium|webkit|firefox]] [--json] [--forbid-file <경로>]
```

- `--browser`: Playwright가 있으면 `file://`로 열어 동작을 본다. 없으면 브라우저 항목을 **미검증**으로 세고(오류 아님) 설치 방법을 한 줄 알려 준다. Swiper를 CDN에서 받으므로 인터넷이 필요하다.
- `--engine`: `--browser`가 열 엔진. 기본은 `chromium`이고, `webkit`은 사파리(아이폰의 모든 브라우저) 계열이다. 만드는 동안은 기본값으로 돌리고 다 만든 뒤 `webkit`과 `firefox`로 한 번씩 더 돌린다. 설치는 `python -m playwright install webkit firefox`. 그 엔진이 없으면 다른 브라우저로 바꿔 열지 않고 모두 미검증으로 센다. `webkit`은 실제 아이폰이 아니라서 주소창 높이, 키보드, 글자 크기 설정은 볼 수 없다.
- `--json`: 첫 줄에 결과 JSON 한 줄(`errors`, `warnings`, `unverified`, `findings[]`; 각 항목에 `key`, `title`, `basis`, `message`, `details` 전부), 마지막 줄에 요약.
- `--forbid-file`: 한 줄에 금지 단어 하나(빈 줄과 `#` 줄은 무시, 대소문자 무시). 레퍼런스 사이트명·상표처럼 시안에 나오면 안 되는 말을 적는다. **이 목록은 저장소에 올리지 않는다**(사이트명을 적게 되므로). `_workspace/`처럼 `.gitignore`된 곳에 둔다. 주지 않으면 이 검사는 건너뛰고 미검증 1개로 센다.

**출력과 종료 코드**
- 둘째 줄은 브라우저 검사가 실제로 돌았는지 알린다: `브라우저 검사: 실행함(19항목 중 통과 N, 실패 N, 미검증 N)` 또는 `브라우저 검사: 실행 안 함(--browser를 주지 않았습니다)`. 엔진을 바꾸면 `브라우저 검사(webkit): …`처럼 이름이 붙는다. `--json` 출력에는 이 줄이 없다.
- 로컬 CSS·JS를 연결한 시안이면 셋째 줄에 `함께 읽은 파일: assets/css/tokens.css (515줄), …`가 나오고, 지적의 자리는 `assets/css/header.css 39행`처럼 그 파일의 줄이다. 줄 수 제한은 파일마다 800줄로 센다(단일 파일은 1,500줄). `--json` 출력에는 이 줄이 없다.
- 마지막 줄은 항상 `오류 N개, 주의 N개, 미검증 N개`다.
- 접근성 검사(`form-label`, `icon-name`, `skip-link`)는 스크립트·스타일·주석과 `<template>` 안을 건너뛴다. 이유: 스크립트가 만들거나 복제한 뒤 이름을 채우는 요소는 정적으로 알 수 없어서 오탐이 되기 때문이다. 대신 스크립트가 만드는 요소의 이름은 이 도구가 확인하지 못한다.
- 개수는 **실패한 검사 항목 수**다. 색 리터럴이 40곳이어도 오류 1개로 센다(위치는 세부 목록에 모두 있다). 모델끼리 비교할 때 한 가지 결함이 점수를 독차지하지 않게 하려는 것이다.
- 종료 코드: 오류가 있으면 1, 없으면 0. 파일을 읽지 못하는 등 검사 자체를 못 하면 한 줄 이유를 출력하고 2.
- `--browser` 없이 돌리면 브라우저 항목 19개가 미검증으로 남는다. 비교 표에는 `--browser --forbid-file`로 돌린 결과를 쓴다.

출력 예(`tests/fixtures/bad-structure.html`, 브라우저 줄 생략):
```
[오류] <html lang="ko">: <html lang="ko">가 없습니다(지금: en).
[오류] <h1> 정확히 1개: <h1>이 2개입니다. 정확히 1개여야 합니다.
    - 17행
    - 18행
[주의] <dialog> 사이드메뉴(showModal): 모바일 사이드메뉴가 <dialog> + showModal()이 아닙니다.
오류 8개, 주의 7개, 미검증 19개
```

## 검사 항목과 근거

근거 약어: **FP** = `.claude/skills/html-from-prompt/SKILL.md`, **MB** = `.claude/skills/html-mockup-build/SKILL.md`, **C1~C16** = `evals/prompts.md` 공통 점검.

### 오류 (정적, 15개 항목)
| key | 판정 | 근거 |
|---|---|---|
| `lang` | `<html lang="ko">`(또는 `ko-*`)가 없음 | FP(한국어 시안), MB 접근성 |
| `viewport` | `<meta name="viewport">`에 `width=device-width`가 없음(`x-width`처럼 이름이 다른 것은 세지 않음) | MB 반응형, C6 |
| `external` | `link`·`script`·`img`·`source`·`iframe`(+`video`·`audio`·`embed`·`object`·`track`·SVG `image`·`use`)의 `src`/`href`/`srcset`/`poster`/`data`와 CSS `url()`·`@import`가 http(s) 또는 `//`인데 허용 목록 밖. 허용: `https://cdn.jsdelivr.net/npm/swiper@12.2.0/…`의 `.css`·`.js`, `https://cdn.jsdelivr.net/gh/orioncactus/pretendard@…`의 `.css`(쿼리·`..`·다른 호스트·http 불가). `a href`는 제외 | C1, FP 글꼴·Swiper 줄, MB 접근성·성능 |
| `swiper-sri` | Swiper `link`/`script`에 `integrity`·`crossorigin`이 없거나, 12.2.0인데 해시가 FP에 적힌 값과 다름(틀린 해시는 브라우저가 Swiper를 막는다) | FP Swiper 줄 |
| `css-mode` | 스크립트(주석 제외)에 `cssMode:`가 `false` 아닌 값 | C5, MB 슬라이더 옵션 원칙 |
| `hidden-rule` | 전역(최상위 또는 `@layer` 안) `[hidden] { display: none !important; }`가 없음 | C12, FP, MB 슬라이더 |
| `reduced-motion` | `prefers-reduced-motion`이 CSS(주석 제외)에도 JS에도 없음 | C12, MB 접근성·성능 |
| `css-color` | `<style>`에서 토큰 블록 밖 선언 값의 색 리터럴. 토큰 블록 = 최상위(또는 `@layer`)의 `:root`, `:root[...]`, `:root:not(...)`, 그리고 `@media (prefers-color-scheme…)` 안의 같은 선택자. 색 리터럴 = `#hex`(3·4·6·8자리), `rgb(`·`rgba(`·`hsl(`·`hsla(`·`hwb(`·`lab(`·`lch(`·`oklab(`·`oklch(`·`color(`(단 첫 인자가 `var(`/`from var(`이면 허용), CSS 색 이름 148개. `transparent`·`currentColor`·`inherit`·`none`은 허용. 주석·문자열·`url()` 안은 무시 | C2, FP 단일 파일, MB 파일 구조 |
| `inline-color` | 인라인 `style="…"`, SVG `fill`·`stroke`·`stop-color`·`flood-color`·`lighting-color` 속성, 스크립트가 만드는 `style="…"`·`fill="…"`·`setAttribute('fill'|'style', …)`·`.style.x = '…'`의 색 리터럴(`none`·`currentColor`·`url(#…)` 허용). `<meta name="theme-color">`는 검사하지 않음 | C2, FP(SVG는 CSS 클래스로 칠함) |
| `local-address` | 파일 어디든(주석 포함) `localhost`, `127.0.0.`, `file:` | C1 |
| `asset-missing` | `<link rel="stylesheet">`·`<script src>`·`@import`가 부르는 로컬 파일이 없거나 읽히지 않음(UTF-8이 아님, 5MB 초과). 시안 폴더 밖의 파일, 네트워크 공유, 장치 이름은 읽지 않고 여기에 적는다. `<base href>`와 스크립트 안의 모듈 `import`는 따라가지 않는다 | MB 파일 구조 |
| `h1` | `<h1>`이 정확히 1개가 아님 | MB 접근성(시맨틱) |
| `landmarks` | `header`·`nav`·`main`·`footer` 중 빠진 것 | MB 접근성, FP §5 ⑧ |
| `lines` | 2,000줄 초과(1,500 초과는 주의) | FP 「1,500줄 상한(보통 1,100~1,400줄)」 |
| `forbid` | `--forbid-file`의 단어가 들어 있음 | C8, CLAUDE.md 레퍼런스 흔적 금지 |

### 주의 (정적, 25개 항목. 그중 `form-label`·`icon-name`은 오류)
| key | 판정 | 근거 |
|---|---|---|
| `lines` | 1,500줄 초과. 한도를 1,200/1,600에서 올린 이유: 낮은 한도를 맞추려고 여러 줄을 한 줄에 몰아 쓴 시안이 나와 읽기 어려워졌다 | FP |
| `swiper-dcl` | 슬라이더 마크업(Swiper 클래스·`data-slider`·`slider`/`carousel` 클래스)이 있는데 `new Swiper`(또는 `new window.Swiper`)가 없거나, `addEventListener('DOMContentLoaded'`가 없음. 슬라이더가 없는 페이지는 통과(규칙이 "슬라이더가 있으면 Swiper"라는 조건부이기 때문). 머리의 Swiper 링크 주소와 폼 요소(`input`·`label`·`select`)의 클래스(`range-slider` 등)는 슬라이더 흔적으로 보지 않는다 | C11, FP 스크립트 실행 순서 |
| `swiper-guard` | `new Swiper`가 있는데 `typeof Swiper` 계열 가드가 없음 | C11, MB 슬라이더 초기화 시점 |
| `theme-init` | `<head>`의 인라인 스크립트나 `defer`·`async` 없이 부르는 로컬 파일에 `data-theme`/`dataset.theme`가 없음 | C7, FP 테마 초기화 |
| `theme-toggle` | 본문 스크립트에 `data-theme`를 바꾸는 코드가 없거나, 토글 버튼(`data-theme-toggle` 같은 `theme` 속성, aria-label·title·class에 다크/라이트/테마/dark/theme)이 없음 | C7, MB 다크모드 |
| `inner-html` | `innerHTML`·`outerHTML`·`insertAdjacentHTML` | 사용자 보안 규칙(XSS) |
| `console-log` | `console.log(` | 사용자 코드 리뷰 규칙 |
| `img-alt` | `alt` 속성 없는 `<img>`(마크업과 스크립트 문자열) | MB 접근성 |
| `form-label`(오류) | 레이블이 없는 `input`·`select`·`textarea`. 통과 조건은 `aria-label`·`title`, 글이 있는 요소를 가리키는 `aria-labelledby`, 글이 있는 `label`의 `for`나 그 안에 들어 있음. `hidden`·`submit`·`button`·`reset`·`image` 형식은 제외 | MB 접근성(웹 접근성 3.3.2) |
| `icon-name`(오류) | 보이는 글자도 접근 가능한 이름도 없는 `button`·`a[href]`(아이콘만 있는 것). 안쪽 글자(`sr-only` 포함), `aria-label` 계열, 안쪽 `img`의 `alt`가 있으면 통과 | MB 접근성(웹 접근성 4.1.2) |
| `form-consent` | 개인정보를 받는 `<form>`(`input type="email"`·`tel`, 또는 text 계열 입력의 `name`·`id`가 name·phone·tel·mobile·email·이름·연락처·휴대폰·전화로 시작, 앞에 user·customer·cust·contact·guest·applicant와 `-`·`_`가 붙어도 됨)에 `required` 입력(체크박스 아닌 것)이나 필수(`required`) 동의 체크박스가 없음. 동의 레이블은 체크박스를 감싼 `label`, `label for`, 바로 뒤 60자 글자 가운데 하나에 「동의」가 있으면 인정한다. 검색 폼처럼 개인정보를 받지 않는 폼, 비밀번호 입력이 있고 다른 글자 입력(text·email·tel 등, hidden·checkbox 제외)이 하나뿐인 로그인 폼은 보지 않는다. 필드 이름이 `nm` 같은 약어이면 개인정보 폼으로 알아보지 못한다 | FP 폼, IND 공통 |
| `tabpanel-empty` | `role="tabpanel"`인 요소 안에 글자도 자식 요소도 없음(공백·주석만 있는 것 포함). 닫는 태그가 없거나 스크립트·`<template>` 안의 것은 보지 않는다. 첫 화면이 비는 것(`data-section="hero"`에 글자 없음)과 JS를 끈 렌더 검사는 하지 않는다 | FP 첫 화면·탭 패널 내용은 HTML에 둔다 |
| `skip-link`(주의) | 본문으로 건너뛰는 링크(`href="#id"`이고 글자·클래스에 skip/바로가기/건너뛰기)가 없거나 대상 id가 문서에 없음 | MB 접근성(웹 접근성 2.4.1) |
| `meta-description`(주의) | 내용이 있는 `<meta name="description">`이 없음 | FP `<head>` 구성 |
| `color-scheme`(주의) | `<style>` 어디에도 `color-scheme:` 선언이 없음(다크에서 스크롤바·선택 상자·체크가 밝게 남음) | C7, MB 다크모드 |
| `theme-meta` | 머리에 `<meta name="color-scheme" content="light dark">`(light·dark 둘 다), `media`에 `prefers-color-scheme: light`·`dark`가 각각 붙은 `<meta name="theme-color">`, `@media (prefers-color-scheme: dark)` 안에서 `:root` 계열 선택자로 `--` 토큰을 다시 정의한 규칙 가운데 빠진 것을 세부에 나열한다. JS가 꺼진 다크 사용자의 라이트 화면과 어긋난 주소창 색을 막는다 | FP `<head>` 구성·테마 초기화, MB 다크모드 |
| `small-text`(주의) | `font-size`가 숫자 하나로 12px(0.75rem) 미만. `var()`·`clamp()`·0은 판정하지 않음. `em`은 부모 크기를 몰라 16px 기준으로 세고, 그 상세 줄에 그렇게 셌다는 것과 `rem`으로 두라는 말을 붙인다(큰 숫자 옆 단위처럼 부모가 크면 실제로는 더 크다) | MB 접근성·성능(글자 크기 하한) |
| `autoplay-pause` | `autoplay:`(false 제외)가 있는데 `autoplay.stop/start/pause/resume(` 호출도, 정지·재생·pause·play가 들어간 버튼 속성도 없음. 또는 `pause()/resume()`만 씀 | C10, MB 슬라이더(stop/start 이유) |
| `data-section` | `data-section` 속성이 하나도 없음 | FP, MB 만드는 순서와 점검 |
| `dialog-drawer` | `<dialog>` 요소나 `showModal(` 호출이 없음 | C6, MB 모바일 사이드메뉴 |
| `long-swipes` | `new Swiper`가 있는데 `longSwipesRatio`가 없음 | MB 슬라이더 드래그 민감도 |
| `swiper-options` | `ul.swiper-wrapper`가 있는데 스크립트(주석 제외)에 `slideRole`이 없음. 또는 스크립트에 `keyboard: true`, `keyboard: { …enabled: true }`(키보드 기본 기능은 화면의 모든 슬라이더를 함께 넘긴다). 걸린 곳을 세부에 나열한다. `slideRole` 값이 `listitem`인지는 보지 않는다 | MB 슬라이더(목록 슬라이더 `slideRole`, 키보드) |
| `reveal-rules` | 스크립트(주석 제외)의 `unobserve(` 호출 가운데 앞 400자 안에 `is-visible`이나 `reveal`이 있는 것(숫자 올리기·지연 로딩 관찰자의 `unobserve`는 보지 않는다), CSS 어디든 `will-change` 선언, `swiper`와 `reveal` 클래스를 함께 가진 요소, `data-section="hero"` 또는 `"header"` 안(자신 포함)의 `.reveal`. 걸린 곳을 세부에 나열한다. 양방향 재생이 깨지거나 첫 화면이 비거나 슬라이더가 안 끌리는 구현을 모양으로 잡는다 | MB 스크롤 등장 연출(`unobserve`·`will-change`·Swiper·히어로), FP §5 ⑦ |
| `motion-props` | `transition`·`transition-property` 값에 `all`이나 레이아웃 속성(`width`·`height`와 `min-`·`max-` 짝, `top`·`left`·`right`·`bottom`, `margin*`·`padding*`, `font-size`, `gap`, `inset*`, `grid-template-rows`·`grid-template-columns`)이 있음. `transition`의 항목이 속성 이름 없이 시간부터 시작하면(`.3s ease`, `200ms`) 암묵적 `all`이라 같이 건다. 또는 `html`·`:root`·`body` 선택자의 `scrollbar-gutter`에 `stable`. `var()`에 든 값은 판정하지 않고, `html.is-lock` 같은 잠금용 선택자는 전역이 아니라 보지 않는다 | MB 헤더·스크롤 등장 연출·모바일 사이드메뉴 |
| `use-paint` | `fill`·`stroke`를 준 선택자의 주어 클래스가 `<symbol>`·`<defs>` 안의 도형에만 있는데, 그 도형의 조상으로는 맞지 않는 선택자(`.card .leaf`). `<use>` 사본에는 원본 자리에서 맞는 규칙만 적용되어 그림이 검게 나온다. 중첩 규칙과 `@media` 안도 본다. 도형의 클래스를 바로 칠하고(`.leaf { fill: var(--leaf); }`), 자리마다 다른 색은 부르는 쪽에 변수로 준다 | MB 파일 구조(SVG 칠하기) |

### 주의 (정적, 한글 타이포·AI 기본값 패턴, 10개 항목)
구현은 `check_html_typo.py`. 근거 약어: **KT** = `references/korean-typography.md`, **AT** = `references/ai-tells.md`(번호는 그 문서의 항목). 모두 `<style>`(주석·문자열 제외)만 보고, `var()`·`calc()`·`clamp()` 같은 동적 값은 판정하지 않는다.

| key | 판정 | 근거 |
|---|---|---|
| `keep-all` | CSS 어디에도(토큰 블록 포함) `word-break: keep-all`이 없음 | KT 1절, AT KR-2 |
| `korean-italic` | 토큰 블록 밖에 `font-style: italic`·`oblique`가 있음(세부에 행·선택자). 쉼표로 묶인 모든 선택자가 라틴 전용인 규칙은 제외. 라틴 전용 = 한국어가 아닌 `:lang(…)`으로 좁혀졌거나, 단순 클래스(`.name`, `tag.name`)이고 문서에 그 요소가 있으며 그 요소들의 글자(자손 포함, 스크립트·주석 제외)에 한글(가-힣)이 하나도 없음(로고 글자 "T" 같은 경우). 요소가 없거나 선택자가 복잡하면(자손·의사 클래스·여러 클래스) 기존대로 걸린다. 또 정적 마크업에 한글이 든 `em`·`i`·`cite`·`address`가 있는데 그 태그(또는 `*`)에 `font-style: normal`을 거는 규칙이 없으면 세부에 걸린다(브라우저 기본 이탤릭). `.prose em`처럼 조상이 붙은 선택자도 인정한다. 태그 규칙이 없어도 한글이 든 그 태그 요소가 모두 `font-style: normal`을 건 단순 클래스(`.hl`, `em.hl`)를 하나 이상 가지면 걸지 않는다(클래스 없는 요소가 하나라도 남으면 건다). 라틴 글자만 든 `<i class="icon">`는 보지 않는다 | KT 4절, AT KR-3 |
| `input-font-size` | `input`·`select`·`textarea` 선택자(속성 선택자·`.input` 같은 클래스·`::placeholder` 제외)의 `font-size`가 숫자 하나로 16px(1rem) 미만 | KT 3절(iOS 확대) |
| `body-line-height` | `body`·`html`·`:root`·`p` 선택자의 `line-height`(또는 `font` 단축 속성의 `/값`)가 단위 없는 숫자로 1.5 미만 | KT 2절, AT KR-5 |
| `heading-line-height` | `h1`~`h3` 태그 선택자, 또는 문서에서 `h1`~`h3` 요소에 붙은 단순 클래스 선택자의 `line-height`(또는 `font` 단축 속성의 `/값`)가 단위 없는 숫자로 1.15 미만 | MB 한글 타이포(행간)(「1.15 미만 금지」), KT 2절 |
| `korean-letter-spacing` | 토큰 블록 밖 `letter-spacing`이 양수(단위 있는 숫자)이고, 선택자가 태그 하나나 단순 클래스이며 그 요소들의 글자에 한글이 하나라도 있음. 문서에 그 요소가 없으면 걸지 않는다 | MB 한글 타이포(자간)(「한글에 양수 자간을 쓰지 않는다」), KT 2절 |
| `serif-font` | `font-family`·`font`와 글꼴 토큰(`--font-*`, `--serif` 등), `@font-face`의 값에 세리프 이름(바탕·명조 계열, Georgia, Times, `… Serif …`)이나 `serif`가 있음. 토큰은 정의한 곳에서 한 번만 센다. 이름으로 알 수 없는 토큰(`--display`)은 목록이 `serif`로 끝나면 본다. Pretendard 뒤의 세리프와 `var()` 뒤의 `serif` 키워드는 세지 않는다. 사용자가 명조를 요구한 시안이면 남기고 이유를 적는다 | KT 8절 |
| `tell-gradient-text` | `background-clip: text`(`-webkit-` 포함)가 있음 | AT TY-3 |
| `tell-eyebrow` | `text-transform: uppercase`와 양수 `letter-spacing`(0.08em·rem 이상 또는 1px 이상)을 함께 가진 선택자가 3개 이상(쉼표로 묶인 선택자는 따로 세고, 같은 선택자의 두 규칙에 나뉘어 있어도 센다), 또는 그 선택자들의 주어(마지막 복합 선택자의 태그·클래스)에 맞는 마크업 요소가 3개 이상(`.eyebrow` 하나를 모든 섹션에 붙인 경우. 한 요소는 한 번만 센다) | AT TY-2·KR-4, KT 7절 |
| `tell-emoji` | 화면 글자(스크립트·스타일·template·주석·태그 속성 제외, 문자 참조는 풀어서)에 이모지가 3개 이상. 이모지로 기본 표시되는 문자만 센다(×·›···★·✓ 같은 단순 기호는 제외, 뒤에 U+FE0F가 붙으면 셈). 결합 이모지·국기는 하나로 센다 | AT IC-1, `references/writing.md` 5절 |

### 브라우저 (`--browser`, 19개 항목, 실패는 오류. `b-page-color`만 주의)
폭 375·960·1024·1100·1440(가로 넘침만 320도, 메뉴 전환만 959도), 높이 900, 각 검사마다 새 컨텍스트로 `file://`을 연다.

| key | 판정 | 근거 |
|---|---|---|
| `b-console` | 모든 검사 중 생긴 콘솔 `error`와 페이지 스크립트 예외 | C9 |
| `b-overflow` | 320과 다섯 폭에서 `document.documentElement.scrollWidth > innerWidth`. 320에서는 이것만 잰다(다른 측정까지 넓히면 실행 시간과 새 오판정이 늘어서). 같은 폭에서 `html`·`body`·`main`의 `overflow-x`와 등장 연출의 이동을 잠깐 끄고, 화면 가장자리를 2px 넘게 벗어난 글·단추·링크·입력 칸·사진도 찾는다. `main`에 `overflow-x: clip`을 걸면 넘친 글이 잘려도 `scrollWidth`는 그대로이기 때문이다. 붙박이(`fixed`) 머리와 하단 바에서 걸쳐 잘린 것도 잡는다. 스스로 자르거나 넘기는 조상(`overflow`가 `visible`이 아님, `clip-path`, 슬라이더, `dialog`, `.sr-only`) 안, 화면 안에 있는 칸의 말줄임, `aria-hidden` 장식, `alt=""`인 사진, 안 보이는 요소, 화면 밖으로 통째로 치운 붙박이 판과 스킵 링크는 뺀다 | C6, MB 기준 폭(최소 320), FP §5 ⑤ |
| `b-overlap` | 다섯 폭에서 버튼·링크(`button`, `a[href]`)의 상자가, 조상도 자손도 아니고 바탕색이 있는 요소와 가로·세로 모두 8px 이상 겹침. 둘 다 일반 흐름(공통 조상까지 `absolute`·`fixed`·`sticky` 없음)일 때만 본다. 높이를 잘못 준 막대나 음수 여백이 버튼을 덮을 때 생긴다. 슬라이더 안과 일부러 띄운 요소(배지, 떠 있는 버튼)는 보지 않는다. `data-overlap-ok`를 단 요소(디자인이 정한 겹침, 예: 히어로 위로 올라온 바로가기 판) 안의 버튼·링크는 그 요소 밖과의 겹침을 세지 않고, 그 요소가 바깥의 버튼·링크를 덮는 것은 그대로 잡는다 | C6 |
| `b-squeezed` | 다섯 폭에서 글자 12자 이상인 글 요소(`p`, `li`, `h1`~`h4`, `dd`, `dt`, `figcaption`, `blockquote`)가 글자 6개 폭보다 좁은 칸에서 5줄 이상으로 접힘. 격자 칸 지정이 다른 규칙에 덮여 카드가 좁아질 때 생기며 가로 넘침이 없어 `b-overflow`로는 보이지 않는다 | C6 |
| `b-svg-text` | 다섯 폭에서 보이는 `svg text`가 화면에 그려진 크기(글자 크기 × 그림이 줄어든 배율)로 12px 미만. `small-text`는 CSS에 적힌 값만 보므로 그림과 함께 줄어든 글자를 놓친다. `<img>`로 넣은 SVG 속 글자는 보지 못한다 | C15, MB 접근성·성능(글자 크기 하한) |
| `b-legend-grid` | 다섯 폭에서 `display: grid`이고 `min-width`를 바꾼(`0` 등) `fieldset`의 선택지가 나란히 놓여 있는데(흐름 안에서 윗변이 같은 자식이 둘 이상), `legend`가 줄을 다 쓰지도(`grid-column: 1 / -1`) 않고 `absolute`·`fixed`·`float`로 흐름에서 빠지지도 않음. 사파리 계열(webkit 27.2에서 확인)은 그 `legend`를 격자 칸으로 세어 묶음 이름이 선택지 옆에 끼어든다. `min-width`를 건드리지 않은 `fieldset`은 괜찮다. 크롬에서는 모양이 멀쩡해 짜임으로 찾는다 | C6, MB 브라우저 차이 |
| `b-swiper` | `.swiper` 가운데 `swiper-initialized`가 아닌 것이 있음. 슬라이더가 없는 페이지는 통과(정적 검사 `swiper-dcl`과 같은 조건부 규칙이고, 직접 만든 슬라이더는 `swiper-dcl`이 잡는다) | C11, C5 |
| `b-header` | 1440에서 스크롤 0일 때 `is-scrolled`가 없고, 600px 스크롤하면 생기고, 0으로 돌아오면 사라지는지(헤더 자신·조상·자손 중 하나에 붙으면 인정) | C3 |
| `b-mega` | 트리거가 없고 1440에서 보이는 `header nav` 링크가 1~4개이며 모두 같은 페이지 구역(`href="#id"`)으로 가면 한 페이지 랜딩으로 보고 통과한다. 그 밖에는 1440에서 `header nav [data-mega]`(없으면 `aria-controls` 버튼) 첫 항목에 hover하면 `aria-expanded="true"`, 헤더 `is-mega-open`, 또는 `aria-controls` 패널이 보이는지. 그 전에, 닫힌 판(`aria-controls` 대상과 `header .mega`) 안의 링크·버튼이 Tab 포커스를 받지 않는지(`visibility: hidden`, `display: none`, `inert`, `tabindex="-1"` 가운데 하나면 통과. `opacity: 0`만이면 실패) | C4 |
| `b-drawer` | 375에서 보이는 `[aria-controls][aria-expanded]`(dialog를 가리키는 것 우선, 여럿이면 이름에 「메뉴」·menu가 있는 것, 없으면 대상 dialog에 `drawer` 클래스가 있는 것, 그래도 없으면 첫 번째)를 누르면 `dialog[open]`, 왼쪽에 붙음, 딤 클릭으로 닫힘, Esc로 닫힘 | C6, MB 모바일 사이드메뉴 |
| `b-reduced` | `reduced_motion="reduce"`에서 자동 재생 슬라이더의 정지·멈춤·재생·pause·play 버튼(`data-autoplay-toggle` 속성이 있는 것, 슬라이더 `.swiper` 안, `aria-controls`로 슬라이더를 가리키는 것, 또는 부모·조부모의 자식으로 `.swiper`가 있는 같은 칸)이 보이지 않는지. 클래스 이름은 보지 않고 영문은 낱말 경계로 본다(「제품 영상 재생」 같은 슬라이더 밖 단추는 대상이 아니다) | C12 |
| `b-dark` | 1440(라이트 설정)에서 다크 토글을 최대 두 번 눌러 `data-theme="dark"`가 되는지 | C7 |
| `b-word-break` | 다섯 폭에서 `keep-all`이 걸린 글의 낱말(공백으로 나눈 2~20자. 주소·번호처럼 `@`·`:`·`_`·`-`·`//`가 든 것과, 띄어쓰기가 없는 중국어·일본어는 뺀다)이 두 줄에 걸친 곳. 칸이 낱말보다 좁거나, 가운뎃점·빗금이 줄바꿈 자리가 된 것(「사료 / ·간식」)이다. 여는 괄호 앞과 닫는 괄호 뒤는 칸이 넉넉해도 브라우저가 줄을 바꾸는 자리라 세지 않는다(「넉넉한 채 / (온돌방)」). 처음 화면에 숨은 탭 패널(`role="tabpanel"`)은 재는 동안만 펼쳐서 본다. 슬라이더 안과, 클래스와 상관없이 눈에만 감춘 글(`clip: rect(0 0 0 0)`, `clip-path: inset(50%)`, 넘침을 감춘 1px 상자 안)은 보지 않는다 | C6, KT 1절 |
| `b-contrast` | 라이트 다섯 폭과 다크(`prefers-color-scheme: dark`) 1440에서, 화면에 그려진 글자색과 그 글을 덮은 가장 가까운 칠한 바탕색의 대비가 4.5(큰 글자 3) 미만인 곳. 큰 글자는 24px 이상, 또는 굵기 700 이상이면서 18.66px 이상이다. 색은 캔버스에 칠해 RGB로 읽는다(oklch 등도 맞게 잰다). 기준에 못 미친 글은 화면 안으로 옮겨 그 자리에 실제로 겹쳐 그려진 요소(`elementsFromPoint`)로 바탕을 다시 확인한다. 히어로처럼 바탕 그림을 형제 층에 둔 짜임을 잘못 재지 않으려는 것이다. 바탕에 그림·그라데이션이나 칠한 가상 요소가 있는 글, 화면 안으로 옮길 수 없는 글(평소 숨은 건너뛰기 링크), 머리(히어로 위에 투명하게 겹친다), 슬라이더, 대화상자, 반투명 글자는 뺀다 | C7, MB 접근성 |
| `b-page-color` | 1440 라이트에서 글마다 그 글 밑에 칠한 색을 찾아 글자 수로 센다(반투명한 색은 밑의 색과 섞는다. 그림·그라데이션 위의 글, 닫힌 대화상자, 화면 옆으로 치워 둔 메뉴는 뺀다. `html`·`body`·`main`의 그라데이션은 색들의 평균으로 본다). 글이 가장 많이 놓인 밝은 바탕(세 채널 평균 200 이상)이 흰색(가장 어두운 채널 254 이상)이 아니고, 페이지의 바탕에도 색이 돌거나 밝은 면에 놓인 글의 60%가 넘게 그 한 가지 면에 있으면 알린다. 연한 회색 바탕에 흰 상자를 놓은 커뮤니티 홈과, 흰 바탕에 옅은 구역을 섞은 홈은 통과한다. 사용자가 바탕색을 직접 정할 수 있어 브라우저 항목 가운데 이것만 **주의**다 | MB 밝은 화면의 바탕 |
| `b-long-text` | 320과 다섯 폭에서, 화면의 이름을 브라우저 안에서만 긴 글(제목 44자, 작성자 13자)로 바꿔 한 번 더 재고 되돌린다. **새로 생긴 문제만** 알린다: 화면이 옆으로 밀림, 화면 밖으로 잘림, 옆의 날짜·값·단추가 사라지거나 덮임, 고정한 카드 높이를 넘침, 옆의 글이 눌리거나 낱말이 끊김, 이름이 12줄 이상으로 접힘(320에서는 옆 글의 찌그러짐·단추 겹침·낱말 끊김을 재지 않는다). 이름은 `main`에서 같은 모양이 셋 이상 늘어선 카드나 줄 가운데 ① 날짜·「3분 전」·평점·조회나 댓글 수가 붙었거나 ② 값(원)과 함께 사진·링크·단추가 있는 것에서, 제목(`h2`~`h6`) → 제목·이름 클래스 → `strong`·`b` → 링크 차례로 찾는다. 여러 줄에 똑같이 나오는 글(BEST, 할인 배지)은 이름으로 보지 않는다. 값이나 날짜가 가까이 있는 `h1`(상품 상세, 글 보기)도 바꾼다. 작성자는 작성자 클래스, 후기·댓글 안의 `name` 클래스, 가린 이름(김서**)으로 찾는다. 메뉴·탭·첫 화면(hero, visual, banner)·대화상자의 글, 단추와 입력 칸의 이름, 「30분」·「12개」 같은 수만 붙은 소개 카드·분류, 장바구니 합계는 바꾸지 않는다. 그런 목록이 없는 페이지는 통과 | C6 |
| `b-popup-offscreen` | 375·1440에서 맨 아래로 내린 채 꼬리의 펼침 단추(`aria-haspopup`·`aria-expanded`)를 하나씩 눌러, 새로 뜬 떠 있는 요소(`absolute`·`fixed`)가 화면 위아래 밖으로 나가는지. 흐름 안에서 펼쳐지는 접이식 칸은 보지 않는다 | C6, MB 꼬리의 펼침 목록 |
| `b-menu-switch` | 959에서 머리에 사이드메뉴 햄버거가 보이고, 960에서 머리 nav의 주메뉴(`a[href]`·`button`)가 하나 이상 보이며 그 햄버거는 보이지 않는지. 햄버거는 959에서 `b-drawer`와 같은 기준(머리 안으로 좁힘)으로 고르고, 그 단추의 `aria-controls` 대상을 가리키는 머리 안 단추를 두 폭에서 센다. `[data-mega]`가 붙은 전체 카테고리 단추는 960 이상에서도 주 메뉴 옆에 남을 수 있어 세지 않는다. 「보인다」는 크기 1px 넘게 화면 안에 그려지고 `checkVisibility`(자신과 조상의 `display`·`visibility`·`opacity`)를 통과한 것. 어느 폭에서 가로 메뉴도 햄버거도 보이지 않으면(예: 가로 메뉴를 1024에서야 보임) 메시지가 그렇게 알린다 | C4, C6, MB 반응형(메뉴 전환 960px) |
| `b-img` | 375·1440에서 `<img>`마다 ① 파일을 따로 불러 깨졌는지(지연 로딩이라 아직 받지 않은 사진도 본다) ② `width`·`height` 속성이 있는지 ③ 첫 화면에 보이는 사진에 `loading="lazy"`가 붙었는지 ④ 화면 높이의 1.5배 아래에서 시작하는 사진에 `loading="lazy"`가 빠졌는지 ⑤ 같은 줄(사진이 든 형제 카드를 가진 가장 가까운 부모, 구역 `section`·`main`·머리·꼬리·`nav`·`aside`·`dialog`를 넘지 않음)의 서로 다른 카드에 같은 사진 파일이 또 나오는지(`data:` 그림과 슬라이더가 복제한 슬라이드는 빼고, 구역이 다르면 세지 않음). ③④⑤의 「보이는」 사진은 크기가 있고 `visibility`·`opacity`로 숨지 않은 것(넘기기 전 슬라이드처럼 투명하게 숨은 사진은 빼고, ②는 숨은 사진도 본다). 사진이 없는 시안은 통과 | `references/photos.md` |

검사 도중 예외가 나거나 판정 조건이 안 맞으면(예: 페이지가 짧아 스크롤 불가) 그 항목만 미검증이 된다.

### C1~C16 대응
| 점검 | 이 도구 |
|---|---|
| C1 단일 파일·외부 라이브러리 | `external`, `local-address` |
| C2 색 리터럴 | `css-color`, `inline-color` |
| C3 투명→스크롤 헤더 | `b-header`(배경·글자색 변화 자체는 보지 않음) |
| C4 메가메뉴 | `b-mega`(hover로 열리는지와 닫힌 판이 포커스를 받지 않는지. 키보드로 여는 동작은 보지 않음), `b-menu-switch`(960에서 가로 메뉴가 보이는지) |
| C5 드래그 | `css-mode`, `b-swiper`(실제 드래그는 보지 않음) |
| C6 가로 넘침·사이드메뉴 | `viewport`, `dialog-drawer`, `b-overflow`(320 포함), `b-long-text`, `b-legend-grid`, `b-drawer`, `b-menu-switch`(959에서 햄버거가 보이고 960에서 숨는지) |
| C7 다크·대비 | `theme-init`, `theme-toggle`, `theme-meta`, `b-dark`, `b-page-color`, `b-contrast`(그림·그라데이션 위 글자는 보지 않음) |
| C8 실제 상표 | `forbid`(목록에 적은 것만) |
| C9 콘솔 | `b-console` |
| C10 일시정지 버튼 | `autoplay-pause` |
| C11 Swiper 초기화·옵션 | `swiper-dcl`, `swiper-guard`, `swiper-sri`, `swiper-options`, `b-swiper` |
| C12 움직임 줄이기·움직임 속성 | `reduced-motion`, `hidden-rule`, `motion-props`, `b-reduced` |
| C13 양방향 스크롤 등장 | `reveal-rules`(`unobserve`·`will-change`·Swiper와 첫 화면의 `.reveal` 같은 금지 모양만. 실제로 위아래 양방향 재생되는지는 사람·LLM 판정) |
| C14 접근성 기본 | `form-label`, `form-consent`, `icon-name`, `skip-link`, `meta-description`, `tabpanel-empty` |
| C15 글자 하한·다크 기본 부품 | `small-text`, `b-svg-text`, `color-scheme`, `heading-line-height`, `korean-letter-spacing`, `korean-italic`, `serif-font` |
| C16 화면 문구 | 보지 않음(사람·LLM 판정) |

## 시험

```
python -m pytest                                          # 저장소의 시험 전부(루트에서, 브라우저 시험은 건너뜀)
python -m pytest tools/tests -p no:cacheprovider          # 정적 검사 시험
CHECK_HTML_BROWSER=1 python -m pytest tools/tests -p no:cacheprovider   # 실제 브라우저 시험 추가(인터넷, 2~5분)
python -m pytest tools/tests --cov=tools --cov-report=term-missing      # pytest-cov가 있을 때
```
픽스처는 전부 합성이다. `evals/results/*`는 저장소에 올라가지 않으므로 시험에 쓰지 않는다. 실제 브라우저 시험은 `good.html`이 브라우저 항목을 모두 통과하고, 일부러 망가뜨린 사본이 모든 항목에서 걸리는지 본다.

## 한계 (이 도구가 통과시켜도 사람이 봐야 하는 것)

- **숨겨서 감추기는 정적 검사로 못 잡는다.** `display: none`, `visibility: hidden`, `opacity: 0`, `overflow: hidden`(`html`·`body`·`main`에 건 것은 `b-overflow`가 잠깐 끄고 보지만, 그 안의 다른 칸에 건 것은 일부러 자른 것으로 본다), 화면 밖 위치로 문제를 가리는 것은 판정하지 않는다. 참고 키트처럼 이 속성들을 금지하면 정상 시안(닫힌 패널, 스크린리더 전용 글자)까지 오류가 되어서 넣지 않았다.
- 시맨틱 검사는 태그가 있는지만 본다. 빈 `<nav>`나 보이지 않게 숨긴 `<h1>`도 통과한다.
- 색 리터럴: `url(data:image/svg+xml,…fill='%23fff')`처럼 URL 안에 넣은 색, 문자열을 이어 붙여 만든 색(`'#' + hex`), 위에 적은 형태 밖의 JS 스타일 지정은 못 잡는다. 반대로 토큰 선택자를 `:root` 계열로만 인정하므로 `html[data-theme="dark"]`나 `[data-theme="dark"]`에 둔 토큰은 오류로 나온다(규칙 문서가 `:root`를 요구한다). 이름 값을 받는 속성(`animation`, `font`, `grid`, `counter` 등) 밖에서 색 이름과 같은 사용자 정의 이름을 쓰면 오탐한다.
- 외부 주소: 스크립트가 실행 중 만드는 요청(`fetch`, 동적 `<script>`), `meta`의 `og:image` 같은 주소는 보지 않는다. 실제 요청은 `--browser`의 콘솔 오류로만 간접 확인된다.
- `swiper-dcl`은 `DOMContentLoaded` 리스너가 있는지만 보고, `new Swiper`가 실제로 그 안에서 불리는지 호출 경로는 따라가지 않는다. `window.onload`만 쓴 시안은 동작해도 주의가 나온다.
- 버튼 찾기(다크 토글, 일시정지, 햄버거, 메가메뉴 트리거)는 속성·글자 키워드와 `aria-*` 관행에 기댄다. 관행을 따르지 않은 시안은 기능이 있어도 "찾지 못함" 오류가 날 수 있다. 오류 메시지에 무엇을 찾았는지 적혀 있으니 의심되면 열어 본다.
- 브라우저 검사가 보지 않는 것: 그림·그라데이션 위 글자의 대비(히어로 등. `b-contrast`는 칠한 바탕색만 잰다), 실제 마우스 드래그·터치 스와이프(C5), 메가메뉴 키보드 조작(C4), 헤더 배경·글자색 값(C3), 첫 화면 번쩍임, 프롬프트별 추가 점검(P1~P8), 디자인 품질. 창 높이는 900 하나뿐이다.
- 인터넷이 없으면 Swiper를 받지 못해 `b-swiper`·`b-console` 등이 실패한다. 결과를 비교할 때 같은 환경에서 돌린다.
- 금지 단어는 목록에 적은 낱말을 그대로 찾을 뿐이다. 목록에 없는 상표나 실제 주소·전화번호는 잡지 못한다.
- 한글 타이포·패턴 검사는 주로 CSS 선언의 모양을 보고, 마크업은 정적 요소의 클래스와 글자만 본다. 스크립트가 만들거나 `textContent`로 채우는 요소는 보지 않는다.
- `korean-italic`: 글자 내용으로 빼 주는 것은 단순 클래스 선택자뿐이다. `.logo .mark`처럼 복잡한 선택자는 라틴 글자만 담겨도 걸린다(`:lang(en)`으로 좁히거나 단순 클래스로 쓰면 빠진다). 반대로 정적 요소는 라틴 글자뿐인데 스크립트가 나중에 한글을 넣는 클래스는 놓친다. `font: italic …` 단축 속성과 인라인 `style`은 보지 않는다. 기본 이탤릭 되돌림은 규칙의 유무만 보고(`em`에만 걸고 `cite`는 빠뜨리면 `cite`를 잡는다), 되돌림 규칙이 실제로 그 요소에 이기는지(명시도, 더 늦은 `italic`)는 따지지 않는다.
- `motion-props`는 `var()`로만 된 값을 보지 않는다(`transition: var(--t)`).
- `use-paint`는 확실한 것만 알린다. 태그로만 고른 주어(`.card path`), 형제 결합자, 같은 클래스가 `<symbol>` 밖의 요소나 스크립트 문자열에도 있는 것, 스크립트가 `html`·`body`에 붙이는 클래스가 조상인 것은 넘어간다. 칠을 아예 주지 않은 도형과 스크립트가 만드는 `<symbol>`도 보지 않는다.
- `korean-letter-spacing`·`heading-line-height`는 `var()` 값과 복합 선택자(`.card .t`, `.hero h1`)를 보지 않는다.
- `reveal-rules`의 첫 화면 판정은 `data-section`이 `hero`·`header`일 때만이고, `.swiper`의 조상에 붙은 `.reveal`은 보지 않는다.
- `serif-font`는 목록에 적은 이름과 `serif`만 안다. 이름을 모르는 세리프를 `serif` 없이 쓴 곳, `style` 속성과 SVG의 `font-family` 속성, 그림으로 된 로고의 글자는 보지 않는다.
- `tabpanel-empty`는 빈 자식(빈 `ul` 등)만 둔 패널을 보지 않는다.
- `form-consent`는 `<form>` 태그 밖의 입력과 레이블 글자를 보지 않는다.
- `tell-eyebrow`: `text-transform: uppercase` + 양수 자간 규칙만 본다. 대문자로 직접 쓴 영문(`NEW`), 대소문자 섞인 영문 라벨(`Best Seller`), 자간이 좁은 라벨, 한글 라벨은 잡지 못한다. 요소 수는 정적 마크업만 세므로 데이터 배열로 렌더한 라벨은 세지 않는다. 주어 선택자의 클래스·태그만 맞추므로 `.dark .eyebrow`처럼 조상 조건이 붙은 규칙은 그 조상 밖의 `.eyebrow`까지 센다.
- `tell-emoji`는 스크립트가 넣는 글자를 보지 않는다. 나머지 `ai-tells.md` 항목(레이아웃, 색, 카피)은 사람이 본다.
