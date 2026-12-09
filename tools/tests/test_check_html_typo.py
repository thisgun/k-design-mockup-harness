"""한글 타이포·AI 기본값 패턴 검사(tools/check_html_typo.py) 시험.

good.html에 규칙 한 줄이나 마크업 한 조각을 덧붙여 경계를 본다. 통과해야 하는 것과 걸려야 하는 것을 함께 쓴다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_html as ch  # noqa: E402
import check_html_typo as typo  # noqa: E402
from test_check_html import details, keys, load, mutate, static, with_body, with_css  # noqa: E402

NEW_KEYS = ("keep-all", "korean-italic", "input-font-size", "body-line-height", "tell-gradient-text", "tell-eyebrow", "tell-emoji")
KEEP_ALL_RULE = "html:lang(ko) { word-break: keep-all; overflow-wrap: break-word; }"


def warned(text: str, key: str) -> bool:
    return key in keys(static(text), ch.WARN)


# ── 등록표 ──

def test_new_checks_are_registered_as_warnings_with_basis():
    for key in NEW_KEYS:
        assert ch.CHECKS[key].level == ch.WARN, key
        assert ch.CHECKS[key].basis, key
    for key in ("keep-all", "korean-italic", "body-line-height", "tell-gradient-text", "tell-eyebrow", "tell-emoji"):
        assert "ai-tells.md" in ch.CHECKS[key].basis, key
    for key in ("keep-all", "korean-italic", "input-font-size", "body-line-height"):
        assert "korean-typography.md" in ch.CHECKS[key].basis, key


def test_good_fixture_passes_every_new_check():
    found = static(load("good.html"), forbid=[])
    assert not set(NEW_KEYS) & keys(found, ch.WARN)


# ── keep-all ──

def test_missing_keep_all_is_warning():
    assert warned(mutate(KEEP_ALL_RULE, ""), "keep-all")


@pytest.mark.parametrize("rule", [
    ":root { word-break: keep-all; }",
    "@layer base { body { word-break: keep-all !important; } }",
    "@media (min-width: 1px) { .prose { word-break: keep-all; } }",
])
def test_keep_all_anywhere_in_css_counts(rule):
    assert not warned(mutate(KEEP_ALL_RULE, rule), "keep-all"), rule


@pytest.mark.parametrize("rule", [
    "/* word-break: keep-all; */",
    "html { word-break: break-all; }",
    '.a::after { content: "word-break: keep-all"; }',
])
def test_keep_all_in_comment_string_or_other_value_does_not_count(rule):
    assert warned(mutate(KEEP_ALL_RULE, rule), "keep-all"), rule


# ── korean-italic ──

@pytest.mark.parametrize("rule, selector", [
    (".quote { font-style: italic; }", ".quote"),
    ("em { font-style: oblique 10deg; }", "em"),
    ("@media (min-width: 1px) { .lead { font-style: italic !important; } }", ".lead"),
])
def test_italic_outside_tokens_is_warning_with_line_and_selector(rule, selector):
    found = static(with_css(rule))
    assert "korean-italic" in keys(found, ch.WARN), rule
    assert any(f"행 {selector}" in line for line in details(found, "korean-italic")), rule


@pytest.mark.parametrize("rule", [
    "em, i { font-style: normal; }",
    ":root { --quote-style: italic; }",
    "/* .q { font-style: italic; } */",
    ".en:lang(en) { font-style: italic; }",
    ".q { font-synthesis: none; }",
])
def test_upright_tokens_comments_and_latin_only_italic_pass(rule):
    assert not warned(with_css(rule), "korean-italic"), rule


def test_italic_on_mixed_selector_list_is_warning():
    # 쉼표로 묶인 선택자 중 하나라도 한국어일 수 있으면 걸린다.
    assert warned(with_css(".en:lang(en), .quote { font-style: italic; }"), "korean-italic")


# ── input-font-size ──

@pytest.mark.parametrize("rule", [
    "input { font-size: 14px; }",
    ".search input[type=search] { font-size: 0.875rem; }",
    "select, textarea { font-size: 15px; }",
    "form > textarea { font-size: .9em !important; }",
    ".f { & input { font-size: 13px; } }",
])
def test_form_control_font_size_under_16px_is_warning(rule):
    found = static(with_css(rule))
    assert "input-font-size" in keys(found, ch.WARN), rule
    assert all("행 " in line and "→" in line for line in details(found, "input-font-size"))


@pytest.mark.parametrize("rule", [
    "input { font-size: 16px; }",
    "input, select { font-size: 1rem; }",
    "textarea { font-size: 17px; }",
    "input { font-size: clamp(14px, 2vw, 18px); }",
    "input { font-size: var(--fs-input); }",
    "input::placeholder { font-size: 14px; }",
    ".input, #select, .textarea-wrap { font-size: 14px; }",
    "button { font-size: 14px; }",
    "[data-input] span { font-size: 14px; }",
    "input { font: inherit; }",
])
def test_form_controls_at_16px_dynamic_sizes_and_lookalikes_pass(rule):
    assert not warned(with_css(rule), "input-font-size"), rule


# ── body-line-height ──

@pytest.mark.parametrize("rule", [
    "body { line-height: 1.4; }",
    "p { line-height: 1.45; }",
    ":root { line-height: 1.3; }",
    "html, .x { line-height: 1.2 !important; }",
    "html { font: 16px/1.3 sans-serif; }",
])
def test_body_line_height_under_1_5_is_warning(rule):
    found = static(with_css(rule))
    assert "body-line-height" in keys(found, ch.WARN), rule


@pytest.mark.parametrize("rule", [
    "body { line-height: 1.5; }",
    "p { line-height: 1.7; }",
    "body { line-height: 24px; }",
    "body { line-height: calc(1em + 8px); }",
    "body { line-height: var(--lh-body); }",
    ".card p { line-height: 1.3; }",
    "td { line-height: 1.4; }",
    "h1 { line-height: 1.2; }",
    "body { font: 16px/1.6 sans-serif; }",
    "body { font: 16px sans-serif; }",
])
def test_body_line_height_of_1_5_or_more_units_and_other_selectors_pass(rule):
    assert not warned(with_css(rule), "body-line-height"), rule


# ── tell-gradient-text ──

def test_gradient_text_is_warning_citing_catalog_number():
    found = static(with_css(".t { -webkit-background-clip: text; background-clip: text; color: transparent; }"))
    item = next(entry for entry in found if entry.key == "tell-gradient-text")
    assert item.level == ch.WARN
    assert f"ai-tells.md {typo.GRADIENT_TEXT_ID}" in item.message
    assert len(item.details) == 2


@pytest.mark.parametrize("rule", [
    ".t { background-clip: padding-box; }",
    "/* .t { background-clip: text; } */",
    ".t { -webkit-background-clip: border-box; }",
])
def test_other_background_clip_values_pass(rule):
    assert not warned(with_css(rule), "tell-gradient-text"), rule


# ── tell-eyebrow ──

def three_eyebrows(spacing: str = "0.12em") -> str:
    return "\n".join(f".e{n} {{ text-transform: uppercase; letter-spacing: {spacing}; }}" for n in range(3))


def test_three_uppercase_tracked_selectors_are_warning():
    found = static(with_css(three_eyebrows()))
    assert "tell-eyebrow" in keys(found, ch.WARN)
    assert len(details(found, "tell-eyebrow")) == 3
    assert typo.EYEBROW_ID.split("·")[0] in next(entry.message for entry in found if entry.key == "tell-eyebrow")


@pytest.mark.parametrize("css", [
    ".a, .b, .c { text-transform: uppercase; letter-spacing: 2px; }",
    ".a { text-transform: uppercase; } .a { letter-spacing: .08em; } .b, .c { text-transform: uppercase; letter-spacing: 0.1rem; }",
    three_eyebrows("1px"),
])
def test_eyebrow_counts_comma_selectors_split_rules_and_px(css):
    assert warned(with_css(css), "tell-eyebrow"), css


@pytest.mark.parametrize("css", [
    "\n".join(f".e{n} {{ text-transform: uppercase; letter-spacing: 0.12em; }}" for n in range(2)),
    three_eyebrows("0.05em"),
    three_eyebrows("0.5px"),
    three_eyebrows("-0.02em"),
    three_eyebrows("var(--track)"),
    "\n".join(f".e{n} {{ text-transform: capitalize; letter-spacing: 0.12em; }}" for n in range(3)),
    ".e { text-transform: uppercase; letter-spacing: .1em; } .e { color: inherit; } .e { margin: 0; }",
])
def test_fewer_than_three_or_weak_tracking_passes(css):
    assert not warned(with_css(css), "tell-eyebrow"), css


# ── tell-emoji ──

ROCKET, SPARKLES, PARTY, STAR_EMOJI = "\U0001F680", "✨", "\U0001F389", "⭐"


def test_three_emoji_in_visible_text_are_warning_with_lines():
    found = static(with_body(f"<p>{PARTY} 이벤트</p>\n<p>{SPARKLES} 혜택 {ROCKET}</p>"))
    assert "tell-emoji" in keys(found, ch.WARN)
    assert any("행" in line and ROCKET in line for line in details(found, "tell-emoji"))


@pytest.mark.parametrize("snippet", [
    f"<p>{PARTY} 이벤트 {SPARKLES}</p>",
    "<p>× › · ★ ★ ★ ✓ ✓ → ♥</p>",
    f"<script>const icons = ['{PARTY}', '{ROCKET}', '{SPARKLES}'];</script>",
    f"<!-- {PARTY}{ROCKET}{SPARKLES} -->",
    f"<template><p>{PARTY}{ROCKET}{SPARKLES}</p></template>",
    f'<button type="button" aria-label="{PARTY}{ROCKET}{SPARKLES}">닫기</button>',
])
def test_two_emoji_symbols_and_hidden_text_pass(snippet):
    assert not warned(with_body(snippet), "tell-emoji"), snippet


@pytest.mark.parametrize("text, expected", [
    (f"{PARTY}{ROCKET}{STAR_EMOJI}", 3),
    ("\U0001F468‍\U0001F469‍\U0001F467", 1),  # 가족 결합 이모지는 하나
    ("\U0001F44D\U0001F3FD", 1),  # 피부색 수식은 따로 세지 않는다
    ("\U0001F1F0\U0001F1F7", 1),  # 국기(지역 표시 문자 두 개)는 하나
    ("✔️ ✔ ★", 1),  # 이모지 표시 선택자가 붙은 것만
    ("&#x1F680; &#127881;", 0),  # 문자 참조는 화면 글자 추출에서 풀린다(여기서는 원문 그대로)
])
def test_emoji_counting(text, expected):
    assert len(typo.find_emoji(text)) == expected


def test_emoji_written_as_character_references_count():
    assert warned(with_body("<p>&#x1F680; &#127881; &#x2728;</p>"), "tell-emoji")


# ── 기존 small-text 판정이 공용 크기 해석으로 바뀌어도 같다 ──

@pytest.mark.parametrize("value, expected", [
    ("12px", 12.0), ("0.75rem", 12.0), (".7em !important", 11.2), ("0", 0.0),
    ("clamp(1px, 2vw, 3px)", None), ("var(--a)", None), ("12PX", 12.0),
])
def test_simple_size_px(value, expected):
    assert typo.simple_size_px(value) == expected
