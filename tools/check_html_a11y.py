"""check_html.py가 쓰는 웹 접근성 정적 검사 모음.

시작 태그와 속성만으로는 알 수 없는 것(버튼 안의 글자, 레이블이 감싸는 입력)을 문서 원문에서 찾는다.
스크립트·스타일·주석 안의 문자열과 <template> 안(렌더되지 않고, 스크립트가 복제한 뒤 이름을 채우는 자리표시)은
실제 마크업이 아니므로 먼저 가린다.

각 함수는 문제 설명(문자열) 목록을 돌려준다. 빈 목록이면 통과다.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Iterable, Mapping, Protocol


class TagLike(Protocol):
    name: str
    attrs: Mapping[str, str]
    line: int


_BLOCKS = re.compile(
    r"<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>|<template\b.*?</template>",
    re.DOTALL | re.IGNORECASE,
)
_ATTR = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?""")
# 태그 안쪽. 따옴표 안의 > 는 태그의 끝이 아니다. 따옴표는 = 바로 뒤에서만 값을 연다(title=Kim's 의 ' 는 그냥 글자다)
_INSIDE = r"""((?:=\s*(?:"[^"]*"|'[^']*')|=(?!\s*["'])|[^<>=])*)"""
_CONTROL = re.compile(rf"<(input|select|textarea)\b{_INSIDE}>", re.IGNORECASE)
_LABEL = re.compile(rf"<label\b{_INSIDE}>(.*?)</label>", re.IGNORECASE | re.DOTALL)
_NAMED = re.compile(rf"<(button|a)\b{_INSIDE}>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(rf"</?[a-z!]{_INSIDE}>", re.IGNORECASE)
_IMG = re.compile(rf"<img\b{_INSIDE}>", re.IGNORECASE)
_FORM = re.compile(rf"<form\b{_INSIDE}>(.*?)</form>", re.IGNORECASE | re.DOTALL)
_PERSONAL_FIELD = re.compile(
    r"(?:(?:user|customer|cust|contact|guest|applicant)[-_]?)?(?:name|phone|tel|mobile|email|이름|연락처|휴대폰|전화)", re.IGNORECASE)
_START_TAG = re.compile(rf"<(\w+)\b{_INSIDE}>")
_CONSENT_WORD = "동의"
_CONSENT_REACH = 60
_SKIP_WORDS = re.compile(r"skip|바로가기|건너뛰기|본문으로", re.IGNORECASE)
_NAME_ATTRS = ("aria-label", "title")
_BUTTON_TYPES = frozenset({"button", "submit", "reset"})
_CONTROL_TAGS = frozenset({"input", "select", "textarea"})
_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"})
_NON_LABELED_INPUT_TYPES = frozenset({"hidden", "submit", "button", "reset", "image"})
_NON_TEXT_INPUT_TYPES = _NON_LABELED_INPUT_TYPES | {"checkbox", "radio", "search", "file", "range", "color"}


def mask_blocks(text: str) -> str:
    """스크립트·스타일·주석·template을 같은 줄 수의 빈 줄로 바꿔 줄 번호를 유지한다."""
    return _BLOCKS.sub(lambda match: "\n" * match.group(0).count("\n"), text)


def parse_attrs(raw: str) -> dict[str, str]:
    """태그 안쪽 속성 문자열을 소문자 이름의 사전으로 바꾼다."""
    return {
        match.group(1).lower(): next((value for value in match.groups()[1:] if value is not None), "")
        for match in _ATTR.finditer(raw)
    }


def _line_of(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


class _NameReader(HTMLParser):
    """id 마다 그 요소의 이름이 되는 글과, 폼 입력마다 감싼 label 을 모은다.

    이름이 되는 글은 안쪽 글자와 img 의 alt, aria-label, title, 단추 input 의 value 다. select 의 선택지와 textarea 의 내용은 값이지 이름이 아니라 뺀다.
    """

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.controls: list[tuple[int, str, dict[str, str], list]] = []  # (줄, 태그, 속성, 감싼 label 들의 글)
        self.names: dict[str, list[str]] = {}
        self.labels: list[tuple[str, list[str]]] = []  # (for, 글)
        self._open: list[tuple[str, list[list[str]], bool]] = []  # (태그, 글을 모을 곳, label 인가)
        self.feed(mask_blocks(text))
        self.close()

    def handle_starttag(self, tag: str, raw: list) -> None:
        attrs = {name.lower(): value or "" for name, value in raw}
        if tag in _CONTROL_TAGS:
            wraps = [sink for _, sinks, is_label in self._open if is_label for sink in sinks[-1:]]
            self.controls.append((self.getpos()[0], tag, attrs, wraps))
        sinks: list[list[str]] = []
        if attrs.get("id"):
            sinks.append(self.names.setdefault(attrs["id"], []))
        if tag == "label":
            sinks.append([])
            self.labels.append((attrs.get("for", ""), sinks[-1]))
        if tag not in _VOID_TAGS:
            self._open.append((tag, sinks, tag == "label"))
        own = attrs.get("aria-label", "") or attrs.get("title", "") or (attrs.get("alt", "") if tag == "img" else "")
        if tag == "input" and attrs.get("type", "").lower() in _BUTTON_TYPES:
            own = own or attrs.get("value", "")
        self._add(own, sinks if tag in _VOID_TAGS else [])

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self.handle_starttag(tag, attrs)  # HTML 에서 끝의 / 는 뜻이 없다. SVG 의 빈 요소는 아래 handle_endtag 가 함께 닫는다

    def handle_endtag(self, tag: str) -> None:
        for at in range(len(self._open) - 1, -1, -1):
            if self._open[at][0] == tag:
                del self._open[at:]
                return

    def handle_data(self, data: str) -> None:
        self._add(data, [])

    def _add(self, text: str, more: list) -> None:
        if not text.strip() or any(tag in ("select", "textarea") for tag, _, _ in self._open):
            return
        for sink in [*(sink for _, sinks, _ in self._open for sink in sinks), *more]:
            sink.append(text)

    def is_named(self, attrs: Mapping[str, str]) -> bool:
        """aria-label·title 이 있거나, aria-labelledby 가 가리키는 요소 가운데 하나라도 글이 있는가."""
        return any(attrs.get(key, "").strip() for key in _NAME_ATTRS) or any(
            self.names.get(target) for target in attrs.get("aria-labelledby", "").split())


def form_label_problems(text: str) -> list[str]:
    """레이블이 없는 input·select·textarea를 찾는다.

    통과 조건: aria-label·title, 글이 있는 요소를 가리키는 aria-labelledby, id를 가리키는 label for, label 안에 들어 있음.
    label은 글이 있어야 한다. hidden·submit·button·reset·image 형식의 input은 제외한다.
    """
    page = _NameReader(text)
    label_targets = {target for target, words in page.labels if target and words}
    problems: list[str] = []
    for line, kind, attrs, wraps in page.controls:
        if kind == "input" and attrs.get("type", "text").lower() in _NON_LABELED_INPUT_TYPES:
            continue
        if page.is_named(attrs) or attrs.get("id", "") in label_targets or any(wraps):
            continue
        problems.append(f"{line}행 <{kind}>")
    return problems


def icon_name_problems(text: str) -> list[str]:
    """보이는 글자도 접근 가능한 이름도 없는 버튼·링크(아이콘만 있는 것)를 찾는다.

    통과 조건: 안쪽 글자(숨김 처리된 sr-only 글자 포함), aria-label·title, 글이 있는 요소를 가리키는 aria-labelledby,
    안쪽 img의 alt. href가 없는 a(앵커 표식)는 제외한다.
    """
    masked = mask_blocks(text)
    page = _NameReader(text)
    problems: list[str] = []
    for match in _NAMED.finditer(masked):
        tag, raw, inner = match.group(1).lower(), match.group(2), match.group(3)
        attrs = parse_attrs(raw)
        if tag == "a" and "href" not in attrs:
            continue
        if page.is_named(attrs) or attrs.get("aria-hidden", "") == "true":
            continue
        if html.unescape(_TAG.sub("", inner)).strip():
            continue
        if any(parse_attrs(image).get("alt", "").strip() for image in _IMG.findall(inner)):
            continue
        problems.append(f"{_line_of(masked, match.start())}행 <{tag}>")
    return problems


def skip_link_problems(text: str, tags: Iterable[TagLike]) -> list[str]:
    """본문으로 건너뛰는 링크가 있고 그 대상이 문서에 있는지 본다."""
    masked = mask_blocks(text)
    ids = {tag.attrs.get("id", "") for tag in tags} - {""}
    targets: list[str] = []
    for match in re.finditer(rf"<a\b{_INSIDE}>(.*?)</a>", masked, re.IGNORECASE | re.DOTALL):
        attrs = parse_attrs(match.group(1))
        href = attrs.get("href", "")
        if not href.startswith("#") or len(href) < 2:
            continue
        hint = _TAG.sub("", match.group(2)) + " " + attrs.get("class", "") + " " + attrs.get("id", "")
        if _SKIP_WORDS.search(hint):
            targets.append(href[1:])
    if not targets:
        return ["본문으로 건너뛰는 링크(스킵 링크)가 없습니다"]
    if all(target not in ids for target in targets):
        return [f"스킵 링크의 대상 #{target}이(가) 문서에 없습니다" for target in targets]
    return []


def has_meta_description(tags: Iterable[TagLike]) -> bool:
    """내용이 비어 있지 않은 meta name="description"이 있는지."""
    return any(
        tag.name == "meta"
        and tag.attrs.get("name", "").lower() == "description"
        and tag.attrs.get("content", "").strip()
        for tag in tags
    )


def _is_personal_field(kind: str, attrs: Mapping[str, str]) -> bool:
    field_type = attrs.get("type", "text").lower() if kind == "input" else "text"
    if field_type in ("email", "tel"):
        return True
    return field_type not in _NON_TEXT_INPUT_TYPES and any(
        _PERSONAL_FIELD.match(attrs.get(key, "")) for key in ("name", "id"))


def _is_login_form(controls: list) -> bool:
    """비밀번호 입력이 있고 그 밖의 글자 입력이 하나뿐이면 로그인 폼이다(아이디가 email·tel이어도 가입 폼이 아니다)."""
    kinds = [attrs.get("type", "text").lower() for _, kind, attrs in controls if kind == "input"]
    return "password" in kinds and sum(1 for k in kinds if k != "password" and k not in _NON_TEXT_INPUT_TYPES) <= 1


def _is_checkbox(kind: str, attrs: Mapping[str, str]) -> bool:
    return kind == "input" and attrs.get("type", "").lower() == "checkbox"


def _has_consent_label(inner: str, control: re.Match, attrs: Mapping[str, str]) -> bool:
    """체크박스를 감싼 label, label for, 바로 뒤 글자 가운데 하나에 「동의」가 있는가."""
    for label in _LABEL.finditer(inner):
        encloses = label.start(2) <= control.start() < label.end(2)
        targets = attrs.get("id", "") != "" and parse_attrs(label.group(1)).get("for", "") == attrs["id"]
        if (encloses or targets) and _CONSENT_WORD in _TAG.sub("", label.group(2)):
            return True
    return _CONSENT_WORD in _TAG.sub("", inner[control.end():control.end() + 200])[:_CONSENT_REACH]


def consent_form_problems(text: str) -> list[str]:
    """개인정보를 받는 폼(email·tel 입력, 또는 name·id가 name·phone·tel·mobile·email·이름·연락처로 시작, 앞에 user·customer 등 한 낱말 가능)에 required 입력과 필수 동의 체크박스가 있는지 본다.

    검색 폼·필터 폼·로그인 폼(비밀번호 입력에 다른 글자 입력 하나)은 보지 않는다. 동의 레이블은 체크박스를 감싼 label, label for,
    체크박스 바로 뒤 글자 가운데 하나에 「동의」가 있으면 인정한다.
    """
    masked = mask_blocks(text)
    problems: list[str] = []
    for form in _FORM.finditer(masked):
        inner = form.group(2)
        controls = [(match, match.group(1).lower(), parse_attrs(match.group(2))) for match in _CONTROL.finditer(inner)]
        if not any(_is_personal_field(kind, attrs) for _, kind, attrs in controls) or _is_login_form(controls):
            continue
        missing = []
        if not any("required" in attrs for _, kind, attrs in controls if not _is_checkbox(kind, attrs)):
            missing.append("required 입력이 없습니다")
        if not any("required" in attrs and _has_consent_label(inner, match, attrs) for match, kind, attrs in controls if _is_checkbox(kind, attrs)):
            missing.append("필수 동의 체크박스(required, 근처 레이블에 「동의」)가 없습니다")
        if missing:
            problems.append(f"{_line_of(masked, form.start())}행 <form>: " + ", ".join(missing))
    return problems


def empty_tab_panel_problems(text: str) -> list[str]:
    """role="tabpanel"인데 글자도 자식 요소도 없는 것을 찾는다(주석은 가린 뒤 본다). 탭 패널 내용은 HTML에 둔다."""
    masked = mask_blocks(text)
    problems = []
    for start in _START_TAG.finditer(masked):
        if parse_attrs(start.group(2)).get("role", "").lower() != "tabpanel":
            continue
        close = re.search(rf"</{start.group(1)}\s*>", masked[start.end():], re.IGNORECASE)
        if close and not masked[start.end():start.end() + close.start()].strip():
            problems.append(f"{_line_of(masked, start.start())}행 <{start.group(1).lower()}>")
    return problems
