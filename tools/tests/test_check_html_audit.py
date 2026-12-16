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
