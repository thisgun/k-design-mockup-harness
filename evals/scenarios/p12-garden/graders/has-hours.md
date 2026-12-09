---
type: regex
weight: 1
description: 화면 글자에 운영 시간 안내가 있다
pattern: 운영\s*시간|관람\s*시간|개방\s*시간|이용\s*시간
match: contains
target: visible_text
---
근거: `references/industries.md` 공원·식물원·관광 시설의 필수 항목(운영 시간·휴관일·마지막 입장). 있는지만 본다. 첫 화면 근처에 있는지는 `hours-fee-near-top`(llm)이 본다.
