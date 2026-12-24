"""check_html_typo.py·check_html_svg.py가 쓰는 마크업 클래스 색인. 표준 라이브러리만 쓴다.

- index_classes: 문서에서 class 속성을 가진 요소마다 (태그, 클래스 집합, 글자 내용)을 모은다.
  글자 내용은 자손 글자까지 이어 붙인 것이고, 스크립트·스타일·주석은 넣지 않는다(문자 참조는 풀린다).
  줄 번호와, 가장 가까운 data-section 값(자신 포함, 없으면 빈 글자), id, 조상 요소들(바깥부터)도 함께 담는다.
- simple_class: `.name`, `tag.name` 꼴의 단순 클래스 선택자를 (태그, 클래스)로 푼다.
- subject_of: 선택자의 주어(마지막 복합 선택자)의 태그와 클래스들을 뽑는다.

정적 마크업만 본다. 스크립트가 만드는 요소는 색인에 없다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Iterable

VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr",
})
# 같은 태그가 다시 열리면 앞의 것이 닫히는 태그(닫는 태그를 흔히 생략한다).
SELF_CLOSING_SIBLINGS = frozenset({"li", "p", "option", "dt", "dd", "tr", "td", "th"})
RAW_TEXT_TAGS = frozenset({"script", "style"})

IDENT = r"-?[_a-zA-Z][\w-]*"
SIMPLE_CLASS = re.compile(rf"^([a-zA-Z][\w-]*)?\.({IDENT})$")
CLASS_NAME = re.compile(rf"\.({IDENT})")
LEADING_TAG = re.compile(r"^([a-zA-Z][\w-]*)")
PARENS = re.compile(r"\([^()]*\)")
BRACKETS = re.compile(r"\[[^\]]*\]")
COMBINATOR = re.compile(r"\s*[>+~]\s*|\s+")
PSEUDO = re.compile(r"::?[\w-]+")

Subject = tuple  # (태그 또는 None, frozenset[클래스])


@dataclass(frozen=True)
class Element:
    tag: str
    classes: frozenset
    text: str
    line: int = 0
    section: str = ""
    element_id: str = ""
    ancestors: tuple = ()  # 바깥부터. 조상의 text와 ancestors는 비워 둔다

    def matches(self, tag: str | None, classes: frozenset) -> bool:
        return bool(classes) and classes <= self.classes and (tag is None or tag == self.tag)


@dataclass(frozen=True)
class ClassIndex:
    elements: tuple = ()

    def matching(self, tag: str | None, name: str) -> tuple:
        """tag(없으면 아무 태그)와 클래스 name을 가진 요소들."""
        return tuple(e for e in self.elements if e.matches(tag, frozenset({name})))

    def tagged(self, *tags: str) -> tuple:
        """클래스와 관계없이 태그가 tags 중 하나인 요소들(색인에 넣은 것만)."""
        return tuple(e for e in self.elements if e.tag in tags)

    def count_matching(self, subjects: Iterable[Subject]) -> int:
        """주어 목록 중 하나라도 맞는 요소 수. 한 요소는 한 번만 센다."""
        wanted = tuple(subjects)
        return sum(1 for e in self.elements if any(e.matches(tag, names) for tag, names in wanted))


@dataclass
class _Open:
    tag: str
    classes: frozenset
    chunks: list
    line: int = 0
    section: str = ""
    element_id: str = ""
    ancestors: tuple = ()

    def as_ancestor(self) -> Element:
        return Element(self.tag, self.classes, "", self.line, self.section, self.element_id)


def _class_set(attrs: list) -> frozenset:
    return frozenset(" ".join(value or "" for name, value in attrs if name == "class").split())


class _ClassCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list = []
        self.done: list = []
        self._raw_depth = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in RAW_TEXT_TAGS:
            self._raw_depth += 1
            return
        if tag in SELF_CLOSING_SIBLINGS and self.stack and self.stack[-1].tag == tag:
            self._close_to(len(self.stack) - 1)
        item = self._open(tag, attrs)
        self.done.append(item)
        if tag not in VOID_TAGS:
            self.stack.append(item)

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        if tag not in RAW_TEXT_TAGS:
            self.done.append(self._open(tag, attrs))

    def handle_endtag(self, tag: str) -> None:
        if tag in RAW_TEXT_TAGS:
            self._raw_depth = max(0, self._raw_depth - 1)
            return
        for depth in range(len(self.stack) - 1, -1, -1):
            if self.stack[depth].tag == tag:
                self._close_to(depth)
                return

    def _open(self, tag: str, attrs: list) -> _Open:
        inherited = self.stack[-1].section if self.stack else ""
        values = dict(attrs)
        ancestors = (*self.stack[-1].ancestors, self.stack[-1].as_ancestor()) if self.stack else ()
        return _Open(tag, _class_set(attrs), [], self.getpos()[0], values.get("data-section") or inherited, values.get("id") or "", ancestors)

    def handle_data(self, data: str) -> None:
        if self._raw_depth:
            return
        for item in self.stack:
            item.chunks.append(data)

    def _close_to(self, depth: int) -> None:
        del self.stack[depth:]


def index_classes(text: str, also_tags: frozenset = frozenset()) -> ClassIndex:
    """class 속성을 가진 요소와 also_tags의 태그를 문서 순서대로 모은다(클래스가 없는 요소는 클래스 조회에 맞지 않는다)."""
    collector = _ClassCollector()
    collector.feed(text)
    collector.close()
    return ClassIndex(tuple(Element(o.tag, o.classes, "".join(o.chunks), o.line, o.section, o.element_id, o.ancestors)
                            for o in collector.done if o.classes or o.tag in also_tags))


def simple_class(selector: str) -> tuple | None:
    """`.name`, `tag.name`이면 (태그 또는 None, 클래스), 그 밖(결합자·의사 클래스·여러 클래스 등)은 None."""
    match = SIMPLE_CLASS.match(selector.strip())
    return (match.group(1).lower() if match.group(1) else None, match.group(2)) if match else None


def subject_of(selector: str) -> Subject:
    """선택자의 마지막 복합 선택자에서 (태그 또는 None, 클래스 집합)을 뽑는다. 괄호·속성·의사 부분은 버린다."""
    cleaned = selector
    while PARENS.search(cleaned):
        cleaned = PARENS.sub("", cleaned)
    cleaned = BRACKETS.sub("[]", cleaned).strip()  # 속성 선택자 자리는 남겨 둔다(그것만 있는 주어는 클래스가 없다)
    compound = PSEUDO.sub("", COMBINATOR.split(cleaned)[-1]) if cleaned else ""
    tag = LEADING_TAG.match(compound)
    return (tag.group(1).lower() if tag else None, frozenset(CLASS_NAME.findall(compound)))
