# evals — 시나리오 + 채점 기준

같은 프롬프트를 여러 LLM에 주고 나온 **단일 HTML 결과**를 같은 잣대로 비교한다. 평가는 "시나리오(프롬프트) + 채점 기준(grader)"으로 나뉘고, 코드로 판정할 수 있는 기준은 `run_eval.py`가 실행하며, 사람 눈이 필요한 기준은 판정 요청 프롬프트로 모은다.

```
evals/
├── README.md                        이 문서
├── prompts.md                       기존 프롬프트 표와 공통 점검 C1~C16 (시나리오로 옮기는 중)
├── common-graders/*.md              모든 시나리오에 적용하는 채점 기준
├── scenarios/<id>/prompt.md         시나리오 머리말 + 사용자 프롬프트 본문
├── scenarios/<id>/graders/*.md      시나리오 전용 채점 기준
├── run_eval.py                      채점 실행기(파이썬 표준 라이브러리 + tools/check_html.py)
├── judgments.py                     판정자 JSON 답 읽기·검사(run_eval.py --judgments)
├── tests/                           pytest 시험과 합성 픽스처
└── results/                         모델 결과물(저장소에 올리지 않음)
```

## 시나리오

| id | 프롬프트(기존 id) | 기대 카드 | 전용 채점 기준 |
|---|---|---|---|
| `p01-beauty-shop` | P1 | `own-beauty-home` | `footer-business-info`(regex), `shop-structure`(llm) |
| `p03-dental` | P3 | 없음 | `no-medical-ad-terms`(regex), `clinic-structure`(llm) |
| `p09-tax` | P9 | `own-tax-home` | `no-exaggeration`(regex), `consult-flow`(llm) |
| `p12-garden` | P12 | `own-garden-home` | `has-hours`·`has-fee`(regex), `hours-fee-near-top`(llm) |
| `p13-concert` | P13 | `own-event-concert-landing` | `consent-checkbox`(regex), `event-essentials`(llm) |
| `p16-fitness-landing` | P16 | 없음 | `no-fitness-ad-terms`·`no-mega-panel`·`faq-details`·`consent-checkbox`(regex), `fitness-landing-structure`(llm) |
| `p17-roastery-photos` | P17 | 없음 | `photo-match`·`photo-hero`(llm). 재료: `materials/img/`(사진 11장, 사진 목록) |

공통 채점 기준: `check-html`(tool), `first-screen`, `writing`, `ai-habits`, `card-fit`(모두 llm).

### `prompt.md` 형식
```
---
description: 한 줄 설명
tags: [병원, 홈, 카드없음]
runs: 3                     같은 프롬프트를 몇 번 돌릴지(기본 3)
expected_card: none         기대 패턴 카드 id(references/patterns/<id>.md), 없으면 none
industry: 병원·의원·치과     references/industries.md의 항목 이름
legacy_id: P3               prompts.md 표의 id(선택)
---
동네 치과 병원 홈페이지. 예약 버튼이 눈에 띄게.
```
본문은 모델에 그대로 줄 사용자 프롬프트다. 앞뒤 공백만 지운다.

### 재료 파일(`materials/`)
가게가 넘겨준 사진처럼 프롬프트가 파일을 가리키는 시나리오는 `scenarios/<id>/materials/`에 그 파일을 둔다. 실행할 때는 실행마다 폴더를 하나 만들고 `materials/` 안의 것을 그 폴더에 복사한 뒤(예: `materials/img/` → `<실행 폴더>/img/`), 모델에게 결과를 그 폴더의 `index.html`로 만들게 한다. 브라우저 검사와 판정자가 결과 옆의 파일을 읽기 때문이다. 실행기는 복사하지 않는다.

## 채점 기준 파일 형식

머리말은 `---` 줄 사이의 `key: value` 줄이다(YAML이 아니다. 값은 첫 `:` 뒤 전부이고, 양끝이 같은 따옴표면 벗긴다. `#`로 시작하는 줄과 빈 줄은 무시). 파일 이름(확장자 뺀 것)이 기준 id다. 시나리오 전용 기준이 공통 기준과 id가 같으면 전용 기준이 덮어쓴다(예: 어떤 시나리오만 `check-html`의 주의 허용치를 0으로).

공통 머리말: `type`(필수), `weight`(0보다 큰 수, 기본 1), `description`(한 줄).

| type | 머리말 | 통과 조건 |
|---|---|---|
| `tool` | `max_errors`, `max_warnings`(기본 0), `browser: true\|false`(기본 false) | `tools/check_html.py`의 오류 수 ≤ `max_errors`이고 주의 수 ≤ `max_warnings`. 미검증은 통과·실패에 넣지 않고 개수만 보고한다 |
| `regex` | `pattern`(파이썬 정규식, 대소문자 무시), `match: contains\|not_contains`, `target: visible_text\|file` | `contains`는 한 곳 이상 찾으면, `not_contains`는 한 곳도 없으면 통과 |
| `llm` | 없음 | 실행기가 판정하지 않는다. 본문(루브릭, PASS/FAIL 조건)을 판정 요청에 넣고, `--judgments`로 판정자의 답을 받으면 그 PASS/FAIL을 쓴다 |

- `visible_text`: `<script>`, `<style>`, `<template>`, 주석을 뺀 글자다(CSS의 `100%`가 걸리지 않게). 블록 요소 경계는 줄바꿈으로 나누고 인라인 요소(`b`, `span`, `a` 등)는 이어 붙인다. 그래서 `<li>치료 후</li><li>기간</li>`은 "후기"로 걸리지 않고 `<b>최</b>고`는 "최고"로 걸린다. `<title>`과 `<noscript>` 안 글자는 포함하고, 속성 값(`alt`, `placeholder`, `aria-label`)은 포함하지 않는다.
- `file`: 파일 원문 전체(마크업·스크립트 포함). 마크업 구조(예: `required` 체크박스)를 볼 때 쓴다.

## 실행

```
python evals/run_eval.py <시나리오id> <결과.html> [<결과2.html> ...] [--browser] [--json] [--judge-out <경로>] [--judgments <판정.json>]
```

- 파일 하나가 실행(run) 한 번이다. 같은 모델로 `runs`번 만든 결과를 한꺼번에 주면 기준마다 통과율이 나온다. 파일 수가 `runs`와 다르면 안내 한 줄을 출력한다(오류 아님).
- `--browser`: `browser: true`인 `tool` 기준에서 Playwright 브라우저 검사를 켠다. 주지 않으면 브라우저 항목 8개는 미검증으로 센다. 파일마다 약 20~30초, 인터넷 필요.
- `--json`: 첫 줄에 결과 JSON 한 줄, 마지막 줄에 요약. 주요 키: `summary`(`code_passed`, `code_total`, `llm_passed`, `llm_total`, `needs_judgment`), `weighted_code_score`(코드 판정 기준만), `weighted_score`(판정이 난 모든 기준), `judgments`(판정 파일 경로 또는 `null`), `graders[]`(`passed`, `judged`, `pass_rate`, `needs_judgment`), `runs[].outcomes[]`의 `status`(`pass`/`fail`/`needs_judgment`).
- `--judge-out <경로>`: `llm` 기준의 판정 요청 프롬프트(시나리오 프롬프트, 기대 카드 경로 또는 업종 항목, HTML 절대 경로, 루브릭, 답할 JSON 형식)를 그 파일에 쓴다. 이 파일을 판정용 LLM이나 사람에게 준다. 결과물 경로가 들어가므로 `evals/results/`나 `_workspace/`처럼 저장소에 올리지 않는 곳에 둔다.
- `--judgments <판정.json>`: 판정자가 `--judge-out`의 「답 형식」대로 돌려준 JSON을 읽어, 답이 있는 `llm` 기준 × 실행의 "판정 필요"를 통과/실패로 바꾸고 통과율·가중 점수에 합친다. 파일은 `--judge-out` 때와 **같은 순서**로 준다.

**판정 파일 형식** (`--judge-out`이 요청하는 형식 그대로)
```json
{"scenario": "p03-dental", "results": [
  {"run": 1, "file": "C:/…/model-a-p03-dental-1.html", "grader": "first-screen", "verdict": "PASS", "reason": "…"}
]}
```
- 필수: `results` 목록, 각 항목의 `run`(1 이상 정수, 받은 파일 수 이하), `grader`(이 시나리오의 `llm` 기준 id), `verdict`(`PASS`/`FAIL`, 대소문자 무시).
- 선택: `scenario`(있으면 채점할 시나리오와 같아야 함), `reason`(출력에 `판정자: …`로 나옴), `file`(있으면 파일 이름이 그 실행의 파일 이름과 같아야 함. 폴더는 보지 않는다. 다른 컴퓨터에서 판정했을 수 있어서).
- 답 전체를 ```` ```json ```` 울타리로 감싼 것도 받는다.
- 판정 파일에 없는 기준 × 실행은 계속 "판정 필요"다(일부만 판정해도 된다).
- 이런 경우는 한 줄 오류와 함께 종료 코드 2: 파일이 없음, 올바른 JSON이 아님, 필수 키가 없거나 형식이 틀림, 모르는 기준 id, 코드 판정(tool·regex) 기준 id, 받은 파일 수를 넘는 실행 번호, 같은 실행·기준이 두 번, 시나리오·파일 이름이 다름.

**출력과 종료 코드**
- 마지막 줄은 항상 `코드 판정 통과 N/M, LLM 판정 통과 K/L, 판정 필요 R`이다. 모두 기준 × 실행 쌍의 수다. N/M은 코드 판정 기준(tool, regex), K/L은 판정 파일로 답을 받은 llm 기준, R은 아직 답이 없는 llm 기준이다. `--judgments`가 없으면 `LLM 판정 통과 0/0`이다.
- 기준별 통과율은 판정이 난 실행만으로 낸다(llm 기준을 3번 중 2번만 판정했으면 분모는 2이고 "판정 필요 1"을 같이 적는다).
- 가중 점수는 두 줄이다. `코드 판정 기준만`은 판정 파일과 상관없이 같은 값이고, `전체, 판정이 난 기준`은 llm 판정까지 넣은 값이다. 판정이 하나도 없는 기준은 두 점수 모두에서 빠진다.
- 종료 코드: 코드 판정 기준이 하나라도 실패하면 1, 아니면 0. **llm 판정의 FAIL은 종료 코드에 넣지 않는다**(종료 코드는 자동 검사의 관문으로 쓰고, 판정 파일은 사람이 따로 주는 입력이라서). 시나리오가 없음, 파일이 없음, 채점 기준 머리말 오류, 판정 파일 오류처럼 채점 자체를 못 하면 이유 한 줄과 함께 2.

출력 예(`p03-dental`, 합성 HTML 세 번, 합성 판정 파일로 실행 3의 `card-fit`만 비워 둠, 실행 1·3 줄 생략):
```
시나리오 p03-dental: 동네 치과 홈. 맞는 카드가 없을 때 ...
기대 카드: 없음 | 업종: 병원·의원·치과 | 채점 기준 7개(코드 판정 2, LLM 판정 5) | 브라우저 검사: 끔
LLM 판정 파일: evals/results/judged-model-a-p03.json
── 실행 2: evals/results/model-a-p03-dental-2.html
[실패] ai-habits(llm): 판정자: 합성 판정(ai-habits, 실행 2)
[통과] card-fit(llm): 판정자: 합성 판정(card-fit, 실행 2)
[통과] check-html(tool): 오류 0개(허용 0), 주의 0개(허용 2), 미검증 11개
[통과] first-screen(llm): 판정자: 합성 판정(first-screen, 실행 2)
[통과] writing(llm): 판정자: 합성 판정(writing, 실행 2)
[실패] clinic-structure(llm): 판정자: 합성 판정(clinic-structure, 실행 2)
[통과] no-medical-ad-terms(regex): 화면 글자에 해당 표현이 없습니다.
── 채점 기준별 통과율
  ai-habits              llm   가중치 1  2/3 (67%)
  card-fit               llm   가중치 1  2/2 (100%), 판정 필요 1
  check-html             tool  가중치 1  3/3 (100%)
  first-screen           llm   가중치 1  3/3 (100%)
  writing                llm   가중치 1  3/3 (100%)
  clinic-structure       llm   가중치 1  1/3 (33%)
  no-medical-ad-terms    regex 가중치 1  3/3 (100%)
가중 점수(코드 판정 기준만): 100%
가중 점수(전체, 판정이 난 기준): 86% (판정 필요 1건은 빠짐)
코드 판정 통과 6/6, LLM 판정 통과 11/14, 판정 필요 1
```
코드 판정이 실패하면 그 줄 아래에 `- [오류] hidden-rule: …`처럼 세부 목록이 붙는다.

## 모델 비교 방법

**준비**
- 시나리오: `p01-beauty-shop`(쇼핑몰), `p03-dental`(치과), `p09-tax`(세무), `p12-garden`(식물원), `p13-concert`(음악회), `p16-fitness-landing`(운동 시설 랜딩), `p17-roastery-photos`(사진을 받은 원두 가게). 프롬프트는 `evals/scenarios/<id>/prompt.md`에 있다.
- Claude Code가 아닌 도구에서 시험하려면 먼저 하네스를 내보낸다. `--dry-run`으로 확인한 뒤 실행한다. 스킬 4개와 `references/`, `tools/`, `evals/`가 복사되고 경로가 바뀐다. 서브에이전트가 없는 도구에서는 `html-from-prompt`만 쓴다. 자세한 옵션과 한계는 `tools/EXPORT.md`를 본다.
  ```
  python tools/export_skills.py <빈 작업 폴더> --dry-run
  python tools/export_skills.py <빈 작업 폴더>
  ```
- 도구별 스킬 폴더 규칙(`.agents/skills/` 등)은 저자가 직접 확인하지 못했다. 쓰는 도구의 문서로 확인한다.
- **가장 빠른 시작**: 모델 하나에 `p03-dental`을 3번 돌려 아래 2단계까지만 해도, 오류·주의 수를 「모델 비교 기록」의 Opus 행과 바로 비교할 수 있다.

**절차**

1. 모델에 `.claude/`와 `references/`를 주고 `html-from-prompt` 스킬로 시나리오의 `prompt.md` 본문을 처리하게 한다. 시나리오의 `runs`(기본 3)번 새 대화에서 반복한다. 결과는 `evals/results/{모델}-{시나리오id}-{n}.html`로 저장한다.
2. 모델마다 코드 판정을 돌린다. 비교 표에는 같은 환경(인터넷, Playwright)에서 `--browser`로 돌린 결과를 쓴다.
   ```
   python evals/run_eval.py p03-dental evals/results/model-a-p03-dental-1.html evals/results/model-a-p03-dental-2.html evals/results/model-a-p03-dental-3.html --browser --json --judge-out evals/results/judge-model-a-p03.md
   ```
3. `--judge-out` 파일을 판정자(사람 또는 판정용 LLM)에게 주고 JSON 답을 받아 `evals/results/judged-{모델}-{시나리오id}.json`으로 저장한다. 같은 판정자를 모든 모델에 쓴다. 결과를 만든 모델과 같은 모델에게 판정을 맡기면 자기 결과에 후할 수 있으므로 피한다. 부득이 같은 모델이 판정했으면 판정 파일 이름에 `-self`를 붙이고(`judged-{모델}-{시나리오id}-self.json`), 비교 기록에 「판정: 같은 모델」로 적어 다른 모델의 판정과 나란히 놓지 않는다.
4. 같은 파일 목록(같은 순서)에 `--judgments evals/results/judged-{모델}-{시나리오id}.json`을 붙여 다시 돌린다. 코드 판정과 llm 판정이 한 표로 나온다.
5. 기준마다 통과율(JSON의 `graders[].pass_rate`)을 모델별로 나란히 적는다. 한 번의 실행이 아니라 통과율을 보는 이유: 같은 프롬프트라도 결과가 매번 달라서, 한 번 통과는 우연일 수 있기 때문이다. 가중 점수는 `weight`로 가중 평균한 값이다(`weighted_code_score`는 코드 판정 기준만, `weighted_score`는 llm 판정까지).
6. regex 기준이 실패하면 세부 목록의 앞뒤 문맥을 보고 오탐인지 확인한다(아래 한계).
7. 아래 「모델 비교 기록」 표에 한 줄을 더한다.

**주의**
- 모든 모델에 **같은 버전의 검사 도구**를 쓴다. 중간에 `tools/`가 바뀌면 이전 결과물도 새 도구로 다시 돌린다.
- `--judgments`에 주는 파일 목록은 `--judge-out` 때와 **같은 순서**여야 한다. 판정 파일의 `file`은 파일 이름만 대조한다.
- 판정 JSON의 PASS/FAIL은 질을 검사하지 않고 그대로 합쳐진다. `reason`을 한두 개 직접 읽어 판정자가 루브릭을 제대로 적용했는지 확인한다.
- 같은 시나리오를 모델당 3번 돌린다. 한 번의 결과는 우연일 수 있다.

## 모델 비교 기록

모델마다 시나리오 하나를 처리한 비용과 결과를 한 줄씩 적는다. 위 「모델 비교 방법」의 채점 결과를 요약해 옮기는 곳이다.

**기록 방법**
- **시작·끝 시각을 적는다.** 모델에 프롬프트를 보낸 시각과 HTML 파일이 저장된(모델이 끝났다고 답한) 시각을 적고, 그 차이를 분 단위로 「걸린 시간」에 쓴다. 기다리는 동안 사람이 개입했으면 비고에 적는다.
- **토큰과 도구 호출 수**는 에이전트 실행 기록(세션 요약)에 나온 값을 그대로 쓴다. 입력·출력을 합친 총 토큰이다. 값을 얻을 수 없는 환경이면 "기록 없음"으로 둔다(추정해 채우지 않는다).
- **같은 버전의 검사 도구를 쓴다.** 「도구 판정」 칸은 `tools/check_html.py`(그리고 `run_eval.py`)의 같은 버전으로 낸 값끼리만 비교한다. 도구의 검사 항목이 바뀌면 이전 행의 오류·주의 수가 달라질 수 있으므로, 비교하기 전에 이전 결과물도 새 도구로 다시 돌리고 비고에 도구를 바꾼 날을 적는다.
- **조건을 비고에 적는다**: 하네스 절차(예: `html-from-prompt`), 브라우저 MCP 사용 여부, `--browser` 사용 여부, 실행 횟수(권장 `runs`번 중 몇 번).
- 「LLM 판정 통과율」은 `--judgments`를 붙여 돌린 마지막 줄의 `LLM 판정 통과 K/L`을 적는다. 판정 전이면 "판정 전".
- 측정하지 않은 칸은 비우지 말고 "측정 전"이라고 적는다.

| 모델 | 시나리오 | 걸린 시간 | 토큰 | 도구 호출 수 | 도구 판정 오류/주의/미검증 | LLM 판정 통과율 | 비고 |
|---|---|---|---|---|---|---|---|
| Claude Opus (에이전트) | `p03-dental` (치과) | 12분 | 약 21만 | 23회 | 0 / 0 / 기록 없음 | 판정 전 | `html-from-prompt` 절차, 브라우저 MCP 없음, 1회 실행 |
| Claude Opus (에이전트) | `p01-beauty-shop` (쇼핑몰) | 21분 | 약 27만 | 27회 | 0 / 0 / 기록 없음 | 판정 전 | `html-from-prompt` 절차, 브라우저 MCP 없음, 1회 실행 |
| Claude Opus (에이전트) | `p09-tax` (세무) | 22분 | 약 28만 | 62회 | 0 / 3 / 기록 없음 | 판정 전 | `html-from-prompt` 절차, 브라우저 MCP 없음, 1회 실행. 주의 3개: 작은 글자, 스킵 링크, 한글 이탤릭. 그 뒤 검사 도구가 바뀌어 지금 도구로 다시 돌리면 주의 수가 달라질 수 있다 |
| Claude Opus (에이전트), **하네스 없음** | `p03-dental` (치과) | 3분 | 약 11만 | 3회 | 8 / 4 / 1 | 판정 전 | 기준 실행: 스킬·참고 문서·검사 도구 없이 프롬프트만. `--browser` 켬, 1회 실행. 금지 표현 기준도 실패("후기" 3곳). 오류 다수는 하네스 고유 규칙(`data-section`, Swiper, 색 토큰, 다크 토글)을 모르는 데서 나와 품질 차이로 읽으면 안 된다. 같은 날 같은 도구로 하네스 결과(위 치과 행의 결과물)를 다시 돌리면 0 / 1 / 1 |
| Claude Opus (에이전트), 문서 정리 뒤 | `p03-dental` (치과) | 10분 | 약 20만 | 30회 | 0 / 0 / 1 | 판정 전 | 2026-12-11 문서 정리(읽는 문서 줄이기, 단일 파일 점검 절차) 뒤 `html-from-prompt` 절차, 브라우저 MCP 없음, `--browser` 켬, 1회 실행. 정리 전 같은 시나리오는 12분·약 21만. 1회씩이라 차이는 오차 범위일 수 있다. 결과물이 정확히 1,500줄(주의 한도)이다 |
| Claude Opus (에이전트), 분량 안내 변경 뒤 | `p03-dental` (치과) | 9분 | 약 19만 | 26회 | 0 / 0 / 1 | 판정 전 | 분량 안내를 "보통 900~1,200줄, 1,500줄은 상한"으로 바꾼 뒤. `html-from-prompt` 절차, 브라우저 MCP 없음, `--browser` 켬(8항목 통과), 1회 실행. 결과물 1,228줄(직전 1,500줄). 시간 차이는 1회씩이라 오차 범위일 수 있다 |
| Claude Opus (에이전트), 구조 판단 기준과 찌그러진 글 검사 추가 뒤 | `p03-dental` (치과) | 9분 | 약 20만 | 29회 | 0 / 0 / 1 | 판정 전 | 1,325줄. 히어로를 슬라이드에서 고정형으로 바꿔 오늘 진료 안내가 첫 화면에 보임(새 「구조를 고를 때」 절이 바꾼 유일한 곳), 진료시간은 표, 스크롤 연출은 한 번만 재생. 1440 전체 화면을 눈으로 보고 깨진 곳 없음을 확인. 직전 결과(1,228줄)는 통과로 기록됐지만 카드 하나가 좁은 칸에 찌그러져 있었고 새 검사로는 오류 1개가 됨 |
| Claude Opus (에이전트), 구조 판단 기준과 찌그러진 글 검사 추가 뒤 | `p01-beauty-shop` (쇼핑몰) | 14분 | 약 23만 | 27회 | 0 / 0 / 1 | 판정 전 | 1,416줄. 히어로 슬라이드 3장 유지(새 「구조를 고를 때」 절이 바꾼 곳 없음. 카드가 구조를 이름으로 정했기 때문), 스크롤 연출은 다시 재생. 만든 시점의 검사(9항목)는 통과했지만, 1920 전체 화면을 눈으로 보니 특가 카드 세 장에서 수량 막대가 담기 버튼을 15px 덮고 있었음. 그 뒤 추가한 겹침 검사로는 오류 1개 |
| Claude Opus (에이전트), 여러 파일 검사 추가 뒤 | `p01-beauty-shop` (쇼핑몰) | 16분 | 약 23만 | 35회 | 0 / 0 / 1 | 5/5 | 2026-12-22. `html-from-prompt` 절차, 브라우저 MCP 없음, `--browser` 켬, 1회 실행. 에이전트 4개를 동시에 돌려 시간은 참고값이다. 판정은 만든 모델과 다른 Claude 모델이 했다 |
| Claude Opus (에이전트), 여러 파일 검사 추가 뒤 | `p03-dental` (치과) | 13분 | 약 22만 | 31회 | 0 / 0 / 1 | 5/5 | 2026-12-22. `html-from-prompt` 절차, 브라우저 MCP 없음, `--browser` 켬, 1회 실행. 에이전트 4개를 동시에 돌려 시간은 참고값이다. 판정은 만든 모델과 다른 Claude 모델이 했다 |
| Claude Opus (에이전트), 여러 파일 검사 추가 뒤 | `p17-roastery-photos` (원두 가게) | 21분 | 약 28만 | 38회 | 0 / 0 / 1 | 5/6 | 2026-12-22. `html-from-prompt` 절차, 브라우저 MCP 없음, `--browser` 켬, 1회 실행. 에이전트 4개를 동시에 돌려 시간은 참고값이다. 판정은 만든 모델과 다른 Claude 모델이 했다. 실패는 `photo-match`: 본문은 맞지만 장바구니에서 원두 8종이 종류별 사진 3장을 나눠 썼다. `references/photos.md`의 두 줄이 서로 어긋나 있던 탓이라 그 뒤 고쳤다(고친 문서로는 아직 다시 돌리지 않음) |
| (다른 모델 1) | 측정 전 | 측정 전 | 측정 전 | 측정 전 | 측정 전 | 측정 전 | |
| (다른 모델 2) | 측정 전 | 측정 전 | 측정 전 | 측정 전 | 측정 전 | 측정 전 | |

**이 표의 한계**
- 지금은 **Claude 계열 한 종류(Opus)의 기록뿐**이다. 다른 모델 행이 채워지기 전까지 이 표는 모델 비교가 아니라 한 모델의 기준값이다. "어느 모델이 낫다"는 결론을 이 표에서 내지 않는다.
- 시나리오마다 1회 실행 값이라 같은 모델로 다시 돌리면 시간·토큰·도구 호출 수가 크게 달라질 수 있다. 시나리오의 `runs`(3회)를 채우기 전에는 경향으로만 본다.
- 걸린 시간은 네트워크·API 지연과 기계 성능에 좌우된다. 같은 환경에서 잰 값끼리만 비교한다.
- 첫 세 행은 브라우저 MCP 없이 만든 결과라, 모델이 화면을 직접 보고 고치는 단계가 없었다. 도구 판정에서 브라우저 검사(`--browser`)를 켰는지와 미검증 수는 기록되지 않았다. LLM 판정은 2026-12-22에 돌린 세 행만 했다.

## 새 시나리오·채점 기준 추가

- 시나리오: `scenarios/<id>/prompt.md`를 만들고(id는 영문 소문자·숫자·`-`), 필요하면 `graders/`에 전용 기준을 둔다. `tests/test_run_eval.py`의 `SCENARIO_IDS`에 id를 더하면 머리말과 기대 카드 파일의 존재를 시험한다.
- regex 기준의 금지 낱말은 업종 일반 표현(후기, 최고 등)만 쓴다. 실제 상표·사이트 이름은 저장소에 적지 않고 `tools/check_html.py --forbid-file`(저장소 밖 목록)로 검사한다.
- 루브릭(llm)은 PASS와 FAIL 조건을 번호로 적고, 판정 이유에 무엇을 적을지 정한다. 근거 문서(`references/…`) 위치를 적는다.

## 시험

```
python -m pytest evals/tests -p no:cacheprovider -q
```
픽스처는 합성이다(`tests/fixtures/good.html`은 `tools/tests/fixtures/good.html`의 사본). `evals/results/*`는 시험에 쓰지 않는다. 브라우저 검사는 가짜 함수로 바꿔 시험하므로 Playwright와 인터넷이 없어도 돈다.

## 한계

- **regex는 낱말만 본다.** "치료 후기는 싣지 않습니다"처럼 금지 사실을 알리는 문장도 실패로 나오고, 반대로 낱말을 바꿔 쓴 과장("손꼽히는", "가장 앞선")은 잡지 못한다. 세부 목록의 문맥을 사람이 확인한다.
- `visible_text`는 정적 마크업 기준이다. 스크립트가 실행 중 넣는 글자(JS 데이터 배열로 렌더한 카드 등)는 보지 않고, `hidden`·`display: none`으로 숨긴 글자는 포함한다. 스크립트가 만드는 문구까지 보려면 `target: file`을 쓴다(대신 스크립트 주석도 걸린다).
- `tool` 기준의 금지 단어 검사(`--forbid-file`)는 실행기가 넘기지 않으므로 항상 미검증 1개로 남는다. 상표 검사는 `tools/check_html.py --forbid-file`로 따로 돌린다.
- `llm` 기준의 판정은 실행기가 하지 않는다. `--judgments`는 판정자가 준 PASS/FAIL을 그대로 합칠 뿐이라, 판정의 질(판정자가 루브릭을 제대로 적용했는지, `reason`이 화면과 맞는지)은 검사하지 않는다. 판정 파일의 `file`도 파일 이름만 맞춰 보므로, 이름이 같은 다른 파일을 판정했으면 잡지 못한다.
- `card-fit`의 "다르게 한 점을 밝혔는가"는 모델의 응답 텍스트가 있어야 판정할 수 있는데, 실행기는 HTML만 받는다. 응답 텍스트는 판정 요청에 직접 붙여 준다.
- `tools/check_html.py`의 판정이 바뀌면(항목 추가 등) 같은 결과의 주의·오류 수가 달라진다. 모델을 비교할 때는 같은 버전의 도구로 다시 돌린다.

## 다른 모델 결과 재채점 (2026-12-11)

다른 코딩 에이전트 도구로 만든 결과 18개를 지금의 검사 도구(`--browser`, 브라우저 10항목)로 다시 채점했다. 결과물은 저장소에 올리지 않는다(`evals/results/`).

| 모델 (도구) | 결과 수 | 업종 | 오류 0인 결과 | 주의가 있는 결과 | 줄 수 | 걸린 시간(기록이 있는 것) |
| --- | --- | --- | --- | --- | --- | --- |
| 다른 모델 A (다른 에이전트 도구) | 10 | 치과 3, 쇼핑몰 3, 교회 1, 기업 1, 세무 1, 서비스 1 | 10 / 10 | 1 (세무, 1,950줄로 분량 주의) | 1,313~1,950 | 12~35분 (8건) |
| 다른 모델 B (다른 에이전트 도구) | 8 | 치과 3, 쇼핑몰 3, 교회 1, 교육 1 | 8 / 8 | 1 (치과 1번, 1,532줄로 분량 주의) | 770~1,532 | 15~57분 (8건) |

읽을 때 주의할 점:
- 모델과 도구의 이름은 이 문서에 적지 않는다. 어느 것이 A이고 B인지는 저장소에 올리지 않는 `_workspace/other-models-regrade.md`에 있다.
- 이 결과들은 「구조를 고를 때」 절, 찌그러진 글·겹침 검사, 분량 안내 변경을 넣기 **전**의 하네스로 만든 것이다. 같은 날 뒤에 만든 Claude 결과와 조건이 같지 않다.
- 업종과 요청 문구가 평가 시나리오(`p01`, `p03`, `p09` 등)와 다른 것이 섞여 있다. 파일 이름의 `p03`은 시나리오 번호가 아니다. 그래서 시나리오별 채점(`run_eval.py`)은 하지 않았고 검사 도구의 결과만 적는다.
- 검사 도구의 오류 0은 "도구가 보는 항목에 걸리지 않았다"는 뜻이다. 화면을 눈으로 본 것은 한 건의 일부뿐이다. 같은 날 Claude 결과 두 건은 오류 0이었지만 눈으로 보니 깨진 곳이 있었다.
- 재채점 중에 새 겹침 검사의 오탐을 하나 찾아 고쳤다. 스크롤 등장 연출의 이동을 끈 직후에 전환이 끝나기 전의 위치를 재서, 겹치지 않은 탭 줄과 상품 격자를 겹침으로 냈다. 재기 전에 전환과 애니메이션도 끄도록 바꿨다.
- 토큰 수는 도구마다 세는 방식이 달라(캐시 읽기 포함 여부 등) 비교하지 않는다.
