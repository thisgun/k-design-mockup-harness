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

## 채점 기준 파일 형식

머리말은 `---` 줄 사이의 `key: value` 줄이다(YAML이 아니다. 값은 첫 `:` 뒤 전부이고, 양끝이 같은 따옴표면 벗긴다. `#`로 시작하는 줄과 빈 줄은 무시). 파일 이름(확장자 뺀 것)이 기준 id다. 시나리오 전용 기준이 공통 기준과 id가 같으면 전용 기준이 덮어쓴다(예: 어떤 시나리오만 `check-html`의 주의 허용치를 0으로).

공통 머리말: `type`(필수), `weight`(0보다 큰 수, 기본 1), `description`(한 줄).

| type | 머리말 | 통과 조건 |
|---|---|---|
| `tool` | `max_errors`, `max_warnings`(기본 0), `browser: true\|false`(기본 false) | `tools/check_html.py`의 오류 수 ≤ `max_errors`이고 주의 수 ≤ `max_warnings`. 미검증은 통과·실패에 넣지 않고 개수만 보고한다 |
| `regex` | `pattern`(파이썬 정규식, 대소문자 무시), `match: contains\|not_contains`, `target: visible_text\|file` | `contains`는 한 곳 이상 찾으면, `not_contains`는 한 곳도 없으면 통과 |
| `llm` | 없음 | 실행기가 판정하지 않는다. 본문(루브릭, PASS/FAIL 조건)을 판정 요청에 넣는다 |

- `visible_text`: `<script>`, `<style>`, `<template>`, 주석을 뺀 글자다(CSS의 `100%`가 걸리지 않게). 블록 요소 경계는 줄바꿈으로 나누고 인라인 요소(`b`, `span`, `a` 등)는 이어 붙인다. 그래서 `<li>치료 후</li><li>기간</li>`은 "후기"로 걸리지 않고 `<b>최</b>고`는 "최고"로 걸린다. `<title>`과 `<noscript>` 안 글자는 포함하고, 속성 값(`alt`, `placeholder`, `aria-label`)은 포함하지 않는다.
- `file`: 파일 원문 전체(마크업·스크립트 포함). 마크업 구조(예: `required` 체크박스)를 볼 때 쓴다.

## 실행

```
python evals/run_eval.py <시나리오id> <결과.html> [<결과2.html> ...] [--browser] [--json] [--judge-out <경로>]
```

- 파일 하나가 실행(run) 한 번이다. 같은 모델로 `runs`번 만든 결과를 한꺼번에 주면 기준마다 통과율이 나온다. 파일 수가 `runs`와 다르면 안내 한 줄을 출력한다(오류 아님).
- `--browser`: `browser: true`인 `tool` 기준에서 Playwright 브라우저 검사를 켠다. 주지 않으면 브라우저 항목 8개는 미검증으로 센다. 파일마다 약 20~30초, 인터넷 필요.
- `--json`: 첫 줄에 결과 JSON 한 줄(`summary`, `weighted_code_score`, `graders[]`의 `pass_rate`, `runs[].outcomes[]`의 `status`: `pass`/`fail`/`needs_judgment`), 마지막 줄에 요약.
- `--judge-out <경로>`: `llm` 기준의 판정 요청 프롬프트(시나리오 프롬프트, 기대 카드 경로 또는 업종 항목, HTML 절대 경로, 루브릭, 답할 JSON 형식)를 그 파일에 쓴다. 이 파일을 판정용 LLM이나 사람에게 준다. 결과물 경로가 들어가므로 `evals/results/`나 `_workspace/`처럼 저장소에 올리지 않는 곳에 둔다.

**출력과 종료 코드**
- 마지막 줄은 항상 `코드 판정 통과 N/M, 판정 필요 K`다. N/M은 코드 판정 기준(tool, regex) × 실행 쌍의 수, K는 llm 기준 × 실행 쌍의 수다.
- 종료 코드: 코드 판정 기준이 하나라도 실패하면 1, 아니면 0. 시나리오가 없음, 파일이 없음, 채점 기준 머리말 오류처럼 채점 자체를 못 하면 이유 한 줄과 함께 2.

출력 예(`p03-dental`, 세 번 실행, `판정 필요` 줄 일부 생략):
```
시나리오 p03-dental: 동네 치과 홈. 맞는 카드가 없을 때 ...
기대 카드: 없음 | 업종: 병원·의원·치과 | 채점 기준 7개(코드 판정 2, 판정 필요 5) | 브라우저 검사: 끔
── 실행 2: evals/results/model-a-p03-2.html
[실패] check-html(tool): 오류 1개(허용 0), 주의 2개(허용 2), 미검증 9개
    - [오류] hidden-rule: 전역 [hidden] { display: none !important; } 규칙이 없습니다.
[통과] no-medical-ad-terms(regex): 화면 글자에 해당 표현이 없습니다.
[판정 필요] first-screen(llm): 5초 테스트 — 첫 화면만 보고 업종과 방문자 행동 하나가 보이는가
── 채점 기준별 통과율
  check-html             tool  가중치 1  2/3 (67%)
  no-medical-ad-terms    regex 가중치 1  3/3 (100%)
  first-screen           llm   가중치 1  판정 필요 3
가중 점수(코드 판정 기준만): 83%
코드 판정 통과 5/6, 판정 필요 15
```

## 모델 비교 방법

1. 모델에 `.claude/`와 `references/`를 주고 `html-from-prompt` 스킬로 시나리오의 `prompt.md` 본문을 처리하게 한다. 시나리오의 `runs`(기본 3)번 새 대화에서 반복한다. 결과는 `evals/results/{모델}-{시나리오id}-{n}.html`로 저장한다.
2. 모델마다 코드 판정을 돌린다. 비교 표에는 같은 환경(인터넷, Playwright)에서 `--browser`로 돌린 결과를 쓴다.
   ```
   python evals/run_eval.py p03-dental evals/results/model-a-p03-dental-1.html evals/results/model-a-p03-dental-2.html evals/results/model-a-p03-dental-3.html --browser --json --judge-out evals/results/judge-model-a-p03.md
   ```
3. `--judge-out` 파일을 판정자(사람 또는 판정용 LLM)에게 주고 JSON 답을 받는다. 같은 판정자를 모든 모델에 쓴다. 결과를 만든 모델과 같은 모델에게 판정을 맡기면 자기 결과에 후할 수 있으므로 피한다.
4. 기준마다 통과율(코드 판정은 JSON의 `pass_rate`, llm 판정은 PASS 수 / 실행 수)을 모델별로 나란히 적는다. 한 번의 실행이 아니라 통과율을 보는 이유: 같은 프롬프트라도 결과가 매번 달라서, 한 번 통과는 우연일 수 있기 때문이다. 가중 점수는 `weight`로 가중 평균한 값이다(`weighted_code_score`는 코드 판정 기준만).
5. regex 기준이 실패하면 세부 목록의 앞뒤 문맥을 보고 오탐인지 확인한다(아래 한계).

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
- `llm` 기준은 판정 요청을 만들 뿐, 판정자의 JSON 답을 읽어 점수에 합치는 기능은 아직 없다. 통과율은 손으로 계산한다.
- `card-fit`의 "다르게 한 점을 밝혔는가"는 모델의 응답 텍스트가 있어야 판정할 수 있는데, 실행기는 HTML만 받는다. 응답 텍스트는 판정 요청에 직접 붙여 준다.
- `tools/check_html.py`의 판정이 바뀌면(항목 추가 등) 같은 결과의 주의·오류 수가 달라진다. 모델을 비교할 때는 같은 버전의 도구로 다시 돌린다.
