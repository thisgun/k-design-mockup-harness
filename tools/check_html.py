"""하네스가 만든 HTML 시안(단일 파일, 또는 로컬 CSS·JS를 연결한 여러 파일)을 사람 눈 없이 통과/실패로 판정한다.

  python tools/check_html.py <파일.html> [--browser] [--json] [--forbid-file <경로>]

종료 코드: 오류가 있으면 1, 없으면 0, 파일을 읽지 못하는 등 검사 자체를 못 하면 2.
마지막 줄은 항상 `오류 N개, 주의 N개, 미검증 N개`다. 개수는 '실패한 검사 항목' 수다(같은 항목의 여러 위치는 한 개로 센다).
판정 기준: .claude/skills/html-from-prompt/SKILL.md, .claude/skills/html-mockup-build/SKILL.md, evals/prompts.md(C1~C16).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_html_a11y as a11y  # noqa: E402
import check_html_svg as svg  # noqa: E402
import check_html_typo as typo  # noqa: E402
from check_html_assets import BUNDLED_ATTR, LATE_ATTR, bundle_assets, relocate  # noqa: E402
from check_html_classes import index_classes  # noqa: E402
from check_html_browser import BROWSER_CHECKS, DEFAULT_ENGINE, ENGINES, run_browser_checks  # noqa: E402
from check_html_css import (  # noqa: E402
    find_colors, is_token_selector, iter_value_declarations, line_of, mask_css, parse_css, split_selectors, strip_js_comments,
)

ERROR, WARN, UNVERIFIED = "오류", "주의", "미검증"
# 낮은 한도(1,200/1,600)는 생성 에이전트가 줄을 몰아 써서 맞추게 만들어 1,500/2,000으로 올렸다.
SOFT_LINE_LIMIT, HARD_LINE_LIMIT = 1500, 2000
SPLIT_FILE_LIMIT = 800  # 여러 파일로 나눈 시안은 파일마다 센다
MAX_SHOWN_DETAILS = 8
JSDELIVR = "cdn.jsdelivr.net"
SWIPER_PREFIX = "/npm/swiper@12.2.0/"
PRETENDARD_PREFIX = "/gh/orioncactus/pretendard@"
SWIPER_SRI = {
    "swiper-bundle.min.css": "sha384-+eoVPirEHy8XSrf7sRozx+2OTKCWm1qfVFWnQ7qiXW6vAb+GUXRw4gq7sU+hq6HG",
    "swiper-bundle.min.js": "sha384-TmUUNA9gRm9TspAqMh20CdxlcwkNFW3UyIOibSljonhpJ1UfGenJDyQvO/EbWwpW",
}
RESOURCE_TAGS = {"link", "script", "img", "source", "iframe", "video", "audio", "embed", "object", "track", "image", "use"}
URL_ATTRS = ("src", "href", "xlink:href", "srcset", "poster", "data")
PAINT_ATTRS = ("fill", "stroke", "stop-color", "flood-color", "lighting-color")
SAFE_PAINT = {"", "none", "currentcolor", "transparent", "inherit", "context-fill", "context-stroke"}
JS_TYPES = {"", "text/javascript", "application/javascript", "module"}
LANDMARKS = ("header", "nav", "main", "footer")
REVEAL_FREE_SECTIONS = ("hero", "header")
FROM_PROMPT = "html-from-prompt §4"
MOCKUP = "html-mockup-build"
KOREAN_TYPO = "references/korean-typography.md"
TELLS = "references/ai-tells.md"


@dataclass(frozen=True)
class CheckInfo:
    title: str
    level: str
    basis: str


CHECKS = {
    "lang": CheckInfo('<html lang="ko">', ERROR, f"{FROM_PROMPT}(한국어 시안), {MOCKUP} 접근성"),
    "viewport": CheckInfo("viewport meta", ERROR, f"{MOCKUP} 반응형, C6"),
    "external": CheckInfo("허용되지 않은 외부 주소", ERROR, f"C1, {FROM_PROMPT} 글꼴·Swiper 줄, {MOCKUP} 접근성·성능"),
    "swiper-sri": CheckInfo("Swiper integrity·crossorigin", ERROR, f"{FROM_PROMPT} Swiper 줄"),
    "css-mode": CheckInfo("cssMode 사용", ERROR, f"C5, {MOCKUP} 슬라이더 옵션 원칙"),
    "hidden-rule": CheckInfo("[hidden] { display: none !important; }", ERROR, f"C12, {FROM_PROMPT}, {MOCKUP} 슬라이더"),
    "reduced-motion": CheckInfo("prefers-reduced-motion 대응", ERROR, f"C12, {MOCKUP} 접근성·성능"),
    "css-color": CheckInfo("토큰 블록 밖 색 리터럴(<style>)", ERROR, f"C2, {FROM_PROMPT} 단일 파일, {MOCKUP} 파일 구조"),
    "inline-color": CheckInfo("인라인 style·SVG 속성의 색 리터럴", ERROR, f"C2, {FROM_PROMPT}(SVG는 CSS 클래스로 칠함)"),
    "local-address": CheckInfo("localhost·127.0.0.·file: 주소", ERROR, "C1(단일 파일로 어디서나 열림)"),
    "asset-missing": CheckInfo("연결한 로컬 CSS·JS 파일", ERROR, f"{MOCKUP} 파일 구조(없는 파일을 부르면 화면이 깨지고 검사도 못 본다)"),
    "h1": CheckInfo("<h1> 정확히 1개", ERROR, f"{MOCKUP} 접근성·성능(시맨틱)"),
    "landmarks": CheckInfo("header·nav·main·footer", ERROR, f"{MOCKUP} 접근성·성능, {FROM_PROMPT} §5 ⑧"),
    "forbid": CheckInfo("금지 단어", ERROR, "C8, CLAUDE.md 레퍼런스 흔적 금지"),
    "lines": CheckInfo("줄 수", WARN, f"{FROM_PROMPT}({SOFT_LINE_LIMIT:,}줄 상한, 보통 1,100~1,400줄), {HARD_LINE_LIMIT:,} 초과는 오류"),
    "swiper-dcl": CheckInfo("new Swiper를 DOMContentLoaded에서 초기화", WARN, f"C11, {FROM_PROMPT} 스크립트 실행 순서"),
    "swiper-guard": CheckInfo("typeof Swiper 가드", WARN, f"C11, {MOCKUP} 슬라이더 초기화 시점"),
    "theme-init": CheckInfo("<head>의 data-theme 초기화 인라인 스크립트", WARN, f"C7, {FROM_PROMPT} 테마 초기화"),
    "theme-toggle": CheckInfo("다크 토글 버튼·data-theme 전환 코드", WARN, f"C7, {MOCKUP} 다크모드"),
    "inner-html": CheckInfo("innerHTML 사용", WARN, "사용자 보안 규칙(XSS), 참고 키트 check.py"),
    "console-log": CheckInfo("console.log 남음", WARN, "사용자 코드 리뷰 규칙(디버그 문 금지)"),
    "img-alt": CheckInfo("alt 없는 img", WARN, f"{MOCKUP} 접근성·성능"),
    "color-scheme": CheckInfo("color-scheme 선언(브라우저 기본 부품의 다크 대응)", WARN, f"C7, {MOCKUP} 다크모드"),
    "theme-meta": CheckInfo("머리의 color-scheme·theme-color 메타와 다크 미디어 토큰", WARN, f"{FROM_PROMPT} <head> 구성·테마 초기화, {MOCKUP} 다크모드"),
    "small-text": CheckInfo("12px 미만 글자", WARN, f"{MOCKUP} 접근성·성능(작은 글자 대비), {FROM_PROMPT} §5 ⑧"),
    "form-label": CheckInfo("폼 입력의 레이블", ERROR, f"{MOCKUP} 접근성·성능(웹 접근성 3.3.2)"),
    "icon-name": CheckInfo("아이콘 버튼·링크의 접근 가능한 이름", ERROR, f"{MOCKUP} 접근성·성능(웹 접근성 4.1.2)"),
    "form-consent": CheckInfo("개인정보 폼의 required 입력과 필수 동의 체크박스", WARN, f"{FROM_PROMPT} 폼, references/industries.md"),
    "tabpanel-empty": CheckInfo("비어 있는 탭 패널", WARN, f"{FROM_PROMPT} 첫 화면·탭 패널 내용은 HTML에 둔다"),
    "skip-link": CheckInfo("스킵 링크(본문 바로가기)", WARN, f"{MOCKUP} 접근성·성능(웹 접근성 2.4.1)"),
    "meta-description": CheckInfo('meta name="description"', WARN, f"{FROM_PROMPT} <head> 구성"),
    "autoplay-pause": CheckInfo("자동 재생 슬라이더의 일시정지/재생 버튼", WARN, f"C10, {MOCKUP} 슬라이더(stop/start)"),
    "data-section": CheckInfo("data-section 속성", WARN, f"{FROM_PROMPT}, {MOCKUP} 만드는 순서와 점검"),
    "dialog-drawer": CheckInfo("<dialog> 사이드메뉴(showModal)", WARN, f"C6, {MOCKUP} 모바일 사이드메뉴"),
    "long-swipes": CheckInfo("longSwipesRatio", WARN, f"{MOCKUP} 슬라이더 드래그 민감도"),
    "swiper-options": CheckInfo("목록 슬라이더 slideRole, keyboard.enabled 금지", WARN, f"{MOCKUP} 슬라이더 접근성·키보드"),
    "motion-props": CheckInfo("transition의 all·레이아웃 속성, 전역 scrollbar-gutter", WARN, f"{MOCKUP} 헤더·스크롤 등장 연출·사이드메뉴(transition, scrollbar-gutter)"),
    "reveal-rules": CheckInfo("스크롤 등장 연출의 금지 규칙(unobserve, will-change, Swiper·히어로·머리의 .reveal)", WARN, f"{MOCKUP} 스크롤 등장 연출, {FROM_PROMPT} §5 ⑦"),
    "use-paint": CheckInfo("<use> 그림에 닿지 않는 칠", WARN, f"{MOCKUP} 파일 구조(SVG 칠하기)"),
    # 한글 타이포·AI 기본값 패턴(구현: check_html_typo.py). ai-tells.md 번호는 typo 모듈의 상수와 같다.
    "keep-all": CheckInfo("word-break: keep-all(한글 어절 줄바꿈)", WARN, f"{KOREAN_TYPO} 줄바꿈, {TELLS} {typo.KEEP_ALL_ID}"),
    "korean-italic": CheckInfo("한글 이탤릭(font-style: italic)", WARN, f"{KOREAN_TYPO} 굵기·기울임, {TELLS} {typo.ITALIC_ID}"),
    "input-font-size": CheckInfo("입력 칸 글자 16px 미만", WARN, f"{KOREAN_TYPO} 글자 크기(입력 칸, iOS 확대)"),
    "body-line-height": CheckInfo("본문 행간 1.5 미만", WARN, f"{KOREAN_TYPO} 행간, {TELLS} {typo.LINE_HEIGHT_ID}"),
    "heading-line-height": CheckInfo("제목(h1~h3) 행간 1.15 미만", WARN, f"{MOCKUP} 한글 타이포(행간), {KOREAN_TYPO} 행간"),
    "korean-letter-spacing": CheckInfo("한글에 양수 letter-spacing", WARN, f"{MOCKUP} 한글 타이포(자간), {KOREAN_TYPO} 자간"),
    "serif-font": CheckInfo("세리프(명조) 글꼴", WARN, f"{KOREAN_TYPO} 글꼴, {FROM_PROMPT} 글꼴"),
    "tell-gradient-text": CheckInfo("그라데이션 글자(background-clip: text)", WARN, f"{TELLS} {typo.GRADIENT_TEXT_ID}"),
    "tell-eyebrow": CheckInfo("대문자·넓은 자간 라벨 반복", WARN, f"{TELLS} {typo.EYEBROW_ID}, {KOREAN_TYPO} 영문 라벨"),
    "tell-emoji": CheckInfo("화면 글자의 이모지 3개 이상", WARN, f"{TELLS} {typo.EMOJI_ID}, references/writing.md 5절"),
}


@dataclass(frozen=True)
class Finding:
    level: str
    key: str
    message: str
    details: tuple = ()


@dataclass(frozen=True)
class Tag:
    name: str
    attrs: dict
    line: int
    in_head: bool


@dataclass(frozen=True)
class Block:
    """<script>나 <style>의 내용. code는 JS 주석을 지운 것(스타일은 원문 그대로)."""
    attrs: dict
    text: str
    code: str
    line: int
    in_head: bool


@dataclass(frozen=True)
class Document:
    text: str
    tags: tuple
    scripts: tuple
    styles: tuple
    line_map: tuple = ()
    files: tuple = ()  # 함께 읽은 로컬 CSS·JS의 (이름, 줄 수)
    missing: tuple = ()

    @property
    def line_count(self) -> int:
        if self.line_map:
            html_lines = max(line for label, line in self.line_map if label is None)
            return html_lines - (1 if self.text.endswith("\n") else 0)
        return self.text.count("\n") + (0 if self.text.endswith("\n") or not self.text else 1)

    def all_code(self) -> str:
        return "\n".join(block.code for block in self.scripts)

    def tags_named(self, *names: str) -> list:
        return [tag for tag in self.tags if tag.name in names]


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list = []
        self.blocks: list = []
        self._in_head = False
        self._open: dict | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        attr_map = {name.lower(): (value or "") for name, value in attrs}
        if tag == "head":
            self._in_head = True
        elif tag == "body":
            self._in_head = False
        line = self.getpos()[0]
        self.tags.append(Tag(tag, attr_map, line, self._in_head))
        if tag in ("script", "style"):
            self._open = {"name": tag, "attrs": attr_map, "line": line, "chunks": [], "data_line": None}

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self._in_head = False
        if self._open and tag == self._open["name"]:
            self.blocks.append((self._open, self._in_head))
            self._open = None

    def handle_data(self, data: str) -> None:
        if self._open is not None:
            if self._open["data_line"] is None:
                self._open["data_line"] = self.getpos()[0]
            self._open["chunks"].append(data)


def parse_document(text: str, base: Path | None = None) -> Document:
    """HTML을 읽는다. base(HTML이 있는 폴더)를 주면 연결된 로컬 CSS·JS도 제자리에 끼워 함께 본다."""
    if base is None:
        return _parse(text)
    bundle = bundle_assets(text, base)
    return replace(_parse(bundle.text), line_map=bundle.line_map, files=bundle.files, missing=bundle.missing)


def _parse(text: str) -> Document:
    collector = _Collector()
    collector.feed(text)
    collector.close()
    scripts, styles = [], []
    for info, in_head in collector.blocks:
        body = "".join(info["chunks"])
        line = info["data_line"] or info["line"]
        if info["name"] == "style":
            styles.append(Block(info["attrs"], body, body, line, in_head))
        elif not info["attrs"].get("src") and info["attrs"].get("type", "").lower() in JS_TYPES:
            scripts.append(Block(info["attrs"], body, strip_js_comments(body), line, in_head))
    return Document(text, tuple(collector.tags), tuple(scripts), tuple(styles))


def finding(key: str, message: str, details: list | tuple = (), level: str | None = None) -> list:
    return [Finding(level or CHECKS[key].level, key, message, tuple(details))]


def block_line(block: Block, offset: int) -> int:
    return block.line + line_of(block.code, offset) - 1


def code_hits(doc: Document, pattern: str, flags: int = 0) -> list:
    """모든 인라인 스크립트(주석 제외)에서 pattern이 나온 곳을 '행: 조각'으로 돌려준다."""
    hits = []
    for block in doc.scripts:
        for match in re.finditer(pattern, block.code, flags):
            hits.append(f"{block_line(block, match.start())}행: {match.group(0).strip()[:60]}")
    return hits


# ── 오류 검사 ──

def check_lang(doc: Document) -> list:
    html = doc.tags_named("html")
    lang = html[0].attrs.get("lang", "").strip().lower() if html else ""
    if lang == "ko" or lang.startswith("ko-"):
        return []
    return finding("lang", f'<html lang="ko">가 없습니다(지금: {lang or "없음"}).')


VIEWPORT_SETTING = re.compile(r"([\w-]+)\s*=\s*([^\s,;]+)")


def check_viewport(doc: Document) -> list:
    for tag in doc.tags_named("meta"):
        settings = dict(VIEWPORT_SETTING.findall(tag.attrs.get("content", "").lower()))
        if tag.attrs.get("name", "").lower() == "viewport" and settings.get("width") == "device-width":
            return []
    return finding("viewport", '<meta name="viewport" content="width=device-width, ...">가 없습니다.')


def is_remote(url: str) -> bool:
    return re.match(r"\s*(?:https?:)?//", url, re.IGNORECASE) is not None


def split_address(url: str) -> SplitResult:
    """urlsplit과 같다. 깨진 주소(`//[x`)는 빈 주소로 봐서 허용 목록에 들지 않게 한다."""
    try:
        return urlsplit(url.strip())
    except ValueError:
        return SplitResult("", "", "", "", "")


def is_allowed_remote(url: str) -> bool:
    parts = split_address(url)
    if parts.scheme != "https" or parts.netloc != JSDELIVR or parts.query or parts.fragment:
        return False
    if ".." in parts.path.split("/"):
        return False
    if parts.path.startswith(SWIPER_PREFIX):
        return parts.path.endswith((".css", ".js"))
    return parts.path.startswith(PRETENDARD_PREFIX) and parts.path.endswith(".css")


def is_allowed_hint(tag: Tag, url: str) -> bool:
    """허용 호스트에 미리 연결만 하는 <link>(파일은 받지 않는다)."""
    rels = set(tag.attrs.get("rel", "").lower().split())
    parts = split_address(url)
    return tag.name == "link" and bool(rels) and rels <= {"preconnect", "dns-prefetch"} and parts.netloc == JSDELIVR and parts.path in ("", "/")


def tag_urls(tag: Tag) -> list:
    urls = []
    for name in URL_ATTRS:
        value = tag.attrs.get(name, "")
        if name == "srcset":
            urls += [part.split()[0] for part in value.split(",") if part.split()]
        elif value:
            urls.append(value)
    return urls


def css_urls(css: str) -> list:
    """주석을 지운 CSS에서 url(...)과 @import 주소를 (위치, 주소)로 뽑는다."""
    masked = mask_css(css, mask_strings=False)
    pattern = r"""url\(\s*["']?([^"')\s]+)|@import\s+["']([^"']+)"""
    return [(m.start(), m.group(1) or m.group(2)) for m in re.finditer(pattern, masked, re.IGNORECASE)]


def check_external(doc: Document) -> list:
    bad = []
    for tag in doc.tags:
        if tag.name in RESOURCE_TAGS:
            bad += [f"{tag.line}행 <{tag.name}>: {url[:90]}" for url in tag_urls(tag)
                    if is_remote(url) and not is_allowed_remote(url) and not is_allowed_hint(tag, url)]
        if tag.attrs.get("style"):
            bad += [f"{tag.line}행 style 속성: {url[:90]}" for _, url in css_urls(tag.attrs["style"]) if is_remote(url) and not is_allowed_remote(url)]
    for block in doc.styles:
        bad += [f"{block_line(block, pos)}행 <style>: {url[:90]}" for pos, url in css_urls(block.text) if is_remote(url) and not is_allowed_remote(url)]
    if not bad:
        return []
    return finding("external", f"허용 목록(Swiper 12.2.0 css·js, Pretendard css) 밖의 외부 주소 {len(bad)}곳", bad)


def check_swiper_sri(doc: Document) -> list:
    problems = []
    for tag in doc.tags_named("link", "script"):
        url = tag.attrs.get("href") or tag.attrs.get("src") or ""
        if not is_remote(url) or "swiper" not in url.lower():
            continue
        missing = [name for name in ("integrity", "crossorigin") if name not in tag.attrs]
        if missing:
            problems.append(f"{tag.line}행 <{tag.name}>: {', '.join(missing)} 없음")
            continue
        expected = SWIPER_SRI.get(urlsplit(url).path.rsplit("/", 1)[-1])
        if is_allowed_remote(url) and expected and tag.attrs["integrity"].strip() != expected:
            problems.append(f"{tag.line}행 <{tag.name}>: integrity가 문서의 해시와 다릅니다(브라우저가 Swiper를 막습니다)")
    if not problems:
        return []
    return finding("swiper-sri", "Swiper를 무결성 검증 없이(또는 틀린 해시로) 불러옵니다.", problems)


def check_css_mode(doc: Document) -> list:
    hits = code_hits(doc, r"\bcssMode\s*:(?!\s*false\b)[^,}\n]*")
    return finding("css-mode", "cssMode를 켰습니다. 마우스 드래그가 동작하지 않습니다.", hits) if hits else []


def style_rules(doc: Document):
    for block in doc.styles:
        masked = mask_css(block.text)
        top_decls, rules, _ = parse_css(masked)
        yield block, masked, top_decls, rules


def check_hidden_rule(doc: Document) -> list:
    for _, _, _, rules in style_rules(doc):
        for rule in rules:
            pool = rule.children if rule.prelude.lower().startswith("@layer") else (rule,)
            for item in pool:
                if "[hidden]" not in split_selectors(item.prelude):
                    continue
                if any(d.prop == "display" and re.sub(r"\s+", "", d.value.lower()) == "none!important" for d in item.declarations):
                    return []
    return finding("hidden-rule", "전역 [hidden] { display: none !important; } 규칙이 없습니다.")


def check_reduced_motion(doc: Document) -> list:
    in_css = any("prefers-reduced-motion" in mask_css(block.text) for block in doc.styles)
    if in_css or "prefers-reduced-motion" in doc.all_code():
        return []
    return finding("reduced-motion", "prefers-reduced-motion 대응이 CSS에도 JS에도 없습니다.")


def check_css_colors(doc: Document) -> list:
    hits = []
    for block, masked, top_decls, rules in style_rules(doc):
        pairs = [("(규칙 밖)", decl) for decl in top_decls] + list(iter_value_declarations(rules))
        for selector, decl in pairs:
            for color in find_colors(decl.value, decl.prop):
                line = block.line + line_of(masked, decl.offset) - 1
                hits.append(f"{line}행 {selector[:50]} {{ {decl.prop}: … }} → {color}")
    if not hits:
        return []
    return finding("css-color", f"토큰 블록(:root, :root[data-theme=\"dark\"], 다크 미디어쿼리의 :root) 밖에 색 리터럴 {len(hits)}곳", hits)


def inline_style_colors(style: str) -> list:
    top_decls, _, _ = parse_css(mask_css(style))
    return [color for decl in top_decls for color in find_colors(decl.value, decl.prop)]


def paint_colors(value: str) -> list:
    lowered = value.strip().lower()
    if lowered in SAFE_PAINT or lowered.startswith(("url(", "var(")):
        return []
    return find_colors(value) or [value.strip()]


JS_COLOR_PATTERNS = (
    (r"""\b(?:fill|stroke|stop-color)\s*=\s*\\?["']([^"'\\]*)""", paint_colors),
    (r"""setAttribute\(\s*["'](?:fill|stroke|stop-color)["']\s*,\s*["'`]([^"'`]*)""", paint_colors),
    (r"""\bstyle\s*=\s*\\?["']([^"'\\]*)""", inline_style_colors),
    (r"""setAttribute\(\s*["']style["']\s*,\s*["'`]([^"'`]*)""", inline_style_colors),
    (r"""\.style\.(?:[a-zA-Z]+\s*=|setProperty\(\s*["'][^"']+["']\s*,)\s*["'`]([^"'`]*)""", find_colors),
)


def check_inline_colors(doc: Document) -> list:
    hits = []
    for tag in doc.tags:
        hits += [f"{tag.line}행 <{tag.name} style>: {color}" for color in inline_style_colors(tag.attrs.get("style", ""))]
        for name in PAINT_ATTRS:
            if name in tag.attrs:
                hits += [f"{tag.line}행 <{tag.name} {name}>: {color}" for color in paint_colors(tag.attrs[name])]
    for block in doc.scripts:
        for pattern, finder in JS_COLOR_PATTERNS:
            for match in re.finditer(pattern, block.code):
                hits += [f"{block_line(block, match.start())}행 스크립트가 만드는 {match.group(0)[:20]}…: {c}" for c in finder(match.group(1))]
    if not hits:
        return []
    ordered = sorted(hits, key=lambda hit: int(hit.split("행", 1)[0]))
    return finding("inline-color", f"인라인 style·SVG 칠 속성·스크립트에 색 리터럴 {len(hits)}곳(토큰 클래스로 칠해야 합니다)", ordered)


def check_local_addresses(doc: Document) -> list:
    hits = [f"{line_of(doc.text, m.start())}행: {m.group(0)}" for m in re.finditer(r"\blocalhost\b|127\.0\.0\.|\bfile:", doc.text, re.IGNORECASE)]
    return finding("local-address", f"이 PC에서만 열리는 주소가 {len(hits)}곳 있습니다.", hits) if hits else []


def check_asset_missing(doc: Document) -> list:
    hits = [f"{line}행: {url}" for line, url in doc.missing]
    return finding("asset-missing", f"연결한 로컬 CSS·JS 파일 {len(hits)}개를 읽지 못했습니다(없거나, 시안 폴더 밖이거나, UTF-8이 아니거나, 너무 큽니다).", hits) if hits else []


def check_h1(doc: Document) -> list:
    lines = [f"{tag.line}행" for tag in doc.tags_named("h1")]
    return [] if len(lines) == 1 else finding("h1", f"<h1>이 {len(lines)}개입니다. 정확히 1개여야 합니다.", lines)


def check_landmarks(doc: Document) -> list:
    present = {tag.name for tag in doc.tags}
    missing = [name for name in LANDMARKS if name not in present]
    return finding("landmarks", f"시맨틱 태그가 빠졌습니다: {', '.join(missing)}") if missing else []


def check_lines(doc: Document) -> list:
    count = doc.line_count
    if doc.files:
        long = [(name, lines) for name, lines in (("HTML", count), *doc.files) if lines > SPLIT_FILE_LIMIT]
        level = ERROR if any(lines > HARD_LINE_LIMIT for _, lines in long) else None
        message = f"{SPLIT_FILE_LIMIT}줄을 넘는 파일이 {len(long)}개 있습니다(여러 파일 시안은 파일마다 셉니다. {HARD_LINE_LIMIT:,}줄을 넘으면 오류)."
        return finding("lines", message, [f"{name} {lines}줄" for name, lines in long], level=level) if long else []
    if count > HARD_LINE_LIMIT:
        return finding("lines", f"{count}줄입니다. {HARD_LINE_LIMIT:,}줄을 넘으면 오류입니다.", level=ERROR)
    if count > SOFT_LINE_LIMIT:
        return finding("lines", f"{count}줄입니다. {SOFT_LINE_LIMIT:,}줄 상한(보통 1,100~1,400줄)을 넘었습니다.")
    return []


def check_forbidden_words(doc: Document, words: list) -> list:
    lowered = doc.text.lower()
    hits = []
    for word in words:
        position = lowered.find(word.lower())
        if position >= 0:
            hits.append(f'"{word}" {lowered.count(word.lower())}곳(처음 {line_of(doc.text, position)}행)')
    return finding("forbid", f"금지 단어 {len(hits)}개가 들어 있습니다.", hits) if hits else []


# ── 주의 검사 ──

NEW_SWIPER = r"\bnew\s+(?:(?:window|global|globalThis|self)\.)?Swiper\s*\("
SWIPER_GUARD = r"typeof\s*\(?\s*(?:(?:window|global|globalThis|self)\.)?Swiper\b|!\s*window\.Swiper\b|\bwindow\.Swiper\s*[!=]==?\s*undefined|[\"']Swiper[\"']\s+in\s+window"


# 슬라이더가 있다는 흔적: Swiper 마크업, 또는 직접 만든 슬라이더 클래스.
# 머리의 Swiper 링크는 흔적이 아니다(링크만 걸고 슬라이더를 안 둔 쪽이 규칙에 맞다). 폼 요소의 클래스(range-slider 등)도 뺀다.
_NOT_FORM_TAG = r"<(?!(?:input|label|select|textarea)\b)[a-z][^>]*?"
SLIDER_MARKUP = (
    r"data-slider\s*=|" + _NOT_FORM_TAG
    + r"""\bclass\s*=\s*["'][^"']*\b(?:swiper|slider|carousel|slideshow)\b"""
)


def check_swiper_dcl(doc: Document) -> list:
    code = doc.all_code()
    if not re.search(NEW_SWIPER, code):
        # 규칙은 "슬라이더가 있으면 Swiper"라는 조건부이므로, 슬라이더가 없는 구성은 통과다.
        if not re.search(SLIDER_MARKUP, doc.text, re.IGNORECASE):
            return []
        return finding("swiper-dcl", "슬라이더 마크업이 있는데 new Swiper 호출이 없습니다. 슬라이더를 Swiper로 만들지 않았습니다.")
    if re.search(r"addEventListener\(\s*[\"'`]DOMContentLoaded[\"'`]", code):
        return []
    return finding("swiper-dcl", "new Swiper가 DOMContentLoaded 안에서 호출되지 않습니다(defer된 Swiper보다 먼저 실행됩니다).", code_hits(doc, NEW_SWIPER))


def check_swiper_guard(doc: Document) -> list:
    code = doc.all_code()
    if not re.search(NEW_SWIPER, code) or re.search(SWIPER_GUARD, code):
        return []
    return finding("swiper-guard", "typeof Swiper === 'undefined' 가드가 없습니다(CDN 실패 시 스크립트 전체가 멈춥니다).")


THEME_CODE = r"dataset\.theme|data-theme"
THEME_SET = r"""dataset\.theme\s*=[^=]|setAttribute\(\s*["']data-theme["']"""
THEME_WORDS = re.compile(r"다크|라이트|테마|dark|theme", re.IGNORECASE)


def check_theme_init(doc: Document) -> list:
    if any(block.in_head and LATE_ATTR not in block.attrs and re.search(THEME_CODE, block.code) for block in doc.scripts):
        return []
    return finding("theme-init", "<head>에 data-theme를 정하는 스크립트가 없습니다(인라인, 또는 defer 없이 부르는 파일. 다크 사용자에게 첫 화면이 번쩍입니다).")


def is_theme_button(tag: Tag) -> bool:
    if tag.name != "button":
        return False
    if any("theme" in name for name in tag.attrs):
        return True
    return any(THEME_WORDS.search(tag.attrs.get(name, "")) for name in ("aria-label", "title", "class"))


def runs_after_load(block) -> bool:
    """첫 화면을 정하는 <head> 스크립트가 아니라, 누르면 동작하는 코드가 있을 수 있는 스크립트인가."""
    if not block.in_head or LATE_ATTR in block.attrs:
        return True
    return BUNDLED_ATTR in block.attrs and "addEventListener" in block.code


def check_theme_toggle(doc: Document) -> list:
    missing = []
    if not any(runs_after_load(block) and re.search(THEME_SET, block.code) for block in doc.scripts):
        missing.append("본문 스크립트에 data-theme를 바꾸는 코드가 없습니다")
    if not any(is_theme_button(tag) for tag in doc.tags) and "data-theme-toggle" not in doc.all_code():
        missing.append("다크 토글 버튼(<button data-theme-toggle> 또는 aria-label에 '다크/테마')이 없습니다")
    return finding("theme-toggle", "다크 토글이 없거나 동작 코드가 없습니다.", missing) if missing else []


def check_inner_html(doc: Document) -> list:
    hits = code_hits(doc, r"\b(?:innerHTML|outerHTML|insertAdjacentHTML)\b")
    return finding("inner-html", f"innerHTML 계열을 {len(hits)}곳에서 씁니다. 글자는 textContent로 넣습니다.", hits) if hits else []


def check_console_log(doc: Document) -> list:
    hits = code_hits(doc, r"\bconsole\.log\s*\(")
    return finding("console-log", f"console.log가 {len(hits)}곳 남아 있습니다.", hits) if hits else []


def check_img_alt(doc: Document) -> list:
    hits = [f"{tag.line}행 <img>" for tag in doc.tags_named("img") if "alt" not in tag.attrs]
    for block in doc.scripts:
        for match in re.finditer(r"<img\b[^>]*>", block.code, re.IGNORECASE):
            if not re.search(r"\balt\s*=", match.group(0)):
                hits.append(f"{block_line(block, match.start())}행 스크립트가 만드는 <img>")
    return finding("img-alt", f"alt가 없는 img가 {len(hits)}개 있습니다.", hits) if hits else []


COLOR_SCHEME = re.compile(r"(?<![\w-])color-scheme\s*:")
MIN_FONT_PX = 12.0


def check_color_scheme(doc: Document) -> list:
    if any(COLOR_SCHEME.search(masked) for _, masked, _, _ in style_rules(doc)):
        return []
    return finding("color-scheme", "color-scheme 선언이 없습니다(다크에서 스크롤바·선택 상자·체크 같은 브라우저 기본 부품이 밝게 남습니다).")


def has_dark_media_tokens(rules) -> bool:
    """@media (prefers-color-scheme: dark) 안에 :root 계열 선택자로 사용자 정의 속성(--x)을 다시 정의한 규칙이 있는가."""
    for rule in rules:
        squeezed = re.sub(r"\s+", "", rule.prelude.lower())
        if squeezed.startswith("@media") and "prefers-color-scheme:dark" in squeezed:
            if any(is_token_selector(child.prelude) and any(d.prop.startswith("--") for d in child.declarations) for child in rule.children):
                return True
        if has_dark_media_tokens(rule.children):
            return True
    return False


def check_theme_meta(doc: Document) -> list:
    """JS가 꺼져도 다크 사용자에게 어두운 화면과 맞는 주소창 색이 나오게 하는 머리 구성."""
    metas = [tag.attrs for tag in doc.tags_named("meta")]
    missing = []
    if not any(m.get("name", "").lower() == "color-scheme" and {"light", "dark"} <= set(m.get("content", "").lower().split()) for m in metas):
        missing.append('<meta name="color-scheme" content="light dark">가 없습니다')
    medias = [re.sub(r"\s+", "", m.get("media", "").lower()) for m in metas if m.get("name", "").lower() == "theme-color"]
    for scheme in ("light", "dark"):
        if not any(f"prefers-color-scheme:{scheme}" in media for media in medias):
            missing.append(f'media="(prefers-color-scheme: {scheme})"가 붙은 <meta name="theme-color">가 없습니다')
    if not any(has_dark_media_tokens(rules) for _, _, _, rules in style_rules(doc)):
        missing.append("@media (prefers-color-scheme: dark) 안에 :root 다크 토큰을 다시 정의한 블록이 없습니다(prefers-color-scheme)")
    return finding("theme-meta", "머리의 테마 구성이 빠졌습니다(JS가 꺼진 다크 사용자에게 라이트 화면이 보이고 주소창 색이 테마와 어긋납니다).", missing) if missing else []


def is_small_size(value: str) -> bool:
    """font-size 값이 숫자 하나로 12px(0.75rem) 미만이면 참. 0, var(), clamp() 같은 동적 값은 판정하지 않는다."""
    size = typo.simple_size_px(value)
    return size is not None and 0 < size < MIN_FONT_PX


EM_UNIT = re.compile(r"\d\s*em\b", re.IGNORECASE)
EM_NOTE = " (em 은 부모 크기를 몰라 16px 기준으로 셌습니다. 부모가 크면 실제로는 더 큽니다. 크기는 rem 으로 둡니다)"


def check_small_text(doc: Document) -> list:
    hits = []
    for block, masked, top_decls, rules in style_rules(doc):
        pairs = [("(규칙 밖)", decl) for decl in top_decls] + list(iter_value_declarations(rules))
        for selector, decl in pairs:
            if decl.prop == "font-size" and is_small_size(decl.value):
                note = EM_NOTE if EM_UNIT.search(decl.value) else ""
                hits.append(f"{block.line + line_of(masked, decl.offset) - 1}행 {selector[:50]} → {decl.value.strip()}{note}")
    return finding("small-text", f"12px 미만 글자가 {len(hits)}곳 있습니다(읽기 어렵고 접근성 기준에 걸립니다).", hits) if hits else []


def check_form_label(doc: Document) -> list:
    problems = a11y.form_label_problems(doc.text)
    return finding("form-label", f"레이블이 없는 폼 입력이 {len(problems)}개 있습니다.", problems) if problems else []


def check_icon_name(doc: Document) -> list:
    problems = a11y.icon_name_problems(doc.text)
    return finding("icon-name", f"이름이 없는 아이콘 버튼·링크가 {len(problems)}개 있습니다(aria-label이나 sr-only 글자를 둡니다).", problems) if problems else []


def check_form_consent(doc: Document) -> list:
    problems = a11y.consent_form_problems(doc.text)
    return finding("form-consent", f"개인정보를 받는 폼 {len(problems)}개에 필수 입력이나 동의 체크박스가 빠졌습니다.", problems) if problems else []


def check_tabpanel_empty(doc: Document) -> list:
    problems = a11y.empty_tab_panel_problems(doc.text)
    return finding("tabpanel-empty", f"글자도 자식 요소도 없는 탭 패널이 {len(problems)}개 있습니다(JS가 꺼지거나 실패하면 빈 탭이 됩니다).", problems) if problems else []


def check_skip_link(doc: Document) -> list:
    problems = a11y.skip_link_problems(doc.text, doc.tags)
    return finding("skip-link", problems[0], problems[1:]) if problems else []


def check_meta_description(doc: Document) -> list:
    if a11y.has_meta_description(doc.tags):
        return []
    return finding("meta-description", '내용이 있는 <meta name="description">이 없습니다.')


PAUSE_WORDS = re.compile(r"일시\s*정지|정지|재생|pause|play", re.IGNORECASE)


def check_autoplay_pause(doc: Document) -> list:
    code = doc.all_code()
    if not re.search(r"\bautoplay\s*:(?!\s*false\b)", code):
        return []
    in_code = re.search(r"autoplay\.(?:stop|start|pause|resume)\s*\(", code)
    in_markup = any(tag.name == "button" and any(PAUSE_WORDS.search(v) for v in tag.attrs.values()) for tag in doc.tags)
    if not in_code and not in_markup:
        return finding("autoplay-pause", "자동 재생 슬라이더가 있는데 일시정지/재생 버튼 흔적이 없습니다.")
    if re.search(r"autoplay\.(?:pause|resume)\s*\(", code) and not re.search(r"autoplay\.stop\s*\(", code):
        return finding("autoplay-pause", "일시정지 버튼이 pause()/resume()을 씁니다. pauseOnMouseEnter와 함께 쓰면 마우스를 치울 때 다시 재생됩니다(stop()/start()를 씁니다).")
    return []


def check_data_section(doc: Document) -> list:
    if any("data-section" in tag.attrs for tag in doc.tags):
        return []
    return finding("data-section", "data-section 속성이 하나도 없습니다(QA가 구역을 찾지 못합니다).")


def check_dialog_drawer(doc: Document) -> list:
    missing = []
    if not doc.tags_named("dialog"):
        missing.append("<dialog> 요소가 없습니다")
    if not re.search(r"\bshowModal\s*\(", doc.all_code()):
        missing.append("showModal() 호출이 없습니다")
    return finding("dialog-drawer", "모바일 사이드메뉴가 <dialog> + showModal()이 아닙니다.", missing) if missing else []


def check_long_swipes(doc: Document) -> list:
    code = doc.all_code()
    if not re.search(NEW_SWIPER, code) or "longSwipesRatio" in code:
        return []
    return finding("long-swipes", "Swiper 공통 옵션에 longSwipesRatio가 없습니다(기본값 0.5는 천천히 밀면 되돌아갑니다).")


SLOW_TRANSITION = re.compile(r"(?<![\w-])(?:all|(?:min-|max-)?(?:width|height)|top|left|right|bottom|margin(?:-[\w]+)*|padding(?:-[\w]+)*|font-size|(?:row-|column-)?gap|inset(?:-[\w]+)*|grid-template-(?:rows|columns))(?![\w-])", re.IGNORECASE)
TIME_FIRST = re.compile(r"^\s*\.?\d[\d.]*m?s\b", re.IGNORECASE)
GLOBAL_ROOTS = frozenset({"html", ":root", "body"})


def check_motion_props(doc: Document) -> list:
    """transition에 all이나 레이아웃 속성을 걸거나 html·:root·body에 scrollbar-gutter: stable을 건 곳."""
    hits = []
    for decl in typo.collect_declarations(doc.styles):
        if decl.prop in ("transition", "transition-property"):
            names = sorted({m.group(0).lower() for m in SLOW_TRANSITION.finditer(decl.value)})
            if decl.prop == "transition" and any(TIME_FIRST.match(item) for item in re.split(r",(?![^()]*\))", decl.value)):
                names = sorted({*names, "all(속성 이름 없이 시간부터 씀)"})
            if names:
                hits.append(f"transition에 {', '.join(names)}: {decl.describe()}")
        elif decl.prop == "scrollbar-gutter" and "stable" in decl.value.lower() and GLOBAL_ROOTS & {p.lower() for p in typo.selectors_of(decl)}:
            hits.append(f"전역 scrollbar-gutter: {decl.describe()}")
    if not hits:
        return []
    return finding("motion-props", f"움직임 속성 규칙을 어긴 곳이 {len(hits)}곳 있습니다(전환은 transform·opacity·clip-path·색만, 전역 scrollbar-gutter는 쓰지 않습니다).", hits)


KEYBOARD_ON = r"\bkeyboard\s*:\s*(?:true\b|\{[^}]*\benabled\s*:\s*true\b)"


def check_swiper_options(doc: Document) -> list:
    """목록 슬라이더의 slideRole 옵션과, 모든 슬라이더를 함께 넘기는 keyboard.enabled 금지."""
    found = []
    list_wrappers = [tag for tag in doc.tags_named("ul") if "swiper-wrapper" in tag.attrs.get("class", "").split()]
    if list_wrappers and not re.search(r"\bslideRole\b", doc.all_code()):
        found.append(f"{list_wrappers[0].line}행 ul.swiper-wrapper가 있는데 스크립트에 a11y: {{ slideRole: 'listitem' }}이 없습니다")
    found += [f"keyboard 옵션을 켰습니다 {hit}" for hit in code_hits(doc, KEYBOARD_ON)]
    if not found:
        return []
    return finding("swiper-options", "Swiper 옵션 규칙을 어긴 곳이 있습니다(목록 의미가 group에 덮이거나, 화면의 모든 슬라이더가 함께 넘어갑니다).", found)


UNOBSERVE_REACH = 400
REVEAL_WORDS = re.compile(r"is-visible|reveal")


def reveal_unobserve_hits(doc: Document) -> list:
    """숫자 올리기·지연 로딩 관찰자의 unobserve는 정상이라, 호출 앞 400자 안에 is-visible·reveal이 있는 것만 센다."""
    hits = []
    for block in doc.scripts:
        for match in re.finditer(r"\bunobserve\s*\(", block.code):
            if REVEAL_WORDS.search(block.code[max(0, match.start() - UNOBSERVE_REACH):match.start()]):
                hits.append(f"{block_line(block, match.start())}행: {match.group(0).strip()[:60]}")
    return hits


def check_reveal_rules(doc: Document) -> list:
    """한 번만 재생하는 unobserve, 레이어를 상시 잡는 will-change, 드래그를 막는 Swiper의 .reveal, 첫 화면의 .reveal."""
    hits = [f"스크립트 {hit}" for hit in reveal_unobserve_hits(doc)]
    hits += [f"will-change: {d.describe()}" for d in typo.collect_declarations(doc.styles) if d.prop == "will-change"]
    for element in index_classes(doc.text).elements:
        if "reveal" not in element.classes:
            continue
        if "swiper" in element.classes:
            hits.append(f"{element.line}행 Swiper 컨테이너에 .reveal")
        if element.section in REVEAL_FREE_SECTIONS:
            hits.append(f"{element.line}행 {element.section}의 <{element.tag}>에 .reveal")
    if not hits:
        return []
    return finding("reveal-rules", f"스크롤 등장 연출의 금지 규칙을 어긴 곳이 {len(hits)}곳 있습니다(양방향 재생이 깨지거나, 첫 화면이 비거나, 슬라이더가 안 끌립니다).", hits)


def check_use_paint(doc: Document) -> list:
    """부르는 쪽 조상으로 고른 규칙은 <use>가 그린 사본에 닿지 않는다(check_html_svg.py)."""
    hits = svg.unreachable_paint(doc.text, doc.styles, doc.scripts)
    if not hits:
        return []
    return finding("use-paint", f"<symbol>·<defs> 안의 도형에 닿지 않는 칠 규칙이 {len(hits)}개 있습니다(그림이 검게 나올 수 있습니다). 도형의 클래스를 바로 칠하고, 자리마다 다른 색은 부르는 쪽에 CSS 변수로 줍니다.", hits)


def check_typography(doc: Document) -> list:
    """한글 타이포·AI 기본값 패턴 항목(check_html_typo.py)."""
    return [item for key, message, extra in typo.typography_problems(doc.styles, doc.text) for item in finding(key, message, extra)]


STATIC_CHECKS = (
    check_lang, check_viewport, check_external, check_swiper_sri, check_css_mode, check_hidden_rule,
    check_reduced_motion, check_css_colors, check_inline_colors, check_local_addresses, check_asset_missing, check_h1, check_landmarks,
    check_lines, check_swiper_dcl, check_swiper_guard, check_theme_init, check_theme_toggle, check_theme_meta, check_inner_html,
    check_console_log, check_img_alt, check_color_scheme, check_small_text,
    check_form_label, check_form_consent, check_tabpanel_empty, check_icon_name, check_skip_link, check_meta_description,
    check_autoplay_pause, check_data_section, check_dialog_drawer, check_long_swipes, check_swiper_options, check_motion_props, check_reveal_rules, check_use_paint, check_typography,
)


def run_static(doc: Document, forbid_words: list | None) -> list:
    found = [item for check in STATIC_CHECKS for item in check(doc)]
    if forbid_words is None:
        found += finding("forbid", "--forbid-file을 주지 않아 금지 단어(실제 상표·상호) 검사를 건너뛰었습니다.", level=UNVERIFIED)
    else:
        found += check_forbidden_words(doc, forbid_words)
    if not doc.line_map:
        return found
    return [replace(item, details=tuple(relocate(detail, doc.line_map) for detail in item.details)) if item.key != "asset-missing" else item for item in found]


# ── 보고 ──

def title_of(key: str) -> str:
    info = CHECKS.get(key) or BROWSER_CHECKS.get(key)
    return info.title if info else key


def basis_of(key: str) -> str:
    info = CHECKS.get(key) or BROWSER_CHECKS.get(key)
    return info.basis if info else ""


def summary_line(found: list) -> str:
    counts = {level: sum(1 for item in found if item.level == level) for level in (ERROR, WARN, UNVERIFIED)}
    return f"오류 {counts[ERROR]}개, 주의 {counts[WARN]}개, 미검증 {counts[UNVERIFIED]}개"


def browser_line(found: list, browser_ran: bool, engine: str = DEFAULT_ENGINE) -> str:
    """브라우저 검사가 실제로 돌았는지 한 줄로 알린다(출력만 보고 판단할 수 있게)."""
    if not browser_ran:
        return "브라우저 검사: 실행 안 함(--browser를 주지 않았습니다)"
    levels = [item.level for item in found if item.key in BROWSER_CHECKS]
    unverified = levels.count(UNVERIFIED)
    failed = len(levels) - unverified
    total = len(BROWSER_CHECKS)
    name = "" if engine == DEFAULT_ENGINE else f"({engine})"
    return f"브라우저 검사{name}: 실행함({total}항목 중 통과 {total - len(levels)}, 실패 {failed}, 미검증 {unverified})"


def format_text(path: Path, doc: Document, found: list, browser_ran: bool = False, engine: str = DEFAULT_ENGINE) -> list:
    out = [f"검사 대상: {path} ({doc.line_count}줄)", browser_line(found, browser_ran, engine)]
    if doc.files:
        out.append("함께 읽은 파일: " + ", ".join(f"{name} ({lines}줄)" for name, lines in doc.files))
    for level in (ERROR, WARN, UNVERIFIED):
        for item in (entry for entry in found if entry.level == level):
            out.append(f"[{level}] {title_of(item.key)}: {item.message}")
            out += [f"    - {detail}" for detail in item.details[:MAX_SHOWN_DETAILS]]
            if len(item.details) > MAX_SHOWN_DETAILS:
                out.append(f"    - … 외 {len(item.details) - MAX_SHOWN_DETAILS}곳(--json에 전부 있습니다)")
    out.append(summary_line(found))
    return out


def format_json(path: Path, doc: Document, found: list) -> list:
    items = [
        {"level": item.level, "key": item.key, "title": title_of(item.key), "basis": basis_of(item.key),
         "message": item.message, "details": list(item.details)}
        for item in found
    ]
    counts = {name: sum(1 for item in found if item.level == level) for name, level in (("errors", ERROR), ("warnings", WARN), ("unverified", UNVERIFIED))}
    payload = {"file": str(path), "lines": doc.line_count, **counts, "findings": items}
    return [json.dumps(payload, ensure_ascii=False), summary_line(found)]


def read_text(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise SystemExit(f"{what} 읽기 실패: {path} ({error.__class__.__name__}: {error})") from error


def read_forbid_words(path: Path) -> list:
    lines = read_text(path, "금지 단어 파일").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="HTML 시안 검사(정적 검사 + 선택적 브라우저 검사)")
    parser.add_argument("file", type=Path, help="검사할 .html 파일")
    parser.add_argument("--browser", action="store_true", help="Playwright가 있으면 브라우저로 열어 동작을 검사한다")
    parser.add_argument("--engine", choices=ENGINES, help="--browser 가 열 브라우저 엔진(기본 chromium, 사파리는 webkit)")
    parser.add_argument("--json", action="store_true", help="첫 줄에 결과 JSON(한 줄), 마지막 줄에 요약을 출력한다")
    parser.add_argument("--forbid-file", type=Path, help="줄마다 금지 단어 하나가 적힌 파일(# 줄은 주석)")
    return parser


def main(argv: list | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.engine and not args.browser:
        parser.error("--engine 은 --browser 와 함께 씁니다.")
    engine = args.engine or DEFAULT_ENGINE
    try:
        doc = parse_document(read_text(args.file, "HTML 파일"), args.file.parent)
        forbid_words = read_forbid_words(args.forbid_file) if args.forbid_file else None
    except SystemExit as stop:
        print(stop.code)
        print("검사를 하지 못했습니다(종료 코드 2).")
        return 2
    found = run_static(doc, forbid_words)
    if args.browser:
        found += [Finding(*result) for result in run_browser_checks(args.file.resolve(), engine)]
    else:
        found += [Finding(UNVERIFIED, key, "--browser 없이 실행해 브라우저 검사를 하지 않았습니다.") for key in BROWSER_CHECKS]
    lines = format_json(args.file, doc, found) if args.json else format_text(args.file, doc, found, args.browser, engine)
    print("\n".join(lines))
    return 1 if any(item.level == ERROR for item in found) else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
