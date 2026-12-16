"""문서가 금지하거나 필수로 정했지만 검사가 없던 것들을 주의로 잡는 검사 시험.

good.html에 규칙 한 줄이나 마크업 한 조각을 덧붙여 걸리는 경우와 걸리지 않는 경우를 함께 본다.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_html as ch  # noqa: E402
import check_html_browser as cb  # noqa: E402
from test_check_html import details, keys, load, mutate, static, with_body, with_css  # noqa: E402


needs_browser = pytest.mark.skipif(os.environ.get("CHECK_HTML_BROWSER") != "1", reason="CHECK_HTML_BROWSER=1 일 때만 실행")


def warned(text: str, key: str) -> bool:
    return key in keys(static(text), ch.WARN)


def with_script(code: str) -> str:
    return mutate("</script>\n</body>", code + "\n</script>\n</body>")


# ── 4. 스크롤 등장 규칙(reveal-rules) ──

def test_reveal_rules_is_a_registered_warning():
    assert ch.CHECKS["reveal-rules"].level == ch.WARN and ch.CHECKS["reveal-rules"].basis


def test_good_fixture_passes_reveal_rules():
    assert not warned(load("good.html"), "reveal-rules")


def test_unobserve_call_is_warned_but_comments_and_other_calls_are_not():
    assert warned(with_script("const io = new IntersectionObserver(() => io.unobserve(document.body));"), "reveal-rules")
    assert not warned(with_script("// io.unobserve(el) 는 쓰지 않는다\nio.observe(document.body);"), "reveal-rules")


def test_will_change_declaration_is_warned():
    assert warned(with_css(".reveal { will-change: transform, opacity; }"), "reveal-rules")
    assert not warned(with_css("/* will-change: transform */ .reveal { opacity: 0; }"), "reveal-rules")


def test_reveal_on_a_swiper_container_is_warned_but_on_its_neighbours_is_not():
    assert warned(with_body('<div class="swiper reveal"></div>'), "reveal-rules")
    assert not warned(with_body('<h2 class="reveal">제목</h2><div class="swiper"></div>'), "reveal-rules")


def test_reveal_inside_hero_or_header_is_warned_but_in_content_sections_is_not():
    hero = mutate('<h1>봄 신상품 기획전</h1>', '<h1 class="reveal">봄 신상품 기획전</h1>')
    header = mutate('<a class="logo" href="#top">', '<a class="logo reveal" href="#top">')
    assert warned(hero, "reveal-rules") and warned(header, "reveal-rules")
    assert not warned(mutate('<h2 id="best-title">', '<h2 id="best-title" class="reveal">'), "reveal-rules")


def test_reveal_rules_details_name_each_cause():
    text = with_css(".reveal { will-change: opacity; }")
    text = text.replace('<h1>봄 신상품 기획전</h1>', '<h1 class="reveal">봄 신상품 기획전</h1>')
    text = text.replace("</main>", '<div class="swiper reveal"></div></main>')
    joined = " ".join(details(static(text), "reveal-rules"))
    assert "will-change" in joined and "Swiper" in joined and "hero" in joined


# ── 6. 320 폭 가로 넘침(b-overflow) ──

def test_overflow_is_measured_at_320_but_other_checks_keep_their_widths():
    assert 320 in cb.OVERFLOW_ONLY_WIDTHS and 320 not in cb.WIDTHS
    assert "320" in cb.BROWSER_CHECKS["b-overflow"].title


def test_overflow_at_320_alone_is_reported_with_that_width():
    survey = {320: {"scrollWidth": 366, "innerWidth": 320}, 375: {"scrollWidth": 375, "innerWidth": 375, "idle": []}}
    message, found = cb.judge_overflow(survey)
    assert found == ["320px: scrollWidth 366 > innerWidth 320"]
    assert cb.judge_swiper(survey) is None


@needs_browser
def test_real_browser_reports_a_box_that_only_overflows_at_320(tmp_path):
    text = mutate("</main>", '<div style="min-width: 350px; height: 4px"></div></main>')
    page = tmp_path / "wide-320.html"
    page.write_text(text, encoding="utf-8")

    results = {r[1]: r for r in cb.run_browser_checks(page) if r[0] == cb.ERROR}

    assert results["b-overflow"][3] == ("320px: scrollWidth 350 > innerWidth 320",)


# ── 8. 머리의 테마 메타와 다크 미디어 토큰(theme-meta) ──

COLOR_SCHEME_META = '<meta name="color-scheme" content="light dark">\n'
LIGHT_THEME_COLOR = '<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">\n'
DARK_THEME_COLOR = '<meta name="theme-color" content="#151417" media="(prefers-color-scheme: dark)">\n'
DARK_MEDIA = ('@media (prefers-color-scheme: dark) {\n  :root:not([data-theme="light"]) { --c-bg: #151417; --c-fg: #ecebef; '
              '--c-muted: #a8a6ad; --c-line: rgb(255 255 255 / 0.14); --c-brand: #f07aa5; --c-on-brand: #1b1018; }\n}\n')


def test_theme_meta_is_a_registered_warning_and_good_fixture_passes():
    assert ch.CHECKS["theme-meta"].level == ch.WARN and ch.CHECKS["theme-meta"].basis
    assert not warned(load("good.html"), "theme-meta")


@pytest.mark.parametrize("old, new, named", [
    (COLOR_SCHEME_META, "", "color-scheme"),
    (COLOR_SCHEME_META, '<meta name="color-scheme" content="light">\n', "color-scheme"),
    (DARK_THEME_COLOR, "", "theme-color"),
    (LIGHT_THEME_COLOR, '<meta name="theme-color" content="#ffffff">\n', "theme-color"),
    (DARK_MEDIA, "", "prefers-color-scheme"),
    (DARK_MEDIA, '@media (prefers-color-scheme: dark) {\n  body { background: var(--c-bg); }\n}\n', "prefers-color-scheme"),
    (DARK_MEDIA, '@media (prefers-color-scheme: dark) {\n  .card { --c-bg: var(--c-fg); }\n}\n', "prefers-color-scheme"),
], ids=["no-color-scheme", "light-only-color-scheme", "no-dark-theme-color", "theme-color-without-media",
        "no-dark-media-block", "dark-media-without-tokens", "dark-media-tokens-not-on-root"])
def test_missing_or_incomplete_theme_head_is_warned(old, new, named):
    found = static(mutate(old, new))
    assert "theme-meta" in keys(found, ch.WARN)
    assert named in " ".join(details(found, "theme-meta"))


def test_theme_meta_accepts_other_media_spellings_and_reversed_order():
    reordered = mutate(LIGHT_THEME_COLOR + DARK_THEME_COLOR, DARK_THEME_COLOR + LIGHT_THEME_COLOR.replace("(prefers-color-scheme: light)", "(prefers-color-scheme:light)"))
    assert not warned(reordered, "theme-meta")
    assert not warned(mutate(COLOR_SCHEME_META, '<meta name="color-scheme" content="dark light">\n'), "theme-meta")


# ── 9. 한글이 든 em·i·cite·address의 기본 이탤릭(korean-italic) ──

NORMAL_RULE = "em, i, cite, address { font-style: normal; }"


def italic_details(text: str) -> str:
    found = static(text)
    return " ".join(details(found, "korean-italic")) if "korean-italic" in keys(found, ch.WARN) else ""


@pytest.mark.parametrize("tag", ["em", "i", "cite", "address"])
def test_hangul_in_native_italic_tag_without_normal_rule_is_warned(tag):
    assert f"<{tag}>" in italic_details(with_body(f"<p><{tag}>모든 상품</{tag}></p>"))


def with_markup_and_rule(markup: str, rule: str) -> str:
    return mutate("</main>", markup + "</main>").replace("</style>", rule + "\n</style>")


def test_a_normal_rule_for_the_tags_clears_the_warning():
    markup = "<p><em>모든 상품</em> <cite>새벽정원</cite></p>"
    assert not italic_details(with_markup_and_rule(markup, NORMAL_RULE))
    assert not italic_details(with_markup_and_rule(markup, ".prose em, cite { font-style: normal !important; }"))


def test_a_normal_rule_for_only_some_of_the_used_tags_still_warns():
    text = mutate("</main>", "<p><em>모든</em> <cite>새벽정원</cite></p></main>").replace("</style>", "em { font-style: normal; }\n</style>")
    assert "<cite>" in italic_details(text) and "<em>" not in italic_details(text)


def test_latin_only_native_italic_tags_and_icon_elements_are_not_warned():
    assert not italic_details(with_body('<p><em>New</em> <i class="icon-star" aria-hidden="true"></i></p>'))


def test_native_italic_in_scripts_and_comments_is_ignored():
    assert not italic_details(with_body("<!-- <em>모든 상품</em> -->"))
    assert not italic_details(with_script("const html = '<em>모든 상품</em>';"))
