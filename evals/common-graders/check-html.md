---
type: tool
weight: 1
description: tools/check_html.py 자동 검사에서 오류 0개, 주의 2개 이하
max_errors: 0
max_warnings: 2
browser: true
---
# 자동 검사 (`tools/check_html.py`)

`tools/check_html.py`의 정적 검사(그리고 `run_eval.py --browser`일 때 브라우저 검사)를 그대로 쓴다. 개수는 실패한 검사 항목 수다(같은 항목의 여러 위치는 1개).

- 통과: 오류 0개, 주의 2개 이하.
- 미검증(브라우저를 돌리지 않음, 금지 단어 목록 없음)은 통과·실패에 넣지 않고 개수만 보고한다.
- 주의 허용치를 2로 둔 이유: 주의 항목(줄 수, `long-swipes`, `data-section` 등)은 권장 사항이라 하나만 빠져도 실패로 만들면 모델 간 차이가 오류보다 주의 하나에 좌우되기 때문이다. 시나리오가 더 엄격해야 하면 그 시나리오의 `graders/check-html.md`로 덮어쓴다.
