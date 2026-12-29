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
    assert warned(with_script("const io = new IntersectionObserver(() => { document.body.classList.add('is-visible'); io.unobserve(document.body); });"), "reveal-rules")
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


# main 에 overflow-x: clip 을 걸면 가로 스크롤이 생기지 않아, 넘친 글과 단추가 잘려도 scrollWidth 로는 보이지 않는다.
CLIP_MAIN = "<style>main { overflow-x: clip; }</style></head>"


def overflow_details(tmp_path, body: str, head: str = CLIP_MAIN) -> tuple:
    page = tmp_path / "clipped.html"
    page.write_text(mutate("</main>", body + "</main>").replace("</head>", head, 1), encoding="utf-8")
    results = {r[1]: r for r in cb.run_browser_checks(page) if r[0] == cb.ERROR}
    return results["b-overflow"][3] if "b-overflow" in results else ()


def test_content_cut_by_the_clip_is_reported_even_when_the_page_does_not_scroll():
    survey = {375: {"scrollWidth": 375, "innerWidth": 375, "cut": ["검색하기 (find)"]},
              1440: {"scrollWidth": 1440, "innerWidth": 1440, "cut": []}}
    message, found = cb.judge_overflow(survey)
    assert found == ["검색하기 (find) (375px)"] and "잘린" in message


@needs_browser
def test_real_browser_reports_text_and_controls_cut_by_a_clipping_main(tmp_path):
    body = ('<section id="find"><div class="reveal" style="opacity: 0; width: 420px; display: flex; justify-content: space-between">'
            '<span>앞 글</span><button type="button">검색하기</button></div></section>')
    assert overflow_details(tmp_path, body) == ("검색하기 (find) (320·375px)",)


def cut_texts(tmp_path, bodies: list, width: int = 375) -> list:
    """한 브라우저로 여러 본문을 차례로 열어 잘린 글 목록만 잰다(항목마다 전체 검사를 돌리면 1분 넘게 걸린다)."""
    from playwright.sync_api import sync_playwright
    found = []
    with sync_playwright() as playwright:
        browser = cb.launch(playwright)
        page = browser.new_page(viewport={"width": width, "height": 900})
        for body in bodies:
            page.set_content(f'<!doctype html><style>body {{ margin: 0 }} main {{ overflow-x: clip }}</style><main><section id="s">{body}</section></main>')
            before = page.evaluate("document.documentElement.outerHTML")
            found.append(page.evaluate(f"() => {cb.CUT_JS}"))
            assert page.evaluate("document.documentElement.outerHTML") == before, "재고 나면 문서를 그대로 되돌린다"
        browser.close()
    return found


WIDE = "width: 600px; display: flex; justify-content: flex-end"
MUST_CATCH = {
    "입력 칸": f'<div style="{WIDE}"><input placeholder="동네 이름"></div>',
    "여러 줄 입력 칸": f'<div style="{WIDE}"><textarea placeholder="궁금한 점"></textarea></div>',
    "사진": f'<div style="{WIDE}"><img alt="대표 메뉴" width="120" height="90" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="></div>',
    "말줄임 글": f'<div style="{WIDE}"><p style="width: 120px; overflow: hidden; text-overflow: ellipsis">말줄임이 걸린 긴 제목</p></div>',
    "붙어 있는 머리의 단추": f'<header style="position: fixed; top: 0; left: 0; {WIDE}; width: 400px"><button>매장 찾기</button></header>',
    "옆에서 들어오는 연출": '<p class="reveal" style="opacity: 0; transform: translateX(-20px); width: 500px; text-align: right">끝이 잘린 글</p>',
}
MUST_IGNORE = {
    "옆으로 넘기는 표": '<div style="overflow-x: auto"><p style="width: 1600px; text-align: right">넓은 표</p></div>',
    "흐르는 장식 글": '<p aria-hidden="true" style="width: 1600px; text-align: right">장식</p>',
    "일부러 자른 칸": '<div style="overflow: hidden"><p style="width: 1600px; text-align: right">자른 글</p></div>',
    "자기 글만 줄이는 말줄임": '<p style="width: 200px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis">'
                               '칸은 화면 안에 있고 글만 길어서 끝이 점 세 개로 줄어드는 아주 긴 제목입니다 정말로 깁니다</p>',
    "왼쪽 밖에 둔 글": '<a href="#s" style="position: absolute; left: -9999px">건너뛰기</a>',
    "화면 밖 붙박이 판": '<aside style="position: fixed; top: 0; left: 100%; width: 300px"><button>닫기</button></aside>',
    "안 보이는 판": '<div style="position: absolute; left: 100%; width: 300px; opacity: 0"><button>숨은 단추</button></div>',
    "연출 안에서 가운데 맞춘 단추": '<div class="reveal" style="position: relative; height: 60px"><button style="position: absolute; left: 50%; '
                                    'width: 300px; transform: translateX(-50%)">가운데 단추</button></div>',
    "장식 사진": f'<div style="{WIDE}"><img alt="" width="120" height="90" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="></div>',
    "슬라이더": f'<div class="swiper" style="overflow: hidden"><div style="{WIDE}"><button>다음 장</button></div></div>',
}


@needs_browser
def test_real_browser_finds_every_kind_of_cut_content_and_restores_the_page(tmp_path):
    missed = [name for name, found in zip(MUST_CATCH, cut_texts(tmp_path, list(MUST_CATCH.values()))) if not found]
    assert missed == []


@needs_browser
def test_real_browser_ignores_scrollable_decorative_and_deliberately_hidden_content(tmp_path):
    wrong = {name: found for name, found in zip(MUST_IGNORE, cut_texts(tmp_path, list(MUST_IGNORE.values()))) if found}
    assert wrong == {}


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


# ── 10. 제목 행간 1.15 미만(heading-line-height)과 한글 양수 자간(korean-letter-spacing) ──

def lines_of(text: str, key: str) -> str:
    found = static(text)
    return " ".join(details(found, key)) if key in keys(found, ch.WARN) else ""


@pytest.mark.parametrize("rule", ["h1 { line-height: 1; }", "h2 { line-height: 1.1 !important; }", "h3 { line-height: 0.9; }",
                                  "h2 { font: 700 2rem/1.05 var(--font); }", "@media (min-width: 960px) { h2 { line-height: 1.0; } }"])
def test_heading_tag_line_height_below_1_15_is_warned(rule):
    assert lines_of(with_css(rule), "heading-line-height")


def test_class_on_a_heading_element_counts_but_class_on_other_elements_does_not():
    assert lines_of(with_markup_and_rule("", ".sec-title { line-height: 1.1; }").replace('<h2 id="best-title">', '<h2 id="best-title" class="sec-title">'), "heading-line-height")
    other = with_markup_and_rule('<p class="sec-title">안내</p>', ".sec-title { line-height: 1.1; }")
    assert not lines_of(other, "heading-line-height")


@pytest.mark.parametrize("rule", ["h2 { line-height: 1.15; }", "h2 { line-height: 1.3; }", "h4 { line-height: 1; }",
                                  "h2 { line-height: var(--lh); }", "h2 { line-height: 24px; }", "p { line-height: 1; }"])
def test_other_line_heights_are_not_heading_warnings(rule):
    assert not lines_of(with_css(rule), "heading-line-height")


def tracked(rule: str, markup: str) -> str:
    return lines_of(with_markup_and_rule(markup, rule), "korean-letter-spacing")


def test_positive_letter_spacing_on_hangul_elements_is_warned():
    assert tracked(".label-ko { letter-spacing: 0.12em; }", '<p class="label-ko">이번 주 혜택</p>')
    assert tracked("h2 { letter-spacing: 1px; }", "")
    assert tracked("@media (min-width: 960px) { .label-ko { letter-spacing: .05rem; } }", '<p class="label-ko">이번 주 혜택</p>')


@pytest.mark.parametrize("rule, markup", [
    (".tag { letter-spacing: 0.12em; }", '<p class="tag">NEW ARRIVAL</p>'),
    (".label-ko { letter-spacing: -0.02em; }", '<p class="label-ko">이번 주 혜택</p>'),
    (".label-ko { letter-spacing: 0; }", '<p class="label-ko">이번 주 혜택</p>'),
    (".label-ko { letter-spacing: var(--track); }", '<p class="label-ko">이번 주 혜택</p>'),
    (".unused { letter-spacing: 0.1em; }", ""),
    (".card .label-ko { letter-spacing: 0.1em; }", '<div class="card"><p class="label-ko">이번 주 혜택</p></div>'),
    (":root { --tracking: 0.1em; }", '<p class="label-ko">이번 주 혜택</p>'),
])
def test_other_letter_spacing_is_not_a_hangul_warning(rule, markup):
    assert not tracked(rule, markup)


# ── 12. 개인정보 폼의 필수 입력과 동의 체크박스(form-consent) ──

EMAIL = '<label for="em">이메일</label><input id="em" type="email" name="email"{required}>'
CONSENT = '<label><input type="checkbox"{required}> 개인정보 수집·이용에 동의합니다</label>'


def form(*parts: str) -> str:
    return with_body("<form>" + "".join(parts) + '<button type="submit">신청</button></form>')


def consent_warning(text: str) -> str:
    found = static(text)
    return " ".join(details(found, "form-consent")) if "form-consent" in keys(found, ch.WARN) else ""


def test_form_consent_is_a_registered_warning_and_good_fixture_passes():
    assert ch.CHECKS["form-consent"].level == ch.WARN and ch.CHECKS["form-consent"].basis
    assert not consent_warning(load("good.html"))


def test_personal_form_with_required_input_and_required_consent_passes():
    assert not consent_warning(form(EMAIL.format(required=" required"), CONSENT.format(required=" required")))


def test_personal_form_without_required_input_is_warned():
    assert "required 입력" in consent_warning(form(EMAIL.format(required=""), CONSENT.format(required=" required")))


@pytest.mark.parametrize("consent", [
    "",
    '<label><input type="checkbox"> 개인정보 수집·이용에 동의합니다</label>',
    '<label><input type="checkbox" required> 뉴스레터를 받겠습니다</label>',
])
def test_personal_form_without_a_required_consent_checkbox_is_warned(consent):
    assert "동의" in consent_warning(form(EMAIL.format(required=" required"), consent))


def test_consent_label_can_be_a_label_for_or_the_text_next_to_the_checkbox():
    email = EMAIL.format(required=" required")
    by_for = '<input id="ag" type="checkbox" required><label for="ag">개인정보 처리에 동의</label>'
    beside = '<input type="checkbox" name="agree" required> <span>수집·이용 동의(필수)</span>'
    assert not consent_warning(form(email, by_for))
    assert not consent_warning(form(email, beside))


@pytest.mark.parametrize("field", [
    '<label for="p">연락처</label><input id="p" type="text" name="phone" required>',
    '<label for="p">전화</label><input id="p" type="tel" required>',
    '<label for="p">이름</label><input id="p" type="text" name="이름" required>',
    '<label for="p">성함</label><input id="p" type="text" name="customer-name" required>',
])
def test_phone_and_name_fields_make_a_form_personal(field):
    assert consent_warning(form(field))


@pytest.mark.parametrize("markup", [
    '<form role="search"><label for="q">검색</label><input id="q" type="search" name="q"><button>찾기</button></form>',
    '<form><label for="k">사이즈</label><select id="k" name="size"><option>S</option></select></form>',
])
def test_forms_that_do_not_collect_personal_data_are_not_warned(markup):
    assert not consent_warning(with_body(markup))


# ── 13. 빈 탭 패널(tabpanel-empty) ──

def empty_panels(markup: str) -> str:
    found = static(with_body(markup))
    return " ".join(details(found, "tabpanel-empty")) if "tabpanel-empty" in keys(found, ch.WARN) else ""


@pytest.mark.parametrize("markup", [
    '<div role="tabpanel" id="tp1"></div>',
    '<div role="tabpanel" id="tp1">\n   \n</div>',
    "<section role='tabpanel' hidden><!-- JS가 채운다 --></section>",
])
def test_tab_panel_without_text_or_child_element_is_warned(markup):
    assert empty_panels(markup)


@pytest.mark.parametrize("markup", [
    '<div role="tabpanel" id="tp1">준비 중입니다</div>',
    '<div role="tabpanel" id="tp1"><ul><li>토너</li></ul></div>',
    '<div role="tabpanel" id="tp1"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt=""></div>',
    '<div role="tablist"><button role="tab" aria-controls="tp1">신상</button></div>',
])
def test_tab_panel_with_content_and_non_panels_are_not_warned(markup):
    assert not empty_panels(markup)


def test_tab_panel_inside_a_template_or_script_string_is_ignored():
    assert not empty_panels('<template><div role="tabpanel"></div></template>')


# ── 14. Swiper 옵션 둘(swiper-options) ──

LIST_SLIDER = '<div class="swiper"><ul class="swiper-wrapper"><li class="swiper-slide">상품</li></ul></div>'


def swiper_options(text: str) -> str:
    found = static(text)
    return " ".join(details(found, "swiper-options")) if "swiper-options" in keys(found, ch.WARN) else ""


def test_swiper_options_is_a_registered_warning_and_good_fixture_passes():
    assert ch.CHECKS["swiper-options"].level == ch.WARN and ch.CHECKS["swiper-options"].basis
    assert not swiper_options(load("good.html"))


def test_list_slider_without_slide_role_is_warned_and_with_it_passes():
    assert "slideRole" in swiper_options(with_body(LIST_SLIDER))
    assert not swiper_options(with_script("const LIST = { a11y: { slideRole: 'listitem' } };").replace("</main>", LIST_SLIDER + "</main>", 1))
    assert "slideRole" in swiper_options(with_script("// a11y: { slideRole: 'listitem' }").replace("</main>", LIST_SLIDER + "</main>", 1))


def test_div_wrapper_does_not_need_slide_role():
    assert not swiper_options(with_body('<div class="swiper"><div class="swiper-wrapper"><div class="swiper-slide">히어로</div></div></div>'))


@pytest.mark.parametrize("option", ["keyboard: true", "keyboard: { enabled: true }", "keyboard : { onlyInViewport: true, enabled: true }"])
def test_swiper_keyboard_option_enabled_is_warned(option):
    assert "keyboard" in swiper_options(with_script(f"const OPTIONS = {{ {option}, a11y: true }};"))


@pytest.mark.parametrize("code", ["const o = { keyboard: { enabled: false } };", "const o = { keyboard: false };",
                                  "slider.addEventListener('keydown', (event) => { if (event.key === 'ArrowLeft') swiper.slidePrev(); });",
                                  "// keyboard: { enabled: true } 는 쓰지 않는다"])
def test_other_keyboard_code_is_not_warned(code):
    assert not swiper_options(with_script(code))


# ── 18. 움직임 속성 제한과 전역 scrollbar-gutter(motion-props) ──

def motion_hits(rule: str) -> str:
    found = static(with_css(rule))
    return " ".join(details(found, "motion-props")) if "motion-props" in keys(found, ch.WARN) else ""


def test_motion_props_is_a_registered_warning_and_good_fixture_passes():
    assert ch.CHECKS["motion-props"].level == ch.WARN and ch.CHECKS["motion-props"].basis
    assert "motion-props" not in keys(static(load("good.html")), ch.WARN)


@pytest.mark.parametrize("rule", [
    ".header { transition: all .3s; }",
    ".header { transition: transform .3s, height .3s; }",
    ".card { transition-property: margin-top, opacity; }",
    ".panel { transition: max-height .3s ease; }",
    ".drawer { transition: left var(--dur) ease-out; }",
    "a { transition: padding-inline 120ms; }",
    ".x { transition: opacity .2s, width .2s !important; }",
])
def test_transition_of_all_or_layout_properties_is_warned(rule):
    assert "transition" in motion_hits(rule)


@pytest.mark.parametrize("rule", [
    ".header { transition: background-color var(--dur), color var(--dur); }",
    ".card { transition: transform .3s ease, opacity .3s ease, clip-path .3s; }",
    ".card { transition: none; }",
    ".card { transition: opacity .3s; margin: 0; width: 100%; }",
    ".card { transition: var(--t-card); }",
])
def test_transition_of_allowed_properties_is_not_warned(rule):
    assert not motion_hits(rule)


@pytest.mark.parametrize("rule", ["html { scrollbar-gutter: stable; }", "body { scrollbar-gutter: stable both-edges; }",
                                  ":root { scrollbar-gutter: stable; }", "html, body { scrollbar-gutter: stable; }"])
def test_global_scrollbar_gutter_is_warned(rule):
    assert "scrollbar-gutter" in motion_hits(rule)


@pytest.mark.parametrize("rule", ["html { scrollbar-gutter: auto; }", ".modal-open { scrollbar-gutter: stable; }",
                                  ".panel { scrollbar-gutter: stable; }"])
def test_other_scrollbar_gutter_uses_are_not_warned(rule):
    assert not motion_hits(rule)


# ── 19. 개인정보 폼 판정을 앞부분 일치로 좁힘(form-consent 오판정) ──

@pytest.mark.parametrize("markup", [
    '<form><label for="u">아이디</label><input id="u" type="text" name="username" required>'
    '<label for="w">비밀번호</label><input id="w" type="password" name="pw" required><button>로그인</button></form>',
    '<form><label for="k">검색</label><input id="hotel-keyword" type="text" required><button>찾기</button></form>',
    '<form><label for="f">상품</label><select id="f" name="product_name"><option>토너</option></select></form>',
])
def test_login_search_and_filter_forms_are_not_personal(markup):
    assert not consent_warning(with_body(markup))


@pytest.mark.parametrize("markup", [
    '<form><label for="n">이름</label><input id="n" type="text" name="name" required>'
    '<label for="t">전화</label><input id="t" type="tel" name="t" required><button>문의</button></form>',
    '<form><label for="e">이메일</label><input id="e" type="email" required><button>구독</button></form>',
    '<form><label for="n">이름</label><input id="n" type="text" name="guest_phone" required><button>문의</button></form>',
])
def test_inquiry_and_subscribe_forms_without_consent_are_still_warned(markup):
    assert "동의" in consent_warning(with_body(markup))


# ── 20. unobserve 는 등장 연출 관찰자일 때만(reveal-rules 오판정) ──

def test_unobserve_in_a_reveal_observer_is_warned_but_in_a_count_up_observer_is_not():
    reveal = "const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('is-visible'); io.unobserve(e.target); } }));"
    count_up = "const co = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { startCount(e.target); co.unobserve(e.target); } }));"
    assert warned(with_script(reveal), "reveal-rules")
    assert not warned(mutate("</body>", f"<script>{count_up}</script></body>"), "reveal-rules")


# ── 21. 클래스로 이탤릭을 되돌린 em(korean-italic 오판정) ──

def test_em_reset_through_its_class_is_not_warned_but_a_classless_em_still_is():
    reset = ".hl { font-style: normal; }"
    assert not italic_details(with_markup_and_rule('<p><em class="hl">모든 상품</em></p>', reset))
    assert not italic_details(with_markup_and_rule('<p><em class="x hl">모든 상품</em></p>', "em.hl { font-style: normal; }"))
    assert "<em>" in italic_details(with_markup_and_rule('<p><em class="hl">모든</em> <em>상품</em></p>', reset))
    assert "<em>" in italic_details(with_markup_and_rule('<p><em class="hl">모든 상품</em></p>', ".hl { color: red; }"))


# ── 22. 속성 이름 없는 transition 과 더한 레이아웃 속성(motion-props 놓침) ──

@pytest.mark.parametrize("rule", [
    ".a { transition: .3s ease; }",
    ".a { transition: 200ms; }",
    ".a { transition: opacity .2s, 0.3s ease; }",
    ".a { transition: font-size .2s; }",
    ".a { transition: gap .2s; }",
    ".a { transition: inset .2s; }",
    ".a { transition-property: grid-template-rows; }",
    ".a { transition: grid-template-columns .2s; }",
])
def test_implicit_all_and_added_layout_transitions_are_warned(rule):
    assert "transition" in motion_hits(rule)


@pytest.mark.parametrize("rule", [
    ".a { transition: opacity .3s cubic-bezier(0, 0, 1, 1); }",
    ".a { transition: transform 200ms, opacity 200ms; }",
    ".a { transition: var(--t); }",
    ".a { transition-duration: .3s; }",
])
def test_named_property_transitions_are_not_implicit_all(rule):
    assert not motion_hits(rule)


# ── 23. 감싸개 안의 자동 재생 단추(b-reduced 놓침) ──

@needs_browser
@pytest.mark.parametrize("button_attrs", ['data-autoplay-toggle aria-label="자동 재생 일시정지"', 'aria-label="슬라이드 멈춤"'])
def test_real_browser_reduced_catches_a_pause_button_inside_a_wrapper(tmp_path, button_attrs):
    from test_check_html import browser_errors
    button = '<button class="icon-btn hero__pause" type="button" data-autoplay-toggle aria-pressed="false" aria-label="자동 재생 일시정지">||</button>'
    text = mutate(button, f'<div class="hero__controls"><button class="icon-btn" type="button" {button_attrs}>||</button></div>')
    text = text.replace("if (!hasAutoplay) { button.hidden = true; return; }", "").replace(
        "element.closest('section').querySelector('[data-autoplay-toggle]')", "null")

    assert "b-reduced" in browser_errors(tmp_path, text)
