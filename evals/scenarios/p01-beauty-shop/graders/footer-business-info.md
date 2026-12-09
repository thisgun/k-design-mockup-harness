---
type: regex
weight: 1
description: 푸터에 사업자등록번호 자리표시가 보인다(쇼핑몰 푸터의 사업자 정보 구조)
pattern: 사업자\s*등록\s*번호
match: contains
target: visible_text
---
쇼핑몰 푸터의 사업자 정보 구조(`references/industries.md` 공통·쇼핑몰 항목)가 있는지 글자로 확인한다. 값은 `000-00-00000` 같은 자리표시여야 하지만, 이 기준은 항목 이름이 화면에 있는지만 본다. 실제 번호인지 여부는 사람이 본다.
