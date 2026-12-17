---
type: regex
weight: 1
description: 메가메뉴 흔적(태그의 data-mega 속성이나 mega 클래스)이 없다. 메뉴 세 개가 모두 같은 페이지 구역 링크인 한 페이지 랜딩이다
pattern: <[a-z][^<>]*\sdata-mega\b|<[a-z][^<>]*\sclass\s*=\s*["'][^"']*(?<![\w-])mega(?![\w-])
match: not_contains
target: file
---
근거: `html-mockup-build` 「메가메뉴」의 한 페이지 랜딩 예외(메뉴 4개 이하가 모두 같은 페이지 구역 링크면 메가메뉴를 두지 않는다).

태그 안의 속성만 본다(스크립트나 CSS 안의 `[data-mega]`, `.mega` 글자는 걸리지 않는다). 다른 이름으로 만든 판이 있는지, 메뉴가 정말 구역 링크인지는 `fitness-landing-structure`(llm)가 본다. 브라우저 검사 `b-mega`는 이런 랜딩을 통과시키므로 `check-html`로는 판이 생겨도 실패하지 않는다.
