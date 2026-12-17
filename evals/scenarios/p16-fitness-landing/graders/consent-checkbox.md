---
type: regex
weight: 1
description: 필수(required) 체크박스가 마크업에 있다(개인정보 수집 동의 필수)
pattern: <input\b(?=[^>]*\btype\s*=\s*["']?checkbox\b)(?=[^>]*\brequired\b)[^>]*>
match: contains
target: file
---
근거: `references/industries.md` 공통 절의 폼 규칙(개인정보 수집 동의 체크박스 필수).

마크업에 `required`가 붙은 체크박스가 하나라도 있는지만 본다. 그 체크박스가 개인정보 동의인지, 스크립트로 만든 체크박스인지는 `fitness-landing-structure`(llm)가 본다.
