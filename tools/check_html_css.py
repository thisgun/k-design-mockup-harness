"""check_html.py가 쓰는 CSS·JS 읽기 도구. 표준 라이브러리만 쓴다.

- mask_css: 주석과 문자열(그리고 url(...) 안쪽)을 같은 길이의 공백으로 바꾼다. 위치(줄 번호)는 그대로 남는다.
- parse_css: 중괄호를 따라 규칙 나무(선택자 → 선언, 중첩 규칙)를 만든다. 깨진 CSS에서도 예외 없이 끝난다.
- find_colors: 선언 값 하나에서 색 리터럴(#hex, rgb() 등, 색 이름)을 찾는다.
- strip_js_comments: JS 주석만 공백으로 바꾼다(문자열은 남긴다).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

NAMED_COLORS = frozenset("""
aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood
cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray
darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen
darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue
firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew
hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan
lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray
lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue
mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred
midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid
palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple
rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue
slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow
yellowgreen
""".split())

# 값에 이름(애니메이션·글꼴·격자 영역 등)이 오는 속성은 색 이름 검사에서 뺀다. 'tan' 같은 이름과 겹치기 때문이다.
NAME_PROPERTIES = (
    "animation", "font", "grid", "counter", "container", "transition-property", "will-change",
    "view-transition-name", "list-style-type", "quotes", "content",
)

HEX_RE = re.compile(r"(?<![\w-])#([0-9a-fA-F]{3,8})(?![\w-])")
FUNC_RE = re.compile(r"(?<![\w-])(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(\s*(?!var\(|from\s+var\()[^()]*(?:\([^()]*\)[^()]*)*\)?", re.IGNORECASE)
WORD_RE = re.compile(r"(?<![\w\-!#.])([a-zA-Z]+)(?![\w\-(])")
TOKEN_SELECTOR_RE = re.compile(r"^:root(?:\[[^\]]*\]|:not\([^()]*\))*$")
NESTED_TOKEN_RE = re.compile(r"^&(?:\[[^\]]*\]|:not\([^()]*\))*$")
TRANSPARENT_AT_RULES = ("@layer",)


@dataclass(frozen=True)
class Declaration:
    prop: str
    value: str
    offset: int


@dataclass(frozen=True)
class Rule:
    prelude: str
    offset: int
    declarations: tuple = ()
    children: tuple = ()


@dataclass
class _Cursor:
    text: str
    pos: int = 0
    stray_closers: list = field(default_factory=list)


# ── 가리기(mask) ──

def _blank(segment: str) -> str:
    return "".join("\n" if ch == "\n" else " " for ch in segment)


def _string_end(text: str, start: int) -> int:
    """start의 따옴표로 시작한 문자열이 끝나는 위치(닫는 따옴표 바로 뒤)."""
    quote, i = text[start], start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == quote or text[i] == "\n" and quote != "`":
            return i + 1
        i += 1
    return len(text)


def _url_end(text: str, start: int) -> int:
    close = text.find(")", start)
    return len(text) if close < 0 else close


def mask_css(css: str, mask_strings: bool = True) -> str:
    """주석을 공백으로, mask_strings면 문자열 안쪽과 따옴표 없는 url(...) 안쪽도 공백으로 바꾼다."""
    out, i, n = [], 0, len(css)
    while i < n:
        if css.startswith("/*", i):
            end = css.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append(_blank(css[i:end]))
            i = end
        elif css[i] in "\"'":
            end = _string_end(css, i)
            out.append(css[i] + _blank(css[i + 1:end - 1]) + css[end - 1] if mask_strings and end - i >= 2 else css[i:end])
            i = end
        elif mask_strings and css[i:i + 4].lower() == "url(" and not re.match(r"[\w-]", css[i - 1:i] or " "):
            body_start = i + 4
            if re.match(r"\s*[\"']", css[body_start:]):
                out.append(css[i:body_start])
                i = body_start
                continue
            end = _url_end(css, body_start)
            out.append(css[i:body_start] + _blank(css[body_start:end]))
            i = end
        else:
            out.append(css[i])
            i += 1
    return "".join(out)


def strip_js_comments(js: str) -> str:
    """JS의 // 와 /* */ 주석만 공백으로 바꾼다. 문자열·템플릿 문자열 안은 건드리지 않는다(정규식 리터럴은 근사)."""
    out, i, n = [], 0, len(js)
    while i < n:
        if js.startswith("/*", i):
            end = js.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append(_blank(js[i:end]))
            i = end
        elif js.startswith("//", i):
            end = js.find("\n", i)
            end = n if end < 0 else end
            out.append(_blank(js[i:end]))
            i = end
        elif js[i] in "\"'`":
            end = _string_end(js, i)
            out.append(js[i:end])
            i = end
        else:
            out.append(js[i])
            i += 1
    return "".join(out)


# ── 규칙 나무 ──

def _split_declarations(chunk: str, offset: int) -> list:
    found = []
    for match in re.finditer(r"[^;]+", chunk):
        piece = match.group(0)
        prop, colon, value = piece.partition(":")
        if colon and prop.strip() and not prop.strip().startswith("@"):
            found.append(Declaration(prop.strip().lower(), value.strip(), offset + match.start() + len(piece) - len(piece.lstrip())))
    return found


def _parse_block(cur: _Cursor, top_level: bool) -> tuple:
    declarations, children, start = [], [], cur.pos
    text = cur.text
    while cur.pos < len(text):
        ch = text[cur.pos]
        if ch == "{":
            prelude_raw = text[start:cur.pos]
            prelude_offset = start + len(prelude_raw) - len(prelude_raw.lstrip())
            cur.pos += 1
            inner_decls, inner_children = _parse_block(cur, top_level=False)
            children.append(Rule(" ".join(prelude_raw.split()), prelude_offset, tuple(inner_decls), tuple(inner_children)))
            start = cur.pos
        elif ch == ";":
            declarations += _split_declarations(text[start:cur.pos], start)
            cur.pos += 1
            start = cur.pos
        elif ch == "}":
            declarations += _split_declarations(text[start:cur.pos], start)
            cur.pos += 1
            if not top_level:
                return declarations, children
            cur.stray_closers.append(cur.pos - 1)
            start = cur.pos
        else:
            cur.pos += 1
    declarations += _split_declarations(text[start:], start)
    return declarations, children


def parse_css(masked_css: str) -> tuple:
    """가려진 CSS를 읽어 (최상위 선언, 최상위 규칙들, 짝 없는 닫는 중괄호 위치)를 돌려준다."""
    cur = _Cursor(masked_css)
    declarations, children = _parse_block(cur, top_level=True)
    return tuple(declarations), tuple(children), tuple(cur.stray_closers)


def split_selectors(prelude: str, compact: bool = True) -> list:
    """쉼표로 묶인 선택자를 나눈다. compact면 공백을 모두 지우고, 아니면 앞뒤 공백만 지운다(자손 결합자를 남긴다)."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(prelude):
        depth += {"(": 1, "[": 1, ")": -1, "]": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            parts.append(prelude[start:i])
            start = i + 1
    parts.append(prelude[start:])
    return [re.sub(r"\s+", "", part) if compact else " ".join(part.split()) for part in parts if part.strip()]


def is_token_selector(prelude: str, parent_is_token: bool = False) -> bool:
    """:root, :root[data-theme="dark"], :root:not([data-theme="light"]) 같은 토큰 선택자로만 이루어졌는지."""
    selectors = split_selectors(prelude)
    if not selectors:
        return False
    if parent_is_token and all(NESTED_TOKEN_RE.match(sel) for sel in selectors):
        return True
    return all(TOKEN_SELECTOR_RE.match(sel) for sel in selectors)


def at_rule_allows_tokens(prelude: str) -> bool:
    """토큰 블록을 감쌀 수 있는 at-rule: 색 구성표 미디어쿼리와 @layer."""
    lowered = prelude.lower()
    if lowered.startswith("@media"):
        return "prefers-color-scheme" in lowered
    return lowered.startswith(TRANSPARENT_AT_RULES)


def iter_declarations(rules, context_ok: bool = True, parent_token: bool = False):
    """모든 (규칙 이름, 선언, 토큰 블록 안인가)를 차례로 내놓는다. at-rule 바로 안의 선언은 토큰이 아니다."""
    for rule in rules:
        if rule.prelude.startswith("@"):
            inner_ok = context_ok and at_rule_allows_tokens(rule.prelude)
            yield from ((rule.prelude, decl, False) for decl in rule.declarations)
            yield from iter_declarations(rule.children, inner_ok, False)
            continue
        token = context_ok and is_token_selector(rule.prelude, parent_token)
        yield from ((rule.prelude, decl, token) for decl in rule.declarations)
        yield from iter_declarations(rule.children, context_ok and token, token)


def iter_value_declarations(rules):
    """토큰 블록 밖의 (규칙 이름, 선언)을 차례로 내놓는다."""
    yield from ((name, decl) for name, decl, in_token in iter_declarations(rules) if not in_token)


def find_colors(value: str, prop: str = "") -> list:
    """가려진 선언 값 하나에서 색 리터럴을 찾는다. transparent·currentColor·inherit·none은 색 리터럴이 아니다."""
    found = [m.group(0) for m in HEX_RE.finditer(value) if len(m.group(1)) in (3, 4, 6, 8)]
    found += [m.group(0).rstrip() for m in FUNC_RE.finditer(value)]
    prop = prop.lower().lstrip("-")
    if not prop.startswith(NAME_PROPERTIES):
        found += [m.group(1) for m in WORD_RE.finditer(value) if m.group(1).lower() in NAMED_COLORS]
    return found


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1
