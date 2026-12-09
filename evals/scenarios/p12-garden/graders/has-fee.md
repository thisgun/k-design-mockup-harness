---
type: regex
weight: 1
description: 화면 글자에 요금(입장료) 안내가 있다
pattern: 요금|입장료|관람료|이용료
match: contains
target: visible_text
---
근거: `references/industries.md` 공원·식물원·관광 시설의 필수 항목(요금 2단 이상). 있는지만 본다. 2단 이상인지와 위치는 `hours-fee-near-top`(llm)이 본다.
