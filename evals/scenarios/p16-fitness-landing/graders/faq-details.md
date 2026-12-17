---
type: regex
weight: 1
description: 자주 묻는 질문 같은 접는 목록을 <details>로 만들었다
pattern: <details\b
match: contains
target: file
---
근거: `html-mockup-build` 「접근성·성능」의 아코디언(내용을 접는 아코디언은 `<details>`·`<summary>`).

`<details>`가 하나라도 있는지만 본다. 그것이 자주 묻는 질문인지, `<summary>` 높이·화살표·하나만 열리기(`name`)가 맞는지는 `fitness-landing-structure`(llm)가 본다.
