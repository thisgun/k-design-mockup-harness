"""밝은 화면의 바탕색 검사(tools/check_html_page_color.py, 브라우저 항목 b-page-color) 시험."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import check_html as ch  # noqa: E402
import check_html_browser as cb  # noqa: E402
import check_html_page_color as pc  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CREAM, WHITE, DARK = [251, 246, 236], [255, 255, 255], [16, 25, 22]
needs_browser = pytest.mark.skipif(os.environ.get("CHECK_HTML_BROWSER") != "1", reason="CHECK_HTML_BROWSER=1 일 때만 실행")


def painted(page: list, *texts: tuple) -> dict:
    return {"page": page, "texts": [{"color": color, "count": count} for color, count in texts]}


def test_text_on_a_cream_page_is_reported_with_the_color_and_its_share():
    message, details = pc.judge_page_color(painted(CREAM, (CREAM, 60), (WHITE, 30), (DARK, 10)))

    assert "흰색" in message and "#fbf6ec" in message
    assert details == ["#fbf6ec 위의 글 60%", "#ffffff 위의 글 30%"]


def test_a_white_page_with_tinted_bands_passes_even_when_the_bands_hold_more_text():
    assert pc.judge_page_color(painted(WHITE, ([242, 244, 236], 48), (WHITE, 40), (DARK, 12))) is None


def test_a_white_page_covered_by_a_tinted_wrapper_is_reported():
    assert pc.judge_page_color(painted(WHITE, (CREAM, 70), (WHITE, 30))) is not None


def test_a_grey_page_whose_text_sits_in_white_boxes_passes():
    # 커뮤니티 홈: 바탕은 연한 회색이지만 글은 대부분 흰 상자 안에 있다
    assert pc.judge_page_color(painted([245, 247, 242], (WHITE, 40), ([245, 247, 242], 29), ([234, 240, 229], 12))) is None


def test_a_page_designed_dark_and_an_empty_page_pass():
    assert pc.judge_page_color(painted(DARK, (DARK, 80), (WHITE, 20))) is None
    assert pc.judge_page_color(painted(CREAM)) is None


def test_the_check_is_registered_as_a_warning_because_the_user_may_ask_for_the_color():
    assert cb.BROWSER_CHECKS["b-page-color"].level == cb.WARN == ch.WARN
    assert cb.to_result("b-page-color", ("글", []))[0][0] == cb.WARN
    assert cb.to_result("b-contrast", ("글", []))[0][0] == cb.ERROR


def page_colors(tmp_path, text: str) -> list:
    page = tmp_path / "variant.html"
    page.write_text(text, encoding="utf-8")
    return [r for r in cb.run_browser_checks(page) if r[1] == "b-page-color"]


@needs_browser
def test_real_browser_measures_the_color_behind_the_text(tmp_path):
    good = (FIXTURES / "good.html").read_text(encoding="utf-8")
    cream = good.replace("--c-bg: #ffffff", "--c-bg: #fbf6ec", 1)
    assert cream != good

    found = page_colors(tmp_path, cream)

    assert [r[0] for r in found] == [cb.WARN] and found[0][3][0].startswith("#fbf6ec 위의 글")


def test_dark_sections_do_not_dilute_the_share_of_a_tinted_wrapper():
    assert pc.judge_page_color(painted(WHITE, (DARK, 100), (CREAM, 90))) is not None


def small_page(css: str, body: str) -> str:
    return f'<!doctype html><html lang="ko"><meta charset="utf-8"><style>{css}</style><body>{body}</body></html>'


LONG = "바탕에 놓인 글입니다 " * 12
SEEN = f"<main><p>{LONG}</p></main>"
TINTED_PAGES = {
    "그라데이션": small_page("body { background: linear-gradient(#fbf6ec, #f6efe0); }", SEEN),
    "무늬 그림": small_page("body { background: #fbf6ec url(data:image/gif;base64,R0lGODlhAQABAAAAACw=); }", SEEN),
    "반투명 바탕": small_page("body { background: rgb(251 246 236 / 0.9); }", SEEN),
    "반투명 본문": small_page("main { background: rgb(160 110 30 / 0.08); }", SEEN),
}
WHITE_PAGES = {
    "치워 둔 메뉴": small_page("nav { position: fixed; left: 0; top: 0; width: 300px; background: #fbf6ec; transform: translateX(-100%); }",
                        f"<nav><p>{LONG * 3}</p></nav>{SEEN}"),
    "읽어 주기만 하는 글": small_page("div { background: #fbf6ec; } .hint { position: absolute; width: 1px; height: 1px; overflow: hidden; }",
                             f'<div><p class="hint">{LONG * 3}</p></div>{SEEN}'),
    "사진 위의 글": small_page("section { background: #fbf6ec url(data:image/gif;base64,R0lGODlhAQABAAAAACw=); }", f"<section><p>{LONG * 3}</p></section>{SEEN}"),
}


@needs_browser
@pytest.mark.parametrize("engine", cb.ENGINES)
def test_real_browsers_read_layered_and_hidden_backgrounds(engine):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        try:
            browser = cb.launch(playwright, engine)
        except RuntimeError as missing:
            pytest.skip(str(missing))
        page = browser.new_page(viewport={"width": 1440, "height": 900})

        def verdict(text: str):
            page.set_content(text)
            return pc.judge_page_color(page.evaluate(f"() => {pc.PAGE_COLOR_JS}"))

        missed = [name for name, text in TINTED_PAGES.items() if verdict(text) is None]
        wrong = [name for name, text in WHITE_PAGES.items() if verdict(text) is not None]
        browser.close()

    assert (missed, wrong) == ([], [])
