# 다른 코딩 에이전트 도구로 내보내기

이 하네스를 Claude Code가 아닌 다른 코딩 에이전트 도구에서도 쓰게 하는 방법이다. 목적은 **같은 프롬프트로 다른 LLM이 만든 시안을 같은 잣대로 비교**하는 것이다.

## 왜 내보내기 도구가 필요한가

스킬 문서들은 서로를 **저장소 루트 기준 경로**로 가리킨다. 예를 들어 `html-from-prompt` 본문에는 "`.claude/skills/html-mockup-build/SKILL.md`를 따른다"라고 적혀 있고, 그 밖에 `references/...`, `tools/check_html.py`, `evals/...`도 루트 기준으로 적혀 있다.

- 스킬 폴더만 다른 도구의 규칙(예: `.agents/skills/`)으로 옮기면 `.claude/skills/...` 경로가 없는 파일을 가리키게 된다.
- 스킬만 옮기고 `references/`, `tools/`, `evals/`를 옮기지 않으면 패턴 카드와 검사 도구를 찾지 못한다.
- 에이전트 정의(`.claude/agents/`)와 `mockup-orchestrator`는 Claude Code의 서브에이전트와 `SendMessage`를 전제로 한다. 이 기능이 없는 도구에서는 **`html-from-prompt` 진입 스킬만 의미가 있다**. 이 스킬은 서브에이전트 없이 혼자 동작하도록 쓰였다.

`tools/export_skills.py`는 이 세 가지를 한 번에 처리한다.

## 사용법

```
python tools/export_skills.py <대상 폴더> [--layout agents|claude] [--dry-run] [--force] [--include-orchestrator]
```

| 옵션 | 뜻 |
| --- | --- |
| `<대상 폴더>` | 시안을 만들 프로젝트 폴더. 없으면 만든다 |
| `--layout agents` (기본) | 스킬을 `<대상>/.agents/skills/<이름>/`에 둔다 |
| `--layout claude` | 스킬을 `<대상>/.claude/skills/<이름>/`에 둔다(다른 Claude Code 프로젝트로 옮길 때) |
| `--dry-run` | 파일을 쓰지 않고 할 일 목록, 남은 `.claude/` 참조 경고, 요약만 출력한다 |
| `--force` | 대상에 이미 있는 파일을 덮어쓴다. `AGENTS.md`는 `--force`여도 덮어쓰지 않는다 |
| `--include-orchestrator` | Claude 전용 `mockup-orchestrator`도 내보낸다. `--layout claude`와 함께 주면 `.claude/agents/`의 에이전트 정의도 복사한다 |

**하는 일**
1. 이식 가능한 스킬 4개(`html-from-prompt`, `html-mockup-build`, `design-qa`, `design-recon`)를 대상 레이아웃으로 복사한다. 본문의 `.claude/skills/`를 대상 스킬 경로(예: `.agents/skills/`)로 바꿔 쓴다. 머리말(`---` 사이의 `name`, `description`)은 그대로 둔다. 줄바꿈 형식(LF/CRLF)도 그대로 둔다.
2. 스킬이 의존하는 폴더를 대상 루트에 복사한다. 이 폴더 안의 `.md` 파일에도 같은 경로 재작성을 한다(`.py` 등 다른 파일은 바꾸지 않는다).
   - `references/`: `raw/`, `local.md` 제외(올리지 않는 원본·로컬 대응표)
   - `tools/`: `tests/`, `__pycache__` 제외. 이 도구 자신(`export_skills.py`, `EXPORT.md`)도 제외(원본 하네스 관리용이라 대상에는 필요 없다)
   - `evals/`: `results/` 제외(실행 결과)
   - `HARNESS-LICENSE`: 이 하네스의 MIT 라이선스 글. 대상 프로젝트의 `LICENSE`는 건드리지 않는다. MIT는 복사본에 이 글을 함께 두라고 하므로 지우지 않는다
3. 대상에 이미 있는 파일은 `--force` 없이 덮어쓰지 않고 건너뛴 목록을 출력한다.
4. 대상 루트에 `AGENTS.md`가 없을 때만 짧은 안내 파일을 만든다(진입 스킬 경로, 참고 문서 경로, 검사 도구 사용법). 이미 있으면 그대로 두고, 진입 스킬 경로를 직접 추가하라고 안내한다.
5. 마지막 줄에 요약을 출력한다: `복사 N개, 건너뜀 N개, 경로 재작성 N곳, 경고 N줄 (대상: ...)`.
6. `--layout agents`에서는 재작성 뒤에도 `.claude/`가 남은 줄을 `[경고]`로 보여 준다. Claude 전용 문서나 폴더를 가리키는 곳이므로 대상 도구에서 그 문장이 맞는지 사람이 판단한다.

오류(대상이 파일임, 대상이 원본 하네스 자체임, 원본에 스킬이 없음, 쓰기 실패)는 한 줄 메시지와 종료 코드 2로 끝난다. 원본 스킬이 없으면 아무것도 쓰기 전에 멈춘다.

**예시**

```
# 먼저 미리보기
python tools/export_skills.py ../compare-a --dry-run

# 실제 내보내기
python tools/export_skills.py ../compare-a

# 다시 내보내며 하네스 갱신분으로 덮어쓰기
python tools/export_skills.py ../compare-a --force
```

출력 예(실제 내보내기, 경로 줄임):
```
[경고] 재작성 뒤에도 `.claude/` 참조가 남았습니다(Claude 전용 문서·폴더를 가리키는 곳):
  .agents/skills/design-qa/SKILL.md:42: …`index.html`, `assets/`, `.claude/`, `CLAUDE.md`, `README.md`에서 찾는다…
  tools/check_html.py:7: …판정 기준: .claude/skills/html-from-prompt/SKILL.md, …
  evals/prompts.md:6: …1. 모델에 `.claude/` 폴더와 `references/`를 주고 …
AGENTS.md를 만들었습니다.
복사 60개, 건너뜀 0개, 경로 재작성 5곳, 경고 3줄 (대상: ../compare-a)
```
파일 수와 경고 줄은 하네스가 바뀌면 달라진다. 위 세 경고는 내보낸 결과를 쓰는 데 지장이 없다: `design-qa` 42행은 흔적 검사 대상 폴더 목록이고, `check_html.py` 7행은 문서 주석이며, `evals/prompts.md` 6행은 Claude Code 기준 사용법 설명이다.

## 다른 도구에서 쓰는 방법

**스킬 폴더를 읽는 도구**: 그 도구가 정한 폴더 규칙에 맞는 `--layout`으로 내보낸다. 도구가 스킬의 머리말 `description`을 보고 스킬을 고르므로 "뷰티 쇼핑몰 메인 페이지 만들어줘"처럼 요청하면 `html-from-prompt`가 선택되어야 한다. 선택되지 않으면 아래 방법으로 직접 지정한다.

**스킬 폴더를 읽지 않는 도구**: 경로를 프롬프트에 직접 적는다.
```
.agents/skills/html-from-prompt/SKILL.md를 읽고 그대로 따라 이 요청을 처리하라.
요청: <시안 프롬프트>
```
대상 루트의 `AGENTS.md`를 자동으로 읽는 도구라면 이 지시가 이미 들어 있다.

어느 경우든 작업 폴더는 **대상 프로젝트 루트**여야 한다. 스킬 본문의 `references/...`, `tools/...`가 루트 기준 경로이기 때문이다.

## 모델 비교 절차

1. 모델마다 별도 대상 폴더에 내보낸다(서로의 결과가 섞이지 않게).
2. `evals/`의 시나리오 프롬프트를 그대로 준다. 시나리오가 폴더로 나뉘어 있으면 `evals/scenarios/<id>/prompt.md`의 머리말 아래 본문이 프롬프트이고, 표로 된 목록은 `evals/prompts.md`에 있다. 문구를 고치지 않아야 비교가 된다.
3. 결과 HTML을 `evals/results/{모델}-{프롬프트id}.html`로 저장한다(이 폴더는 저장소에 올리지 않는다).
4. 자동 검사를 같은 환경에서 돌린다.
   ```
   python tools/check_html.py evals/results/{모델}-{프롬프트id}.html --browser
   ```
   마지막 줄 `오류 N개, 주의 N개, 미검증 N개`가 기본 점수다. 레퍼런스 상표 목록이 있으면 `--forbid-file <저장소 밖 경로>`도 준다.
5. 자동 검사가 보지 못하는 항목(글자 대비, 실제 드래그·터치, 메가메뉴 키보드, 프롬프트별 추가 점검)은 `evals/prompts.md`의 공통 점검대로 사람이 확인한다.

## 한계

- **서브에이전트가 없는 도구에서는 분석·검수 루프(`mockup-orchestrator`)를 쓸 수 없다.** 레퍼런스 측정(`design-recon`), 제작, 시각 검수(`design-qa`)를 에이전트끼리 주고받는 수정 루프가 없으므로 `html-from-prompt`로 **한 번 생성**하는 것만 된다. `design-qa`, `design-recon` 스킬은 사람이 따로 요청할 때 체크리스트·절차로 쓸 수 있을 뿐이다. 비교는 "한 번 생성 + 자동 검사" 결과끼리 해야 공정하다.
- `--include-orchestrator`로 내보내도 대상 도구에 서브에이전트와 메시지 기능이 없으면 동작하지 않는다. `.agents` 레이아웃에서는 에이전트 정의를 복사하지 않는다.
- **브라우저 검사는 Playwright가 있어야 한다.** 없으면 `check_html.py --browser`가 브라우저 항목을 미검증으로 세고, Swiper를 CDN에서 받으므로 인터넷도 필요하다. 생성 과정에서 브라우저로 확인하는 단계(375, 1024, 1440에서 열어 보기)도 브라우저 도구가 없는 에이전트에서는 코드 점검으로 대신된다.
- 스킬 본문에 Claude Code 도구 이름(`evaluate_script`, `take_snapshot` 등)이 나오는 곳은 바꾸지 않는다. 대상 도구에서는 같은 일을 하는 도구로 읽어야 한다.
- 경로 재작성은 `.claude/skills/`라는 문자열만 바꾼다. 상대 경로 링크나 다른 형태로 쓴 경로는 바꾸지 않으며, 남은 `.claude/`는 경고로만 알린다.
- **도구별 스킬 폴더 규칙(예: `.agents/skills/`)은 이 저장소 작성자가 직접 확인하지 못했다.** 공개 자료에 근거한 것이므로 쓰려는 도구의 문서에서 스킬 폴더 위치, 머리말 형식(`name`, `description`), 루트 안내 파일(`AGENTS.md`) 지원 여부를 확인하라. 규칙이 다르면 `--layout claude`로 내보낸 뒤 폴더를 직접 옮기거나, 위의 "경로를 프롬프트에 직접 적는" 방법을 쓴다. 그때도 스킬 본문의 경로는 `.claude/skills/`로 남으므로 옮긴 위치에 맞게 고쳐야 한다.
