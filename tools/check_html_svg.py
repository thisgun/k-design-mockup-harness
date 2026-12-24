"""check_html.py가 쓰는 `<use>` 그림의 칠 검사. 표준 라이브러리만 쓴다.

`<use>`가 화면에 그리는 사본에는 원본(`<symbol>`·`<defs>` 안의 도형)이 놓인 자리에서 맞는 CSS 규칙만 적용된다.
그래서 `.card .leaf { fill: … }`처럼 부르는 쪽의 조상으로 고른 규칙은 닿지 않고, 다른 칠이 없으면 도형이 검게 나온다.
상속되는 값(CSS 변수, currentColor)은 닿는다.

확실한 것만 알린다. 다음은 닿을 수 있거나 알 수 없어 넘어간다.
- 주어에 클래스가 없는 선택자(`.icon path`), 형제 결합자(`+`, `~`), 이스케이프한 이름(`.w-1\\/2`), 속성·의사 클래스만 있는 조상
- 같은 클래스가 `<symbol>`·`<defs>` 밖의 요소나 스크립트 문자열에도 있는 것
- `html`·`body`·`:root`가 조상이거나, 스크립트가 그 둘에 붙이는 클래스가 조상인 것(테마 전환)
"""
from __future__ import annotations

import re
from typing import Iterable, Iterator, NamedTuple, Protocol

from check_html_classes import BRACKETS, CLASS_NAME, COMBINATOR, IDENT, LEADING_TAG, PARENS, PSEUDO, Element, index_classes, subject_of
from check_html_css import line_of, mask_css, parse_css, split_selectors

PAINT_PROPS = ("fill", "stroke")
HIDDEN_ORIGINALS = frozenset({"symbol", "defs"})
ROOT_TAGS = frozenset({"html", "body"})
SHOWN_SELECTOR = 60
ID_NAME = re.compile(rf"#({IDENT})")
SIBLING = re.compile(r"[+~]")
STRING = re.compile(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`")
WORD = re.compile(r"[\w-]+")
ROOT_NODE = r"(?:\bdocument\s*\.\s*(?:documentElement|body)\b|\bquerySelector\(\s*[\"'](?:html|body|:root)[\"']\s*\))"
ROOT_ALIAS = re.compile(rf"([\w$]+)\s*=\s*(?:document\s*\.\s*)?{ROOT_NODE}\s*(?=[;,\n]|$)")
CLASS_CALL = r"\s*\.\s*(?:class(?:List|Name)|setAttribute)\b[^;]{0,120}"
# 묶음을 풀어도 뜻이 같은 `:is(.a, #b)` 꼴만. 안에 결합자나 태그 이름이 있으면 풀지 않는다.
SIMPLE_GROUP = re.compile(r":(?:is|where)\(\s*([.#][\w-]+(?:\s*,\s*[.#][\w-]+)*)\s*\)")


class BlockLike(Protocol):
    code: str
    line: int


class Compound(NamedTuple):
    """선택자에서 결합자로 나뉜 한 덩어리가 요구하는 것."""
    tag: str | None
    classes: frozenset
    ids: frozenset

    def accepts(self, node: Element) -> bool:
        return (self.tag in (None, node.tag)) and self.classes <= node.classes and self.ids <= {node.element_id}


def _without_parens(selector: str) -> str:
    while PARENS.search(selector):
        selector = PARENS.sub("", selector)
    return selector


def _ancestor_compounds(selector: str) -> list:
    """주어 앞의 덩어리들. 속성·의사 클래스·괄호 안은 요구로 치지 않는다."""
    parts = COMBINATOR.split(BRACKETS.sub("[]", _without_parens(selector)).strip())[:-1]
    found = []
    for part in (PSEUDO.sub("", part) for part in parts):
        tag = LEADING_TAG.match(part)
        found.append(Compound(tag.group(1).lower() if tag else None, frozenset(CLASS_NAME.findall(part)), frozenset(ID_NAME.findall(part))))
    return found


def _nest(parents: tuple, prelude: str) -> tuple:
    """중첩 규칙의 선택자를 부모와 이어 붙인다."""
    own = split_selectors(prelude, compact=False)
    if not parents:
        return tuple(own)
    return tuple(sel.replace("&", parent) if "&" in sel else f"{parent} {sel}" for parent in parents for sel in own)


def _paint_rules(rules: Iterable, parents: tuple = ()) -> Iterator[tuple]:
    """fill·stroke를 선언한 규칙마다 (선택자들, 속성들, 위치)를 내놓는다. @media 등은 바깥 선택자를 그대로 잇는다."""
    for rule in rules:
        selectors = parents if rule.prelude.startswith("@") else _nest(parents, rule.prelude)
        props = tuple(prop for prop in PAINT_PROPS if any(decl.prop == prop for decl in rule.declarations))
        if props and selectors:
            yield selectors, props, rule.offset
        yield from _paint_rules(rule.children, selectors)


def _root_classes(scripts: Iterable[BlockLike]) -> frozenset:
    """스크립트가 html·body에 붙이는 클래스(`const d = document.documentElement`처럼 담은 변수도 따라간다)."""
    calls: list = []
    for block in scripts:
        names = "|".join(re.escape(name) for name in sorted(set(ROOT_ALIAS.findall(block.code))))
        target = rf"(?:{ROOT_NODE}|(?<![\w$.])(?:{names}))" if names else ROOT_NODE
        calls += re.findall(target + CLASS_CALL, block.code)
    return frozenset(word for call in calls for text in STRING.findall(call) for word in WORD.findall(text))


def _string_words(scripts: Iterable[BlockLike]) -> frozenset:
    return frozenset(word for block in scripts for text in STRING.findall(block.code) for word in WORD.findall(text))


def _ungroup(selector: str) -> list:
    group = SIMPLE_GROUP.search(selector)
    if not group:
        return [selector]
    options = (selector[:group.start()] + name.strip() + selector[group.end():] for name in group.group(1).split(","))
    return [found for option in options for found in _ungroup(option)]


def _is_unreachable(selector: str, elements: tuple, scripted: frozenset, on_root: frozenset) -> bool:
    """선택자의 주어가 `<use>` 원본에만 있고, 어느 원본도 요구한 조상 안에 있지 않은가."""
    tag, classes = subject_of(selector)
    if not classes or classes & scripted or "\\" in selector or SIBLING.search(BRACKETS.sub("", _without_parens(selector))):
        return False
    needed = [part for part in _ancestor_compounds(selector) if part.tag not in ROOT_TAGS and not part.classes & on_root]
    shapes = [element for element in elements if element.matches(tag, classes)]
    if not shapes or not all(any(node.tag in HIDDEN_ORIGINALS for node in shape.ancestors) for shape in shapes):
        return False
    return all(any(not any(part.accepts(node) for node in shape.ancestors) for part in needed) for shape in shapes)


def unreachable_paint(html: str, styles: Iterable[BlockLike], scripts: Iterable[BlockLike]) -> tuple:
    """`<use>` 그림에 닿지 않는 fill·stroke 규칙을 '행 선택자 → 속성'으로 돌려준다. 빈 튜플이면 통과다."""
    elements = index_classes(html).elements
    scripted, on_root = _string_words(scripts), _root_classes(scripts)
    hits = []
    for block in styles:
        masked = mask_css(block.code)
        _, rules, _ = parse_css(masked)
        for selectors, props, offset in _paint_rules(rules):
            line = block.line + line_of(masked, offset) - 1
            hits += [f"{line}행 {selector[:SHOWN_SELECTOR]} → {'·'.join(props)}"
                     for selector in selectors if all(_is_unreachable(each, elements, scripted, on_root) for each in _ungroup(selector))]
    return tuple(hits)
