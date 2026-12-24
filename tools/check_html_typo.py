"""check_html.py가 쓰는 한글 타이포·AI 기본값 패턴 정적 검사 모음. 표준 라이브러리만 쓴다.

근거 문서: references/korean-typography.md(값), references/ai-tells.md(패턴 번호).
모든 검사는 주의(WARN) 등급이다. 코드로 확실히 판정할 수 있는 좁은 형태만 보고, 동적 값(var(), calc(), clamp())은 판정하지 않는다.

각 검사는 Problem 튜플을 돌려준다. 빈 튜플이면 통과다. check_html.py가 등록표(CHECKS)의 제목·근거를 붙여 보고한다.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from functools import partial
from typing import Callable, Iterable, NamedTuple, Protocol

from check_html_a11y import mask_blocks
from check_html_classes import ClassIndex, index_classes, simple_class, subject_of
from check_html_css import iter_declarations, line_of, mask_css, parse_css, split_selectors

# ai-tells.md 번호. 메시지와 등록표가 같은 값을 쓴다.
EYEBROW_ID = "TY-2·KR-4"
GRADIENT_TEXT_ID = "TY-3"
EMOJI_ID = "IC-1"
KEEP_ALL_ID = "KR-2"
ITALIC_ID = "KR-3"
LINE_HEIGHT_ID = "KR-5"

TOP_LEVEL = "(규칙 밖)"
BASE_PX = 16.0
MIN_INPUT_PX = 16.0
MIN_BODY_LINE_HEIGHT = 1.5
MIN_EYEBROW_EM, MIN_EYEBROW_PX = 0.08, 1.0
EYEBROW_LIMIT = 3
EMOJI_LIMIT = 3
SHOWN_VALUE = 50

SIMPLE_SIZE = re.compile(r"^\s*(\d*\.?\d+)\s*(px|rem|em)?\s*(?:!important)?\s*$", re.IGNORECASE)
UNITLESS = re.compile(r"^\s*(\d*\.?\d+)\s*(?:!important)?\s*$")
FONT_LINE_HEIGHT = re.compile(r"/\s*(\d*\.?\d+)(?![\w%.(])")
TRACKING = re.compile(r"^\s*(\d*\.?\d+)\s*(em|rem|px)\s*(?:!important)?\s*$", re.IGNORECASE)
KEEP_ALL = re.compile(r"^\s*keep-all\b", re.IGNORECASE)
ITALIC = re.compile(r"^\s*(?:italic|oblique)\b", re.IGNORECASE)
NORMAL = re.compile(r"^\s*normal\b", re.IGNORECASE)
UPPERCASE = re.compile(r"^\s*uppercase\b", re.IGNORECASE)
CLIP_TEXT = re.compile(r"(?<![\w-])text(?![\w-])", re.IGNORECASE)
LANG_ARG = re.compile(r":lang\(\s*([\w-]+)", re.IGNORECASE)
FORM_CONTROL = re.compile(r"(?<![\w.#:-])(?:input|select|textarea)(?![\w-])", re.IGNORECASE)
ATTRIBUTE = re.compile(r"\[[^\]]*\]")
TAG = re.compile(r"<[^>]*>")
HANGUL = re.compile(r"[가-힣]")
NO_MARKUP = ClassIndex()
NATIVE_ITALIC_TAGS = frozenset({"em", "i", "cite", "address"})
HEADING_TAGS = frozenset({"h1", "h2", "h3"})
MIN_HEADING_LINE_HEIGHT = 1.15
TAG_ONLY = re.compile(r"^[a-zA-Z][\w-]*$")
UNIVERSAL = re.compile(r"(?<![\w-])\*(?![=\w-])")
BODY_SELECTORS = frozenset({"body", "html", ":root", "p"})
CLIP_PROPS = frozenset({"background-clip", "-webkit-background-clip"})
FONT_PROPS = frozenset({"font-family", "font"})
FONT_TOKEN = re.compile(r"font|serif|family|myeongjo|myungjo", re.IGNORECASE)
SERIF_FAMILY = re.compile(
    r"(?<!sans)(?<!sans[\s-])serif(?!\w)|my[eu]o?ngjo|batang|gungsuh|georgia(?!n)|\btimes\b|garamond|playfair|bodoni|didot"
    r"|baskerville|palatino|hahmlet|maru\s?buri|song\s?myung|명조|바탕|궁서|마루\s?부리|송명",
    re.IGNORECASE,
)
GENERIC_SERIF = re.compile(r"(?<![\w\"'-])(?:ui-)?serif\s*(?:!\s*important\s*)?$", re.IGNORECASE)
OUTER_COMMA = re.compile(r",(?![^()]*\))")  # clamp()·var() 안의 쉼표는 나누지 않는다
TOKEN_NAME = re.compile(r"--[\w-]+")

# 이모지로 기본 표시되는 BMP 문자(Emoji_Presentation=Yes)와 보조 평면의 그림 문자 범위.
# ★(U+2605)·✓(U+2713)·→ 같은 단순 기호는 글자로 기본 표시되므로 세지 않는다(뒤에 U+FE0F가 붙으면 센다).
_BMP_EMOJI_RANGES = (
    (0x231A, 0x231B), (0x23E9, 0x23EC), (0x23F0, 0x23F0), (0x23F3, 0x23F3), (0x25FD, 0x25FE), (0x2614, 0x2615),
    (0x2648, 0x2653), (0x267F, 0x267F), (0x2693, 0x2693), (0x26A1, 0x26A1), (0x26AA, 0x26AB), (0x26BD, 0x26BE),
    (0x26C4, 0x26C5), (0x26CE, 0x26CE), (0x26D4, 0x26D4), (0x26EA, 0x26EA), (0x26F2, 0x26F3), (0x26F5, 0x26F5),
    (0x26FA, 0x26FA), (0x26FD, 0x26FD), (0x2705, 0x2705), (0x270A, 0x270B), (0x2728, 0x2728), (0x274C, 0x274C),
    (0x274E, 0x274E), (0x2753, 0x2755), (0x2757, 0x2757), (0x2795, 0x2797), (0x27B0, 0x27B0), (0x27BF, 0x27BF),
    (0x2B1B, 0x2B1C), (0x2B50, 0x2B50), (0x2B55, 0x2B55),
)
BMP_EMOJI = frozenset(code for low, high in _BMP_EMOJI_RANGES for code in range(low, high + 1))
EMOJI_RANGES = (
    (0x1F004, 0x1F004), (0x1F0CF, 0x1F0CF), (0x1F18E, 0x1F19A), (0x1F200, 0x1F251), (0x1F300, 0x1F64F),
    (0x1F680, 0x1F6FF), (0x1F7E0, 0x1F7FF), (0x1F900, 0x1F9FF), (0x1FA70, 0x1FAFF),
)
SKIN_TONES = (0x1F3FB, 0x1F3FF)
REGIONAL = (0x1F1E6, 0x1F1FF)
ZWJ, VS16, KEYCAP = "‍", "️", "⃣"


class StyleLike(Protocol):
    text: str
    line: int


class Problem(NamedTuple):
    key: str
    message: str
    details: tuple = ()


@dataclass(frozen=True)
class CssDecl:
    line: int
    selector: str
    prop: str
    value: str
    in_token: bool
    raw: str = ""  # 문자열을 가리지 않은 값. 따옴표 안의 글꼴 이름을 읽을 때만 쓴다

    def describe(self) -> str:
        return f"{self.line}행 {self.selector[:SHOWN_VALUE]} → {self.value.strip()[:SHOWN_VALUE]}"


# ── 공용 해석 ──

def raw_value(masked: str, source: str, offset: int) -> str:
    """선언의 값을 문자열까지 살려 읽는다. masked와 source는 길이가 같고, 끝은 문자열을 가린 쪽에서 찾는다."""
    end = re.compile(r"[^;{}]*").match(masked, offset).end()
    return source[offset:end].partition(":")[2].strip()


def collect_declarations(styles: Iterable[StyleLike]) -> tuple:
    """<style> 블록들의 모든 선언을 (줄, 선택자, 속성, 값, 토큰 블록 안인가)로 모은다. 주석·문자열은 가린 뒤 읽는다."""
    found: list = []
    for block in styles:
        masked, source = mask_css(block.text), mask_css(block.text, mask_strings=False)
        top_decls, rules, _ = parse_css(masked)
        pairs = [(TOP_LEVEL, decl, False) for decl in top_decls] + list(iter_declarations(rules))
        found += [CssDecl(block.line + line_of(masked, d.offset) - 1, sel, d.prop, d.value, tok, raw_value(masked, source, d.offset))
                  for sel, d, tok in pairs]
    return tuple(found)


def simple_size_px(value: str) -> float | None:
    """'14px', '0.875rem', '.9em !important'처럼 숫자 하나인 크기를 px로 바꾼다(rem·em은 16px 기준). 그 밖은 None."""
    match = SIMPLE_SIZE.match(value)
    if not match:
        return None
    number, unit = float(match.group(1)), (match.group(2) or "").lower()
    if not unit:
        return 0.0 if number == 0 else None
    return round(number if unit == "px" else number * BASE_PX, 4)


def selectors_of(decl: CssDecl) -> list:
    """선언이 속한 규칙의 선택자 목록(자손 결합자 공백 유지). at-rule 바로 안과 규칙 밖 선언은 빈 목록."""
    if decl.selector.startswith("@") or decl.selector == TOP_LEVEL:
        return []
    return split_selectors(decl.selector, compact=False)


# ── 한글 타이포 ──

def check_keep_all(decls: tuple) -> tuple:
    if any(d.prop == "word-break" and KEEP_ALL.match(d.value) for d in decls):
        return ()
    message = (f"CSS 어디에도 word-break: keep-all이 없습니다(ai-tells.md {KEEP_ALL_ID}). 한글이 음절 단위로 끊깁니다. "
               "html:lang(ko) { word-break: keep-all; overflow-wrap: break-word; }를 둡니다.")
    return (Problem("keep-all", message),)


def has_hangul_free_elements(part: str, classes: ClassIndex) -> bool:
    """단순 클래스 선택자(.name, tag.name)이고 그 요소가 문서에 있으며 어느 요소의 글자에도 한글이 없으면 참."""
    simple = simple_class(part)
    elements = classes.matching(*simple) if simple else ()
    return bool(elements) and not any(HANGUL.search(element.text) for element in elements)


def is_latin_part(part: str, classes: ClassIndex) -> bool:
    narrowed = any(not lang.lower().startswith("ko") for lang in LANG_ARG.findall(part))
    return narrowed or has_hangul_free_elements(part, classes)


def is_latin_only(selector: str, classes: ClassIndex = NO_MARKUP) -> bool:
    """쉼표로 묶인 모든 선택자가 라틴 전용이면 참(라틴 문자 이탤릭은 허용).
    라틴 전용 = 한국어가 아닌 :lang(...)으로 좁혀졌거나, 단순 클래스이고 그 요소들의 글자에 한글이 없음."""
    parts = split_selectors(selector, compact=False)
    return bool(parts) and all(is_latin_part(part, classes) for part in parts)


def resets_italic(decls: tuple, tag: str) -> bool:
    """font-style: normal을 tag(또는 전체 선택자 *)에 거는 규칙이 있는가. 앞에 조상이 붙은 선택자(.prose em)도 인정한다."""
    named = re.compile(rf"(?<![\w.#:-]){tag}(?![\w-])")
    return any(d.prop == "font-style" and NORMAL.match(d.value)
               and any(named.search(plain) or UNIVERSAL.search(plain) for plain in (ATTRIBUTE.sub("", part) for part in selectors_of(d)))
               for d in decls)


def class_resets_italic(decls: tuple, tag: str, element) -> bool:
    """요소가 가진 단순 클래스(.hl, tag.hl) 중 하나에 font-style: normal이 걸려 있는가."""
    for d in decls:
        if d.prop != "font-style" or not NORMAL.match(d.value):
            continue
        for part in selectors_of(d):
            simple = simple_class(part)
            if simple and simple[0] in (None, tag) and simple[1] in element.classes:
                return True
    return False


def native_italic_hits(decls: tuple, classes: ClassIndex) -> tuple:
    """한글이 든 em·i·cite·address는 font-style: normal 규칙이 없으면 브라우저 기본 이탤릭으로 그려진다."""
    hits = []
    for tag in sorted(NATIVE_ITALIC_TAGS):
        shown = [e for e in classes.tagged(tag) if HANGUL.search(e.text)]
        if shown and not resets_italic(decls, tag) and not all(class_resets_italic(decls, tag, e) for e in shown):
            hits.append(f"{shown[0].line}행 <{tag}> 한글 {len(shown)}곳, font-style: normal 규칙 없음")
    return tuple(hits)


def check_korean_italic(decls: tuple, classes: ClassIndex = NO_MARKUP) -> tuple:
    hits = tuple(d.describe() for d in decls
                 if d.prop == "font-style" and ITALIC.match(d.value) and not d.in_token and not is_latin_only(d.selector, classes))
    native = native_italic_hits(decls, classes)
    if not hits and not native:
        return ()
    if hits:
        message = (f"font-style: italic/oblique가 {len(hits)}곳 있습니다(ai-tells.md {ITALIC_ID}). 한글 글꼴에는 이탤릭이 없어 "
                   "브라우저가 글자를 억지로 기울입니다. 강조는 굵기나 색으로 합니다.")
    else:
        message = (f"한글이 든 em·i·cite·address의 기본 이탤릭을 되돌리지 않았습니다(ai-tells.md {ITALIC_ID}). "
                   "em, i, cite, address { font-style: normal; }을 둡니다.")
    return (Problem("korean-italic", message, hits + native),)


def targets_form_control(decl: CssDecl) -> bool:
    for part in selectors_of(decl):
        if "placeholder" in part.lower():
            continue
        if FORM_CONTROL.search(ATTRIBUTE.sub("", part)):
            return True
    return False


def check_input_font_size(decls: tuple) -> tuple:
    hits = []
    for decl in decls:
        size = simple_size_px(decl.value) if decl.prop == "font-size" else None
        if size and size < MIN_INPUT_PX and targets_form_control(decl):
            hits.append(decl.describe())
    if not hits:
        return ()
    message = (f"입력 칸(input·select·textarea) 글자가 16px 미만인 곳이 {len(hits)}곳 있습니다. "
               "iOS는 16px보다 작은 입력 칸에 포커스하면 화면을 확대합니다.")
    return (Problem("input-font-size", message, tuple(hits)),)


def line_height_number(decl: CssDecl) -> float | None:
    """line-height(또는 font 단축 속성의 /뒤)가 단위 없는 숫자 하나면 그 값. calc()·var()·단위 있는 값은 None."""
    if decl.prop == "line-height":
        match = UNITLESS.match(decl.value)
    elif decl.prop == "font":
        match = FONT_LINE_HEIGHT.search(decl.value)
    else:
        return None
    return float(match.group(1)) if match else None


def check_body_line_height(decls: tuple) -> tuple:
    hits = []
    for decl in decls:
        number = line_height_number(decl)
        is_body = any(part.replace(" ", "") in BODY_SELECTORS for part in selectors_of(decl))
        if number is not None and number < MIN_BODY_LINE_HEIGHT and is_body:
            hits.append(decl.describe())
    if not hits:
        return ()
    message = (f"본문(body·html·:root·p) 행간이 1.5보다 좁은 곳이 {len(hits)}곳 있습니다(ai-tells.md {LINE_HEIGHT_ID}). "
               "한글 본문은 1.6~1.7을 기본으로 합니다.")
    return (Problem("body-line-height", message, tuple(hits)),)


def targets_heading(part: str, classes: ClassIndex) -> bool:
    """h1~h3 태그 선택자이거나, 문서에서 h1~h3 요소에 붙은 단순 클래스 선택자."""
    if part.lower() in HEADING_TAGS:
        return True
    simple = simple_class(part)
    return bool(simple) and any(element.tag in HEADING_TAGS for element in classes.matching(*simple))


def check_heading_line_height(decls: tuple, classes: ClassIndex = NO_MARKUP) -> tuple:
    hits = []
    for decl in decls:
        number = line_height_number(decl)
        if number is not None and number < MIN_HEADING_LINE_HEIGHT and any(targets_heading(part, classes) for part in selectors_of(decl)):
            hits.append(decl.describe())
    if not hits:
        return ()
    message = (f"제목(h1~h3) 행간이 1.15보다 좁은 곳이 {len(hits)}곳 있습니다(html-mockup-build 한글 타이포). "
               "한글 제목은 1.2~1.35를 씁니다. 줄이 겹쳐 읽기 어렵습니다.")
    return (Problem("heading-line-height", message, tuple(hits)),)


def has_hangul_elements(part: str, classes: ClassIndex) -> bool:
    """태그만 있는 선택자이거나 단순 클래스 선택자이고, 그 요소들의 글자에 한글이 하나라도 있으면 참."""
    simple = simple_class(part)
    if TAG_ONLY.match(part):
        elements = classes.tagged(part.lower())
    else:
        elements = classes.matching(*simple) if simple else ()
    return any(HANGUL.search(element.text) for element in elements)


def tracking_tags(decls: tuple) -> frozenset:
    """letter-spacing 규칙이 태그 선택자로 거는 태그들(마크업 색인에 넣어야 글자를 볼 수 있다)."""
    return frozenset(part.lower() for d in decls if d.prop == "letter-spacing" for part in selectors_of(d) if TAG_ONLY.match(part))


def is_positive_tracking(value: str) -> bool:
    match = TRACKING.match(value)
    return bool(match) and float(match.group(1)) > 0


def check_korean_letter_spacing(decls: tuple, classes: ClassIndex = NO_MARKUP) -> tuple:
    hits = [d.describe() for d in decls
            if d.prop == "letter-spacing" and not d.in_token and is_positive_tracking(d.value)
            and any(has_hangul_elements(part, classes) for part in selectors_of(d))]
    if not hits:
        return ()
    message = (f"한글이 든 요소에 양수 letter-spacing을 건 곳이 {len(hits)}곳 있습니다(html-mockup-build 한글 타이포). "
               "한글은 자간을 벌리지 않습니다. 본문은 -0.01~-0.02em, 큰 제목은 -0.02~-0.03em, 12~13px 글자는 0입니다.")
    return (Problem("korean-letter-spacing", message, tuple(hits)),)


def is_serif_list(value: str) -> bool:
    """글꼴 목록의 글자가 명조로 나오는가. 앞에서부터 보아 Pretendard 를 먼저 만나면 뒤의 명조는 화면에 나오지 않는다.

    토큰(var) 뒤의 `serif` 키워드는 대체 글꼴로 보고 넘기지만, 이름으로 적은 명조는 토큰이 영문 글꼴일 때 한글에 쓰이므로 센다.
    """
    after_token = False
    for family in OUTER_COMMA.split(TOKEN_NAME.sub("", value)):  # var(--font-serif) 의 이름은 글꼴이 아니다
        if "pretendard" in family.lower():
            return False
        if SERIF_FAMILY.search(family) and not (after_token and GENERIC_SERIF.search(family)):
            return True
        after_token = after_token or "var(" in family
    return False


def is_font_token(decl: CssDecl) -> bool:
    """글꼴 목록을 담은 사용자 속성인가. 이름으로 알 수 없으면(--display) 목록이 serif로 끝나는지 본다."""
    if not decl.prop.startswith("--"):
        return False
    return bool(FONT_TOKEN.search(decl.prop)) or ("," in decl.raw and bool(GENERIC_SERIF.search(decl.raw)))


def check_serif_font(decls: tuple) -> tuple:
    hits = tuple(f"{d.line}행 {d.selector[:SHOWN_VALUE]} → {d.prop}: {d.raw[:SHOWN_VALUE]}"
                 for d in decls if (d.prop in FONT_PROPS or is_font_token(d)) and is_serif_list(d.raw))
    if not hits:
        return ()
    message = (f"세리프(명조) 글꼴을 쓰는 곳이 {len(hits)}곳 있습니다(korean-typography.md 8절). "
               "제목·가격·숫자·로고 글자까지 Pretendard로 쓰고, 분위기는 크기·굵기·자간·색으로 냅니다. "
               "프롬프트가 명조를 직접 요구했으면 그대로 둡니다.")
    return (Problem("serif-font", message, hits),)


# ── AI 기본값 패턴 ──

def check_gradient_text(decls: tuple) -> tuple:
    hits = tuple(d.describe() for d in decls if d.prop in CLIP_PROPS and CLIP_TEXT.search(d.value))
    if not hits:
        return ()
    message = (f"그라데이션 글자(background-clip: text)가 {len(hits)}곳 있습니다(ai-tells.md {GRADIENT_TEXT_ID}). "
               "제목은 단색 글자와 크기·굵기로 강조합니다.")
    return (Problem("tell-gradient-text", message, hits),)


def is_wide_tracking(value: str) -> bool:
    match = TRACKING.match(value)
    if not match:
        return False
    number, unit = float(match.group(1)), match.group(2).lower()
    return number >= (MIN_EYEBROW_PX if unit == "px" else MIN_EYEBROW_EM)


def check_eyebrow(decls: tuple, classes: ClassIndex = NO_MARKUP) -> tuple:
    """대문자 + 넓은 자간 선택자가 3개 이상이거나, 그 선택자(주어 클래스)에 맞는 마크업 요소가 3개 이상이면 주의."""
    def first_lines(test: Callable[[CssDecl], bool]) -> dict:
        return {part: d.line for d in reversed(decls) if test(d) for part in selectors_of(d)}

    upper = first_lines(lambda d: d.prop == "text-transform" and bool(UPPERCASE.match(d.value)))
    tracked = first_lines(lambda d: d.prop == "letter-spacing" and is_wide_tracking(d.value))
    both = sorted(set(upper) & set(tracked), key=lambda part: (upper[part], part))
    elements = classes.count_matching(subject_of(part) for part in both)
    if len(both) < EYEBROW_LIMIT and elements < EYEBROW_LIMIT:
        return ()
    message = (f"대문자 + 넓은 자간 라벨 규칙이 선택자 {len(both)}개, 마크업 요소 {elements}개에 있습니다(ai-tells.md {EYEBROW_ID}). "
               "섹션마다 제목 위에 영문 대문자 라벨을 얹는 것은 템플릿의 기본값입니다.")
    return (Problem("tell-eyebrow", message, tuple(f"{upper[part]}행 {part[:SHOWN_VALUE]}" for part in both)),)


def is_emoji_char(char: str, following: str) -> bool:
    code = ord(char)
    if code in BMP_EMOJI or char == KEYCAP or any(low <= code <= high for low, high in EMOJI_RANGES):
        return True
    return following == VS16 and 0x2000 <= code <= 0x2BFF


def find_emoji(text: str) -> list:
    """글자열에서 이모지를 찾는다. 결합 이모지(ZWJ)·피부색 수식은 앞 글자에 붙여 하나로, 국기는 두 글자를 하나로 센다."""
    found: list = []
    previous, flag_open = "", False
    for index, char in enumerate(text):
        code = ord(char)
        if REGIONAL[0] <= code <= REGIONAL[1]:
            if flag_open:
                found.append(previous + char)
            flag_open = not flag_open
        else:
            flag_open = False
            joined = previous == ZWJ or SKIN_TONES[0] <= code <= SKIN_TONES[1]
            if not joined and is_emoji_char(char, text[index + 1:index + 2]):
                found.append(char)
        previous = char
    return found


def visible_lines(text: str) -> list:
    """스크립트·스타일·주석·template과 태그(속성 포함)를 지운 화면 글자를 (줄 번호, 글자) 목록으로 돌려준다."""
    stripped = TAG.sub(lambda match: "\n" * match.group(0).count("\n"), mask_blocks(text))
    return [(number, html.unescape(line)) for number, line in enumerate(stripped.split("\n"), start=1)]


def check_emoji(text: str) -> tuple:
    hits = [(number, emoji) for number, line in visible_lines(text) for emoji in [find_emoji(line)] if emoji]
    total = sum(len(emoji) for _, emoji in hits)
    if total < EMOJI_LIMIT:
        return ()
    message = (f"화면 글자에 이모지가 {total}개 있습니다(ai-tells.md {EMOJI_ID}). "
               "아이콘 자리에는 인라인 SVG를 쓰고, 이모지는 의미를 전달할 때만 씁니다.")
    return (Problem("tell-emoji", message, tuple(f"{number}행: {' '.join(emoji)}" for number, emoji in hits)),)


def typography_problems(styles: Iterable[StyleLike], text: str) -> list:
    """모든 타이포·패턴 검사를 돌려 Problem 목록을 돌려준다. 이탤릭·라벨 검사는 마크업의 클래스 요소도 본다."""
    decls = collect_declarations(styles)
    classes = index_classes(text, NATIVE_ITALIC_TAGS | tracking_tags(decls))
    css_checks = (
        check_keep_all, partial(check_korean_italic, classes=classes), check_input_font_size,
        check_body_line_height, partial(check_heading_line_height, classes=classes),
        partial(check_korean_letter_spacing, classes=classes), check_serif_font, check_gradient_text, partial(check_eyebrow, classes=classes),
    )
    return [problem for check in css_checks for problem in check(decls)] + list(check_emoji(text))
