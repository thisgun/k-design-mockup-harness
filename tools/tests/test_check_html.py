"""tools/check_html.py 시험. 합성 픽스처(tests/fixtures)만 쓴다.

  python -m pytest tools/tests -p no:cacheprovider
  CHECK_HTML_BROWSER=1 을 주면 Playwright로 실제 브라우저 검사도 시험한다(인터넷 필요, 15초 안팎).
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(TOOLS))

import check_html as ch  # noqa: E402
import check_html_browser as cb  # noqa: E402
import check_html_css as cc  # noqa: E402

# --browser 없이 돌리면 브라우저 항목 전부와 금지 단어(--forbid-file 없음) 하나가 미검증으로 남는다
NO_BROWSER_UNVERIFIED = len(cb.BROWSER_CHECKS) + 1


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def static(text: str, forbid: list | None = None) -> list:
    return ch.run_static(ch.parse_document(text), forbid)


def keys(found: list, level: str) -> set:
    return {item.key for item in found if item.level == level}


def details(found: list, key: str) -> tuple:
    return next(item.details for item in found if item.key == key)


def mutate(old: str, new: str, name: str = "good.html") -> str:
    text = load(name)
    assert old in text, f"픽스처에 '{old}'가 없습니다"
    return text.replace(old, new)


# ── 픽스처 전체 판정 ──

def test_good_fixture_has_no_errors_or_warnings():
    found = static(load("good.html"), forbid=[])
    assert keys(found, ch.ERROR) == set()
    assert keys(found, ch.WARN) == set()


def test_bad_structure_fixture_reports_structure_errors():
    found = static(load("bad-structure.html"))
    assert keys(found, ch.ERROR) == {"lang", "viewport", "external", "hidden-rule", "reduced-motion", "local-address", "h1", "landmarks"}
    assert "nav, footer" in next(item.message for item in found if item.key == "landmarks")
    assert [d.split(": ")[1] for d in details(found, "local-address")] == ["localhost", "file:", "127.0.0."]


def test_bad_colors_fixture_flags_only_literals_outside_tokens():
    found = static(load("bad-colors.html"))
    css = details(found, "css-color")
    assert [d.rsplit("→ ", 1)[1] for d in css] == ["#fff", "rgba(0, 0, 0, 0.4)", "hsl(200 50% 50%)", "Red", "#333333", "oklch(70% 0.1 200)", "gold", "#0f0"]
    joined = " ".join(css)
    for allowed in ("#123456", "blue", "tan", "c-red", "rgb(var", "#abcdef", "#ffffff"):
        assert allowed not in joined


def test_bad_colors_fixture_flags_inline_svg_and_script_colors():
    inline = details(static(load("bad-colors.html")), "inline-color")
    colors = [d.rsplit(": ", 1)[1] for d in inline]
    assert colors == ["#ff0000", "#00ff00", "navy", "#000", "white", "#abc", "rgb(1, 2, 3)"]
    assert not any("url(#grad)" in d or "none" in d for d in inline)


def test_bad_external_fixture_flags_every_disallowed_address():
    found = static(load("bad-external.html"))
    external = " ".join(details(found, "external"))
    for url in ("http://cdn.jsdelivr.net/gh/orioncactus", "swiper@11.0.0", "unpkg.com", "../../evil", "images.example.com/a.jpg",
                "//images.example.com/b.webp", "b2.webp", "maps.example.com", "fonts.example.com", "hero.jpg", "c.png"):
        assert url in external
    assert "https://example.com/" not in external  # a href는 제외
    assert len(details(found, "external")) == 11


def test_bad_external_fixture_flags_sri_and_css_mode_but_not_comments():
    found = static(load("bad-external.html"))
    assert len(details(found, "swiper-sri")) == 2
    assert details(found, "css-mode") == ("36행: cssMode: true",)


def test_bad_scripts_fixture_reports_all_script_warnings():
    found = static(load("bad-scripts.html"))
    assert keys(found, ch.ERROR) == set()
    # keep-all: 이 픽스처의 CSS에 word-break: keep-all이 없어 한글 줄바꿈 주의가 함께 나온다(새 타이포 검사).
    assert keys(found, ch.WARN) == {
        "swiper-dcl", "swiper-guard", "theme-init", "theme-toggle", "inner-html", "console-log", "img-alt",
        "autoplay-pause", "data-section", "dialog-drawer", "long-swipes", "skip-link", "meta-description", "color-scheme",
        "keep-all", "theme-meta",
    }
    assert len(details(found, "img-alt")) == 2


# ── 항목별 경계 ──

# 한도를 1,200/1,600에서 1,500/2,000으로 올렸다. 낮은 한도 때문에 생성 에이전트가 여러 줄을 한 줄에 몰아 써서
# 읽기 어려운 시안이 나왔기 때문이다(html-from-prompt도 같은 값으로 고쳤다).
@pytest.mark.parametrize("extra, expected", [(1200, None), (1500, None), (1501, ch.WARN), (2000, ch.WARN), (2001, ch.ERROR)])
def test_line_limits(extra, expected):
    text = "<p></p>\n" * extra
    found = [item for item in ch.check_lines(ch.parse_document(text))]
    assert (found[0].level if found else None) == expected


def test_line_limit_basis_quotes_the_same_numbers():
    assert (ch.SOFT_LINE_LIMIT, ch.HARD_LINE_LIMIT) == (1500, 2000)
    assert "1,500" in ch.CHECKS["lines"].basis and "2,000" in ch.CHECKS["lines"].basis
    assert "상한" in ch.CHECKS["lines"].basis and "이내 권장" not in ch.CHECKS["lines"].basis


def test_lang_accepts_regional_korean_and_reports_missing_html():
    assert ch.check_lang(ch.parse_document('<html lang="ko-KR">')) == []
    assert "없음" in ch.check_lang(ch.parse_document("<p>"))[0].message


def test_viewport_needs_device_width():
    bad = mutate("width=device-width, initial-scale=1", "initial-scale=1")
    assert "viewport" in keys(static(bad), ch.ERROR)


def test_hidden_rule_accepted_in_layer_but_not_in_media():
    rule = "[hidden] { display: none !important; }"
    assert "hidden-rule" not in keys(static(mutate(rule, "@layer base { .x, [hidden] { display: none !important; } }")), ch.ERROR)
    assert "hidden-rule" in keys(static(mutate(rule, "@media (min-width: 1px) { [hidden] { display: none !important; } }")), ch.ERROR)
    assert "hidden-rule" in keys(static(mutate(rule, "[hidden] { display: none; }")), ch.ERROR)


def test_reduced_motion_found_in_script_only():
    text = mutate("@media (prefers-reduced-motion: reduce)", "@media (min-width: 1px)")
    assert "reduced-motion" not in keys(static(text), ch.ERROR)  # JS의 matchMedia가 남아 있다
    text = text.replace("matchMedia('(prefers-reduced-motion: reduce)')", "matchMedia('(min-width: 1px)')")
    assert "reduced-motion" in keys(static(text), ch.ERROR)


def test_swiper_sri_hash_mismatch_is_error():
    found = static(mutate("sha384-TmUUNA9gRm9", "sha384-AAAANA9gRm9"))
    assert "해시" in details(found, "swiper-sri")[0]


def test_new_window_swiper_is_recognized():
    text = mutate("const swiper = new Swiper(element, options);", "const swiper = new window.Swiper(element, options);")
    text = text.replace("if (typeof Swiper === 'undefined')", "if (typeof window.Swiper !== 'function')")
    assert keys(static(text), ch.WARN) == set()


def without_sliders(text: str) -> str:
    """good.html에서 Swiper와 슬라이더 마크업을 모두 걷어 낸 슬라이더 없는 페이지."""
    text = re.sub(r"<link[^>]*swiper[^>]*>|<script[^>]*swiper-bundle[^>]*></script>", "", text)
    text = re.sub(r'class="swiper[^"]*"', 'class="plain"', text)
    text = text.replace("data-slider=", "data-block=")
    return text.replace("new Swiper(element, options)", "Object.assign({}, options)")


def test_page_without_any_slider_is_not_warned_about_swiper():
    # 규칙은 "슬라이더가 있으면 Swiper"라는 조건부이므로, 슬라이더가 없는 구성은 주의가 아니다.
    assert "swiper-dcl" not in keys(static(without_sliders(load("good.html"))), ch.WARN)


def test_handmade_slider_without_swiper_is_warned():
    text = without_sliders(load("good.html")).replace("</main>", '<div class="slider">x</div></main>')
    assert "swiper-dcl" in keys(static(text), ch.WARN)


def test_swiper_link_in_head_alone_is_not_a_slider():
    text = without_sliders(load("good.html")).replace(
        "</head>", '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swiper@12.2.0/swiper-bundle.min.css"></head>', 1)
    assert "swiper-bundle" in text
    assert "swiper-dcl" not in keys(static(text), ch.WARN)


def test_form_control_with_slider_class_is_not_a_slider():
    snippet = '<input type="range" class="range-slider"><label class="slider-label">값</label>'
    text = without_sliders(load("good.html")).replace("</main>", snippet + "</main>")
    assert "swiper-dcl" not in keys(static(text), ch.WARN)


def test_swiper_markup_without_new_swiper_is_warned():
    text = mutate("new Swiper(element, options)", "Object.assign({}, options)")
    assert "swiper-dcl" in keys(static(text), ch.WARN)


def with_body(snippet: str) -> str:
    """good.html의 <main> 끝에 마크업 한 조각을 덧붙인다."""
    return mutate("</main>", snippet + "</main>")


def test_input_without_label_is_error():
    assert "form-label" in keys(static(with_body('<input type="text" name="q">')), ch.ERROR)


def test_select_and_textarea_without_label_are_errors():
    for snippet in ('<select><option>가</option></select>', "<textarea></textarea>"):
        assert "form-label" in keys(static(with_body(snippet)), ch.ERROR), snippet


def test_labeled_form_controls_pass():
    for snippet in (
        '<label for="q">검색</label><input id="q" type="text">',
        '<label>검색 <input type="text"></label>',
        '<input type="text" aria-label="검색">',
        '<input type="hidden" name="t">',
        '<input type="submit" value="보내기">',
        '<h3 id="x">크기</h3><select aria-labelledby="x"><option>가</option></select>',
        '<textarea title="문의"></textarea>',
    ):
        assert "form-label" not in keys(static(with_body(snippet)), ch.ERROR), snippet


def test_icon_only_button_and_link_without_name_are_errors():
    for snippet in ('<button type="button"><svg aria-hidden="true"></svg></button>', '<a href="#top"><svg aria-hidden="true"></svg></a>'):
        assert "icon-name" in keys(static(with_body(snippet)), ch.ERROR), snippet


def test_named_buttons_and_links_pass():
    for snippet in (
        '<button type="button">닫기</button>',
        '<button aria-label="닫기"><svg></svg></button>',
        '<button title="닫기"></button>',
        '<a href="#top"><span class="sr-only">홈</span><svg aria-hidden="true"></svg></a>',
        '<a href="#top"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="홈"></a>',
        '<a id="anchor-only"></a>',
    ):
        assert "icon-name" not in keys(static(with_body(snippet)), ch.ERROR), snippet


def test_markup_inside_scripts_and_comments_is_ignored_by_accessibility_checks():
    snippet = '<!-- <button></button> --><script>const html = "<button></button><input>";</script>'
    assert not {"icon-name", "form-label"} & keys(static(with_body(snippet)), ch.ERROR)


def with_css(rule: str) -> str:
    """good.html의 <style> 맨 끝에 규칙 한 줄을 덧붙인다."""
    return mutate("</style>", rule + "\n</style>")


def test_missing_color_scheme_declaration_is_warning():
    missing = mutate("color-scheme: light dark;", "")
    assert "color-scheme" in keys(static(missing), ch.WARN)
    assert "color-scheme" not in keys(static(load("good.html")), ch.WARN)


def test_color_scheme_in_any_rule_counts():
    text = mutate("color-scheme: light dark;", "").replace("</style>", ':root[data-theme="dark"] { color-scheme: dark; }\n</style>', 1)
    assert "color-scheme" not in keys(static(text), ch.WARN)


def test_text_smaller_than_12px_is_warning():
    for rule in (".a { font-size: 11px; }", ".a { font-size: 11.99px; }", ".a { font-size: 0.74rem; }", ".a { font-size: .7em !important; }"):
        found = static(with_css(rule))
        assert "small-text" in keys(found, ch.WARN), rule
        assert any("행 .a" in line for line in details(found, "small-text")), rule


def test_small_text_in_em_says_it_assumed_16px_and_points_to_rem():
    # 큰 숫자 옆 단위처럼 부모가 크면 .32em 도 실제로는 크다. 정적 검사는 부모를 모르니 그 사실과 문서의 해결을 함께 알린다
    em_line = details(static(with_css(".unit { font-size: .32em; }")), "small-text")
    px_line = details(static(with_css(".a { font-size: 11px; }")), "small-text")
    assert any("16px 기준" in line and "rem" in line for line in em_line)
    assert not any("16px 기준" in line for line in px_line)


def test_text_of_12px_or_more_and_dynamic_sizes_pass():
    for rule in (
        ".a { font-size: 12px; }", ".a { font-size: 0.75rem; }", ".a { font-size: 16px; }", ".a { font-size: var(--fs-small); }",
        ".a { font-size: clamp(11px, 2vw, 16px); }", ".a { font-size: 0; }", ".a { line-height: 11px; }",
    ):
        assert "small-text" not in keys(static(with_css(rule)), ch.WARN), rule


def test_template_content_is_ignored_by_accessibility_checks():
    # <template> 안은 렌더되지 않는 자리표시다(스크립트가 복제한 뒤 이름·레이블을 채운다).
    snippet = '<template id="tpl"><button type="button"><svg aria-hidden="true"></svg></button><input type="text"></template>'
    assert not {"icon-name", "form-label"} & keys(static(with_body(snippet)), ch.ERROR)


def test_missing_or_dangling_skip_link_is_warning():
    missing = mutate('<a class="skip-link" href="#top">본문 바로가기</a>\n', "")
    assert "skip-link" in keys(static(missing), ch.WARN)
    dangling = mutate('href="#top">본문 바로가기', 'href="#nowhere">본문 바로가기')
    assert "skip-link" in keys(static(dangling), ch.WARN)


def test_missing_or_blank_meta_description_is_warning():
    missing = mutate('<meta name="description" content="합성 시안: 검사 도구 시험용 페이지입니다.">\n', "")
    assert "meta-description" in keys(static(missing), ch.WARN)
    blank = mutate('content="합성 시안: 검사 도구 시험용 페이지입니다."', 'content=" "')
    assert "meta-description" in keys(static(blank), ch.WARN)


def test_css_mode_false_is_allowed():
    text = mutate("const COMMON = { grabCursor: true,", "const COMMON = { cssMode: false, grabCursor: true,")
    assert "css-mode" not in keys(static(text), ch.ERROR)


def test_top_level_declaration_outside_rules_is_color_error():
    text = mutate("[hidden] { display: none !important; }", "[hidden] { display: none !important; }\ncolor: #123;")
    assert "(규칙 밖)" in details(static(text), "css-color")[0]


def test_theme_toggle_button_missing_but_code_present():
    text = mutate("data-theme-toggle aria-pressed=\"false\" aria-label=\"다크 모드 전환\"", "aria-label=\"설정\"")
    text = text.replace("document.querySelectorAll('[data-theme-toggle]')", "document.querySelectorAll('.settings')")
    assert len(details(static(text), "theme-toggle")) == 1


def test_theme_toggle_recognized_by_aria_label():
    tag = ch.Tag("button", {"aria-label": "Dark mode"}, 1, False)
    assert ch.is_theme_button(tag)
    assert not ch.is_theme_button(ch.Tag("a", {"data-theme": "x"}, 1, False))


def test_autoplay_pause_resume_is_warned():
    text = mutate("swiper.autoplay.start(); else swiper.autoplay.stop();", "swiper.autoplay.resume(); else swiper.autoplay.pause();")
    message = next(item.message for item in static(text) if item.key == "autoplay-pause")
    assert "stop()/start()" in message


def test_autoplay_false_needs_no_pause_button():
    text = load("bad-scripts.html").replace("autoplay: { delay: 3000 }", "autoplay: false")
    assert "autoplay-pause" not in keys(static(text), ch.WARN)


def test_autoplay_trace_from_button_label_only():
    text = mutate("if (paused) swiper.autoplay.start(); else swiper.autoplay.stop();", "void paused;")
    assert "autoplay-pause" not in keys(static(text), ch.WARN)


def test_forbidden_words_are_case_insensitive(tmp_path):
    word_file = tmp_path / "words.txt"
    word_file.write_text("# 주석 줄\n\n새벽정원\nSWIPER-SLIDE\n없는단어\n", encoding="utf-8")
    words = ch.read_forbid_words(word_file)
    assert words == ["새벽정원", "SWIPER-SLIDE", "없는단어"]
    hits = details(static(load("good.html"), words), "forbid")
    assert len(hits) == 2 and hits[0].startswith('"새벽정원" 2곳')


def test_forbid_skipped_is_unverified():
    found = static(load("good.html"))
    assert keys(found, ch.UNVERIFIED) == {"forbid"}


def test_parse_document_skips_non_js_scripts_and_external_scripts():
    doc = ch.parse_document('<script type="application/ld+json">{"a": "innerHTML"}</script><script src="x.js"></script><script>a()</script>')
    assert [block.code for block in doc.scripts] == ["a()"]


def test_line_count_without_trailing_newline():
    assert ch.parse_document("a\nb").line_count == 2
    assert ch.parse_document("a\nb\n").line_count == 2
    assert ch.parse_document("").line_count == 0


@pytest.mark.parametrize("url, allowed", [
    ("https://cdn.jsdelivr.net/npm/swiper@12.2.0/swiper-bundle.min.js", True),
    ("https://cdn.jsdelivr.net/npm/swiper@12.2.0/swiper-bundle.min.css", True),
    ("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.css", True),
    ("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/x.js", False),
    ("https://cdn.jsdelivr.net/npm/swiper@12.2.0/swiper-bundle.min.js?v=1", False),
    ("https://cdn.jsdelivr.net/npm/swiper@12.2.0/swiper.mjs", False),
    ("https://cdn.jsdelivr.net.evil.example/npm/swiper@12.2.0/a.js", False),
    ("https://user@cdn.jsdelivr.net/npm/swiper@12.2.0/a.js", False),
    ("http://cdn.jsdelivr.net/npm/swiper@12.2.0/a.js", False),
])
def test_allowlist(url, allowed):
    assert ch.is_allowed_remote(url) is allowed


# ── CSS·JS 읽기 도구 ──

def test_mask_css_keeps_length_and_lines():
    css = '/* a\n#fff */ .x { content: "red"; background: url(data:a;b{c}) }\n'
    masked = cc.mask_css(css)
    assert len(masked) == len(css) and masked.count("\n") == css.count("\n")
    assert "#fff" not in masked and "red" not in masked and "{c}" not in masked
    assert 'url("x")' in cc.mask_css('url("x")', mask_strings=False)


def test_mask_css_handles_unterminated_comment_and_string():
    assert cc.mask_css("/* 끝없음").strip() == ""
    assert cc.mask_css('.a { content: "끝없음').startswith(".a")
    assert cc.mask_css("url(  'x')") == "url(  ' ')"
    assert "#fff" not in cc.mask_css('.a { content: "a\\"#fff"; }')


def test_parse_css_survives_broken_braces():
    top, rules, stray = cc.parse_css("} .a { color: x; .b { y: z } } .c { d: e")
    assert stray == (0,)
    assert [rule.prelude for rule in rules] == [".a", ".c"]
    assert rules[0].children[0].declarations[0].prop == "y"
    assert rules[1].declarations[0].value == "e"
    assert top == ()


def test_strip_js_comments_keeps_strings():
    js = "const u = 'https://x'; // 주석 cssMode: true\n/* 블록 */ const t = `a//b`;"
    stripped = cc.strip_js_comments(js)
    assert "https://x" in stripped and "a//b" in stripped
    assert "cssMode" not in stripped and "블록" not in stripped
    assert cc.strip_js_comments("a /* 끝없음") == "a " + " " * len("/* 끝없음")


@pytest.mark.parametrize("value, prop, expected", [
    ("#abcde", "color", []),
    ("#ABCDEF80", "color", ["#ABCDEF80"]),
    ("color(display-p3 1 0 0)", "color", ["color(display-p3 1 0 0)"]),
    ("color-mix(in srgb, var(--a) 40%, transparent)", "color", []),
    ("rgb(from var(--a) r g b / .5)", "color", []),
    ("rgb(0 0 0 / var(--alpha))", "color", ["rgb(0 0 0 / var(--alpha))"]),
    ("tomato 1s ease", "animation", []),
    ("Tan", "font-family", []),
    ("1px solid tomato !important", "border", ["tomato"]),
    ("var(--c-white)", "color", []),
    ("currentColor", "fill", []),
])
def test_find_colors(value, prop, expected):
    assert cc.find_colors(value, prop) == expected


@pytest.mark.parametrize("prelude, parent, expected", [
    (":root", False, True),
    (':root[data-theme="dark"], :root:not([data-theme="light"])', False, True),
    (":root .x", False, False),
    ("html", False, False),
    ("", False, False),
    ('&[data-theme="dark"]', True, True),
    ('&[data-theme="dark"]', False, False),
])
def test_is_token_selector(prelude, parent, expected):
    assert cc.is_token_selector(prelude, parent) is expected


def test_token_nested_rule_and_layer_context():
    css = '@layer t { :root { --a: #fff; &[data-theme="dark"] { --a: #000; } } } @supports (x: y) { :root { --b: #111; } }'
    _, rules, _ = cc.parse_css(cc.mask_css(css))
    flagged = [decl.value for _, decl in cc.iter_value_declarations(rules)]
    assert flagged == ["#111"]


def test_split_selectors_ignores_commas_in_parentheses():
    assert cc.split_selectors(":is(a, b) .c, d") == [":is(a,b).c", "d"]


# ── 명령줄 ──

def test_main_text_output_and_exit_code(capsys):
    assert ch.main([str(FIXTURES / "good.html")]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[-1] == f"오류 0개, 주의 0개, 미검증 {NO_BROWSER_UNVERIFIED}개"


def test_main_json_output(capsys):
    assert ch.main([str(FIXTURES / "bad-external.html"), "--json"]) == 1
    first, last = capsys.readouterr().out.strip().splitlines()
    payload = json.loads(first)
    assert payload["errors"] == 3 and payload["unverified"] == NO_BROWSER_UNVERIFIED
    assert len(next(item for item in payload["findings"] if item["key"] == "external")["details"]) == 11
    # 스킵 링크·meta description·color-scheme이 없어 주의가 3개, word-break: keep-all이 없어(새 타이포 검사) 1개,
    # 머리의 테마 구성(theme-meta)이 없어 1개 늘었다
    assert last == f"오류 3개, 주의 8개, 미검증 {NO_BROWSER_UNVERIFIED}개"


def test_main_truncates_long_detail_lists(capsys):
    ch.main([str(FIXTURES / "bad-external.html")])
    assert "외 3곳" in capsys.readouterr().out


def test_main_missing_files_exit_2(capsys, tmp_path):
    assert ch.main([str(tmp_path / "없음.html")]) == 2
    assert ch.main([str(FIXTURES / "good.html"), "--forbid-file", str(tmp_path / "없음.txt")]) == 2
    out = capsys.readouterr().out
    assert "HTML 파일 읽기 실패" in out and "금지 단어 파일 읽기 실패" in out


def test_main_undecodable_file_exit_2(capsys, tmp_path):
    bad = tmp_path / "bad.html"
    bad.write_bytes(b"\xff\xfe\x00broken")
    assert ch.main([str(bad)]) == 2
    assert "UnicodeDecodeError" in capsys.readouterr().out


def test_main_browser_results_are_merged(capsys, monkeypatch):
    fake = [(cb.ERROR, "b-mega", "열리지 않음", ()), (cb.UNVERIFIED, "b-dark", "멈춤", ())]
    monkeypatch.setattr(ch, "run_browser_checks", lambda path, engine: fake)
    assert ch.main([str(FIXTURES / "good.html"), "--browser"]) == 1
    out = capsys.readouterr().out
    assert "[오류] 1440 hover 메가메뉴(브라우저): 열리지 않음" in out
    assert out.strip().splitlines()[-1] == "오류 1개, 주의 0개, 미검증 2개"


def test_main_says_browser_checks_ran(capsys, monkeypatch):
    # 모델이 --browser가 실제로 돌았는지 출력만 보고 알 수 있어야 한다.
    fake = [(cb.ERROR, "b-mega", "열리지 않음", ()), (cb.UNVERIFIED, "b-dark", "멈춤", ())]
    monkeypatch.setattr(ch, "run_browser_checks", lambda path, engine: fake)
    ch.main([str(FIXTURES / "good.html"), "--browser"])
    lines = capsys.readouterr().out.strip().splitlines()
    total = len(cb.BROWSER_CHECKS)
    assert lines[1] == f"브라우저 검사: 실행함({total}항목 중 통과 {total - 2}, 실패 1, 미검증 1)"


def test_main_says_browser_checks_did_not_run(capsys):
    ch.main([str(FIXTURES / "good.html")])
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[1] == "브라우저 검사: 실행 안 함(--browser를 주지 않았습니다)"


def test_command_line_end_to_end():
    result = subprocess.run(
        [sys.executable, str(TOOLS / "check_html.py"), str(FIXTURES / "bad-structure.html")],
        capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, check=False,
    )
    assert result.returncode == 1
    # 슬라이더가 없는 페이지는 Swiper 주의(swiper-dcl)를 받지 않는다. 주의 7개는 테마 초기화, 다크 토글, 스킵 링크,
    # meta description, color-scheme, 사이드메뉴, 새 타이포 검사의 keep-all(이 픽스처 CSS에 word-break: keep-all이 없다),
    # 그리고 머리의 테마 구성(theme-meta).
    assert result.stdout.strip().splitlines()[-1] == f"오류 8개, 주의 8개, 미검증 {NO_BROWSER_UNVERIFIED}개"


def test_title_and_basis_fallback():
    assert ch.title_of("모름") == "모름" and ch.basis_of("모름") == ""
    assert ch.basis_of("b-console") == "C9"


# ── 브라우저 모듈의 순수 함수 ──

def test_browser_checks_unverified_without_playwright(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    results = cb.run_browser_checks(FIXTURES / "good.html")
    assert {r[0] for r in results} == {cb.UNVERIFIED} and len(results) == len(cb.BROWSER_CHECKS)
    assert "pip install playwright" in results[0][2]


def test_browser_judges():
    survey = {375: {"scrollWidth": 400, "innerWidth": 375, "swipers": 2, "idle": ["hero"]},
              1440: {"scrollWidth": 1440, "innerWidth": 1440, "swipers": 2, "idle": ["hero"]}}
    assert cb.judge_overflow(survey)[1] == ["375px: scrollWidth 400 > innerWidth 375"]
    assert cb.judge_swiper(survey)[1] == ["hero (375·1440px)"]
    # 슬라이더가 없는 페이지는 통과한다(정적 검사 swiper-dcl 과 같은 조건부 규칙)
    assert cb.judge_swiper({1440: {"swipers": 0, "idle": []}, 375: {"swipers": 0, "idle": []}}) is None
    assert cb.judge_overflow({1440: survey[1440]}) is None


def test_overlapping_controls_are_reported_with_the_widths_where_it_happens():
    survey = {375: {"overlaps": ["담기 ↔ stock__bar"]},
              1440: {"overlaps": ["담기 ↔ stock__bar"]}}

    message, details = cb.judge_overlap(survey)

    assert "1곳" in message
    assert details == ["담기 ↔ stock__bar (375·1440px)"]
    assert cb.judge_overlap({375: {"overlaps": []}}) is None
    assert cb.judge_overlap({375: {}}) is None


def test_squeezed_text_is_reported_with_the_widths_where_it_happens():
    survey = {375: {"squeezed": []},
              1024: {"squeezed": ["상담만 받으셔도 됩니다"]},
              1440: {"squeezed": ["상담만 받으셔도 됩니다"]}}

    message, details = cb.judge_squeezed(survey)

    assert "1곳" in message
    assert details == ["상담만 받으셔도 됩니다 (1024·1440px)"]
    assert cb.judge_squeezed({375: {"squeezed": []}}) is None


def test_text_shrunk_inside_a_drawing_is_reported_with_widths():
    survey = {375: {"svgText": ["압력계 7.0px"]}, 1024: {"svgText": ["압력계 7.0px"]}, 1440: {"svgText": []}}

    message, details = cb.judge_svg_text(survey)

    assert "1곳" in message and details == ["압력계 7.0px (375·1024px)"]
    assert cb.judge_svg_text({375: {}, 1440: {"svgText": []}}) is None


def test_a_group_name_beside_the_choices_in_safari_is_reported_with_widths():
    survey = {375: {"legends": ["구분"]}, 1024: {}, 1440: {"legends": ["구분"]}}

    message, details = cb.judge_legend_grid(survey)

    assert "grid-column: 1 / -1" in message and details == ["구분 (375·1440px)"]
    assert cb.judge_legend_grid({375: {}, 1440: {"legends": []}}) is None


class FakeEngine:
    """Playwright 의 브라우저 하나. 설치돼 있지 않으면 launch 가 예외를 낸다."""

    def __init__(self, installed: bool):
        self.installed, self.asked = installed, []

    def launch(self, **options):
        self.asked.append(options)
        if not self.installed:
            raise RuntimeError("Executable doesn't exist")
        return self


class FakePlaywright:
    def __init__(self, **engines):
        self.__dict__.update(engines)


def test_the_asked_engine_is_opened_and_never_replaced_by_another_browser():
    # 사파리 계열로 봐 달라고 했는데 크롬으로 바꿔 열면, 보지 않은 것을 통과로 알리게 된다
    webkit, chromium = FakeEngine(installed=True), FakeEngine(installed=True)
    assert cb.launch(FakePlaywright(webkit=webkit, chromium=chromium), "webkit") is webkit

    missing = FakePlaywright(webkit=FakeEngine(installed=False), chromium=chromium)
    with pytest.raises(RuntimeError) as error:
        cb.launch(missing, "webkit")

    assert "playwright install webkit" in str(error.value)
    assert chromium.asked == []


def test_main_passes_the_engine_and_names_it_in_the_browser_line(monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(ch, "run_browser_checks", lambda path, engine: asked.append(engine) or [])

    ch.main([str(FIXTURES / "good.html"), "--browser"])
    plain = capsys.readouterr().out
    ch.main([str(FIXTURES / "good.html"), "--browser", "--engine", "webkit"])
    webkit = capsys.readouterr().out

    assert asked == ["chromium", "webkit"]
    assert "브라우저 검사: 실행함(19항목" in plain
    assert "브라우저 검사(webkit): 실행함(19항목" in webkit


def test_engine_without_browser_is_refused_because_nothing_would_be_opened(capsys):
    with pytest.raises(SystemExit) as stop:
        ch.main([str(FIXTURES / "good.html"), "--engine", "webkit"])

    assert stop.value.code == 2 and "--browser" in capsys.readouterr().err


def test_words_split_across_lines_and_faint_text_are_reported_with_widths():
    # 가운뎃점·빗금은 keep-all 이어도 줄바꿈 자리라 「사료 / ·간식」처럼 꺾인다
    survey = {375: {"brokenWords": ["사료·간식은 (category)"], "faint": ["진료 안내 3.21"]},
              1440: {"brokenWords": [], "faint": ["진료 안내 3.21"]}}

    message, details = cb.judge_word_break(survey)
    assert "1곳" in message and details == ["사료·간식은 (category) (375px)"]
    message, details = cb.judge_contrast(survey, ["다크 글 2.80"])
    assert details == ["진료 안내 3.21 (375·1440px)", "다크: 다크 글 2.80"]
    assert cb.judge_word_break({375: {}}) is None
    assert cb.judge_contrast({375: {"faint": []}}, []) is None


def test_footer_popups_opening_off_the_screen_are_reported_per_width():
    assert cb.judge_popups({1440: ["패밀리 사이트 · 아래로 174px"], 375: []})[1] == ["패밀리 사이트 · 아래로 174px (1440px)"]
    assert cb.judge_popups({1440: [], 375: []}) is None


def test_menu_switch_passes_burger_at_959_and_horizontal_menu_at_960():
    narrow = {"nav": [], "burgers": ["전체 메뉴 열기"]}
    wide = {"nav": ["스킨케어", "바디"], "burgers": []}
    assert cb.judge_menu_switch(narrow, wide) is None


def test_menu_switch_reports_a_width_with_no_menu_at_all():
    # 가로 메뉴는 1024 에서야 나오는데 햄버거는 960 부터 숨었다 — 960~1023 에 메뉴가 없다
    narrow = {"nav": [], "burgers": ["전체 메뉴 열기"]}
    wide = {"nav": [], "burgers": []}

    message, details = cb.judge_menu_switch(narrow, wide)

    assert "메뉴가 하나도" in message
    assert len(details) == 1 and details[0].startswith("960px")


def test_menu_switch_reports_burger_missing_at_959_and_still_shown_at_960():
    narrow = {"nav": ["스킨케어"], "burgers": []}
    wide = {"nav": ["스킨케어"], "burgers": ["전체 메뉴 열기"]}

    message, details = cb.judge_menu_switch(narrow, wide)

    assert "메뉴가 하나도" not in message
    assert [d[:5] for d in details] == ["959px", "960px"]


def photo(name: str, **flags) -> dict:
    base = {"name": name, "broken": False, "sized": True, "lazy": True, "inFirst": False, "belowFold": True, "repeat": False}
    return {**base, **flags}


def test_images_report_the_same_photo_twice_in_one_row_once_across_widths():
    twice = photo("p-financier.jpg", repeat=True)

    message, details = cb.judge_images({1440: [twice, twice], 375: [twice, twice]})

    assert "사진" in message
    assert details == [d for d in details if "p-financier.jpg" in d and "같은 줄" in d and "(375·1440px)" in d]
    assert len(details) == 1


def test_images_pass_when_sized_loaded_and_lazy_only_below_the_first_screen():
    hero = photo("hero-1.jpg", lazy=False, inFirst=True, belowFold=False)
    card = photo("p-tart.jpg")
    assert cb.judge_images({1440: [hero, card], 375: [hero, card]}) is None
    assert cb.judge_images({1440: [], 375: []}) is None


def test_images_report_broken_file_and_missing_size_once_across_widths():
    missing = photo("p-tarte.jpg", broken=True, sized=False)

    message, details = cb.judge_images({1440: [missing], 375: [missing]})

    assert "사진" in message
    assert any("p-tarte.jpg" in d and "불러오지 못했" in d and "(375·1440px)" in d for d in details)
    assert any("p-tarte.jpg" in d and "width·height" in d for d in details)
    assert len(details) == 2


def test_images_report_lazy_hero_and_eager_photo_below_the_first_screen():
    lazy_hero = photo("hero-1.jpg", lazy=True, inFirst=True, belowFold=False)
    eager_card = photo("p-cookie.jpg", lazy=False)

    _, details = cb.judge_images({1440: [lazy_hero, eager_card], 375: []})

    assert any("hero-1.jpg" in d and "첫 화면에 보이는데" in d for d in details)
    assert any("p-cookie.jpg" in d and "첫 화면 아래인데" in d for d in details)


def test_browser_helpers():
    assert cb.backdrop_point({"left": 0, "right": 300, "width": 375, "height": 800}) == (337.5, 400)
    assert cb.backdrop_point({"left": 100, "right": 375, "width": 375, "height": 800}) == (50, 400)
    assert cb.backdrop_point({"left": 0, "right": 375, "width": 375, "height": 800}) is None
    assert cb.to_result("b-dark", None) == ()
    assert cb.guarded("b-dark", lambda: 1 / 0)[0][0] == cb.UNVERIFIED

    def short_page():
        raise cb.Unverifiable("짧음")
    assert cb.guarded("b-header", short_page) == ((cb.UNVERIFIED, "b-header", "짧음", ()),)


# ── 실제 브라우저(선택) ──

needs_browser = pytest.mark.skipif(os.environ.get("CHECK_HTML_BROWSER") != "1", reason="CHECK_HTML_BROWSER=1 일 때만 실행")


@needs_browser
def test_real_browser_good_fixture_passes():
    results = cb.run_browser_checks(FIXTURES / "good.html")
    assert results == []


@needs_browser
def test_real_browser_catches_broken_copy(tmp_path):
    swaps = [
        ("observer.observe(document.querySelector('.sentinel'));", ""),
        ("trigger.addEventListener('mouseenter', () => setOpen(true));", ""),
        ("if (event.target === dialog || event.target.closest('[data-close], a')) dialog.close();", ""),
        ("if (!hasAutoplay) { button.hidden = true; return; }", ""),
        ("root.dataset.theme = next;", ""),
        ("--c-bg: #ffffff", "--c-bg: #fbf6ec"),
        ('<footer class="footer"', '<div style="width: 1600px; height: 4px"></div>'
                                   '<div style="width: 40px"><p>좁은 칸에 갇혀 한 글자씩 줄이 바뀌는 긴 설명 문장입니다</p></div>'
                                   '<div><p style="width: 200px; height: 40px; margin-bottom: -30px; background: #c00"></p>'
                                   '<button type="button">막대에 덮인 버튼</button></div>'
                                   '<footer class="footer"'),
        ("sha384-TmUUNA9gRm9", "sha384-XXXXNA9gRm9"),
        ("@media (min-width: 960px) {\n  .gnb { display: block; }", "@media (min-width: 1024px) { .gnb { display: block; } }\n@media (min-width: 960px) {"),
        # 흐린 글(대비)과, 꼬리에서 아래로 열려 화면 밖으로 나가는 목록(꼬리 펼침)
        ('data-section="footer">', 'data-section="footer"><p style="color: #d4d4d4">흐린 안내 문장입니다</p>'
                                   '<div style="position: relative"><button type="button" aria-expanded="false" '
                                   'onclick="this.nextElementSibling.hidden = !this.nextElementSibling.hidden">패밀리 사이트</button>'
                                   '<ul hidden style="position: absolute; top: 100%; left: 0; width: 200px; height: 300px; margin: 0; '
                                   'background: #fff"><li>관련 사이트</li></ul></div>'
                                   # 절반으로 줄어 7px 로 그려지는 그림 속 글자
                                   '<svg viewBox="0 0 200 40" width="100" height="20"><text y="20" font-size="14">압력계</text></svg>'
                                   # 이름이 칸 하나를 차지하는 선택 묶음(사파리의 묶음 이름)
                                   '<fieldset style="display: grid; min-width: 0; grid-template-columns: 1fr 1fr"><legend>구분</legend>'
                                   '<label><input type="radio" name="k">가</label><label><input type="radio" name="k">나</label></fieldset>'
                                   # 파일 이름이 틀린 사진(사진)
                                   '<img src="img/no-such-photo.jpg" alt="" loading="lazy" width="60" height="60">'),
    ]
    # 이름이 길어지면 화면 밖으로 나가는 목록(긴 이름)
    swaps.append(("</main>", '<ul style="display: flex">' + ''.join(f'<li><h3 style="white-space: nowrap">{name}</h3><p>12,000원</p><a href="#">담기</a></li>' for name in ("도마", "행주", "물병"))
                  + "</ul></main>"))
    text = load("good.html")
    for old, new in swaps:
        text = text.replace(old, new)
    broken = tmp_path / "broken.html"
    broken.write_text(text, encoding="utf-8")
    results = cb.run_browser_checks(broken)
    assert {r[1] for r in results if r[0] in (cb.ERROR, cb.WARN)} == set(cb.BROWSER_CHECKS)


@needs_browser
def test_real_browser_catches_closed_mega_panel_that_still_takes_focus(tmp_path):
    # 투명하게만 숨긴 판은 열리기는 하지만, 닫혀 있는 동안에도 링크가 Tab 포커스와 클릭을 받는다
    text = load("good.html").replace('<div class="mega" id="mega" hidden>', '<div class="mega" id="mega" style="opacity: 0">')
    text = text.replace("panel.hidden = !open;", "panel.style.opacity = open ? 1 : 0;")
    broken = tmp_path / "faded-mega.html"
    broken.write_text(text, encoding="utf-8")

    results = cb.run_browser_checks(broken)

    mega = [r for r in results if r[1] == "b-mega"]
    assert len(mega) == 1 and mega[0][0] == cb.ERROR
    assert "포커스" in mega[0][2] and "토너" in mega[0][3]


@needs_browser
def test_real_browser_measures_drawing_text_at_the_size_it_is_drawn(tmp_path):
    drawing = '<svg viewBox="0 0 200 40" width="{0}" height="{1}" {2}><text y="20" font-size="14">{3}</text></svg>'
    text = load("good.html").replace("</main>", drawing.format(100, 20, "", "줄어든 글") + drawing.format(200, 40, "", "그대로인 글")
                                     + drawing.format(100, 20, "hidden", "숨긴 글") + "</main>", 1)

    found = browser_errors(tmp_path, text)

    assert set(found) == {"b-svg-text"}
    assert found["b-svg-text"][3] == ("줄어든 글 7.0px (375·960·1024·1100·1440px)",)


def choice_group(name: str, css: str, legend_css: str = "") -> str:
    choices = "".join(f'<label><input type="radio" name="{name}">{word}</label>' for word in ("하나", "둘", "셋"))
    return f'<fieldset style="{css}"><legend style="{legend_css}">{name}</legend>{choices}</fieldset>'


@needs_browser
def test_real_browser_finds_a_legend_that_safari_puts_in_the_grid(tmp_path):
    # 사파리는 min-width 를 바꾼 격자 fieldset 의 legend 를 격자 칸 하나로 센다. 크롬에서는 보이지 않으니 짜임으로 찾는다
    columns = "display:grid;grid-template-columns:repeat(3,minmax(0,1fr))"
    grid = columns + ";min-width:0"
    one_column = choice_group("감춘 라디오", "display:grid;min-width:0").replace('type="radio"', 'type="radio" style="position:absolute;opacity:0"')
    one_column = one_column.replace("<label>", "").replace("</label>", "")
    groups = (choice_group("칸에 드는 이름", grid) + choice_group("줄을 다 쓰는 이름", grid, "grid-column:1/-1")
              + choice_group("흐름에서 뺀 이름", grid, "position:absolute;width:1px;height:1px;overflow:hidden")
              + choice_group("칸 수로 다 쓰는 이름", grid, "grid-column:1/span 3") + choice_group("폭을 그대로 둔 묶음", columns)
              + one_column + choice_group("한 칸 격자", "display:grid;min-width:0") + choice_group("가로 줄", "display:flex")
              + choice_group("숨긴 묶음", grid + ";visibility:hidden"))

    found = browser_errors(tmp_path, load("good.html").replace("</main>", groups + "</main>", 1))

    assert found["b-legend-grid"][3] == ("칸에 드는 이름 (375·960·1024·1100·1440px)",)


@needs_browser
def test_real_browser_images_catch_lazy_hero_eager_card_missing_size_and_missing_file(tmp_path):
    dot = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='4' height='4'/%3E"
    text = load("good.html").replace(
        '<main', f'<img src="{dot}" alt="" loading="lazy" width="1200" height="400" style="display:block;width:100%;height:auto">'
                 '<main', 1)
    text = text.replace(
        '<footer class="footer"', f'<img src="{dot}" alt="" style="display:block;width:200px;height:200px">'
                                  '<img src="img/no-such-photo.jpg" alt="" loading="lazy" width="60" height="60">'
                                  '<footer class="footer"', 1)

    details = " ".join(browser_errors(tmp_path, text)["b-img"][3])

    assert "첫 화면에 보이는데" in details and "첫 화면 아래인데" in details
    assert "width·height" in details and "no-such-photo.jpg" in details


@needs_browser
def test_real_browser_images_allow_lazy_photo_in_a_slide_hidden_by_its_parent(tmp_path):
    # 넘기기 전 슬라이드는 부모가 투명하게 숨긴다. 그 사진은 첫 화면 자리에 있어도 지연 로딩이 맞다
    dot = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='4' height='4'/%3E"
    text = load("good.html").replace(
        '<main', f'<div style="opacity: 0; position: absolute; top: 0; left: 0">'
                 f'<img src="{dot}" alt="" loading="lazy" width="400" height="300"></div><main', 1)

    assert "b-img" not in browser_errors(tmp_path, text)


PIXEL_GIF = base64.b64decode("R0lGODlhAQABAIAAAP///wAAACH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==")


def row_page(tmp_path, rows: str) -> str:
    """사진 파일 둘(a.png, b.png — 판정은 주소로 하니 내용은 같은 1×1 그림)을 두고 꼬리 바로 앞에 rows 를 넣은 good.html."""
    for name in ("a.png", "b.png"):
        (tmp_path / name).write_bytes(PIXEL_GIF)
    return load("good.html").replace('<footer class="footer"', rows + '<footer class="footer"', 1)


def card(src: str) -> str:
    return f'<li><img src="{src}" alt="" loading="lazy" width="80" height="80"><p>상품</p></li>'


@needs_browser
def test_real_browser_images_catch_the_same_photo_twice_in_one_row(tmp_path):
    text = row_page(tmp_path, f'<section><ul style="display:flex">{card("a.png")}{card("b.png")}{card("a.png")}</ul></section>')

    details = " ".join(browser_errors(tmp_path, text)["b-img"][3])

    assert "a.png" in details and "같은 줄" in details
    assert "b.png" not in details


@needs_browser
def test_real_browser_images_allow_the_same_photo_in_different_sections(tmp_path):
    text = row_page(tmp_path, f'<section><ul>{card("a.png")}</ul></section><section><ul>{card("a.png")}{card("b.png")}</ul></section>')

    assert "b-img" not in browser_errors(tmp_path, text)


def overlap_page(panel_attr: str, hero_button: bool) -> str:
    # 히어로(바탕색 있는 구역) 아래로 바로가기 판이 음수 여백으로 올라와 겹친다. 둘 다 일반 흐름이다
    button = '<button type="button" style="margin-top: 150px">히어로 단추</button>' if hero_button else ""
    return load("good.html").replace(
        '<footer class="footer"',
        f'<section style="height: 220px; background: #eee"><p>히어로 문구</p>{button}</section>'
        f'<div{panel_attr} style="margin: -60px 40px 0; padding: 20px; background: #fff">'
        '<a href="#best">바로가기</a></div>'
        '<footer class="footer"', 1)


@needs_browser
def test_real_browser_overlap_reports_unmarked_panel_over_the_hero(tmp_path):
    found = browser_errors(tmp_path, overlap_page("", hero_button=False))
    assert "b-overlap" in found and "바로가기" in " ".join(found["b-overlap"][3])


@needs_browser
def test_real_browser_overlap_allows_panel_marked_as_intended(tmp_path):
    assert "b-overlap" not in browser_errors(tmp_path, overlap_page(" data-overlap-ok", hero_button=False))


@needs_browser
def test_real_browser_overlap_still_reports_marked_panel_covering_a_hero_button(tmp_path):
    found = browser_errors(tmp_path, overlap_page(" data-overlap-ok", hero_button=True))
    assert "b-overlap" in found and "히어로 단추" in " ".join(found["b-overlap"][3])


def browser_errors(tmp_path, text: str) -> dict:
    page = tmp_path / "variant.html"
    page.write_text(text, encoding="utf-8")
    return {r[1]: r for r in cb.run_browser_checks(page) if r[0] == cb.ERROR}


@needs_browser
def test_real_browser_drawer_picks_menu_button_when_search_dialog_button_comes_first(tmp_path):
    text = load("good.html").replace(
        '<button class="icon-btn only-narrow" type="button" aria-controls="menu"',
        '<button class="icon-btn" type="button" aria-controls="search" aria-expanded="false" aria-label="검색 열기">검</button>'
        '<button class="icon-btn only-narrow" type="button" aria-controls="menu"', 1)
    text = text.replace('<dialog class="drawer drawer--left" id="menu"', '<dialog id="search" aria-label="검색"></dialog>\n<dialog class="drawer drawer--left" id="menu"', 1)

    assert "b-drawer" not in browser_errors(tmp_path, text)


@needs_browser
def test_real_browser_menu_switch_catches_a_gap_with_no_menu(tmp_path):
    # 햄버거는 960 부터 숨는데 가로 메뉴는 1024 에서야 보인다
    text = mutate("@media (min-width: 960px) {\n  .gnb { display: block; }",
                  "@media (min-width: 1024px) { .gnb { display: block; } }\n@media (min-width: 960px) {")

    found = browser_errors(tmp_path, text)

    assert "b-menu-switch" in found and "메뉴가 하나도" in found["b-menu-switch"][2]


@needs_browser
def test_real_browser_menu_switch_catches_a_burger_left_on_the_desktop(tmp_path):
    text = mutate("  .only-narrow { display: none; }\n", "")

    found = browser_errors(tmp_path, text)

    assert "b-menu-switch" in found and "전체 메뉴 열기" in " ".join(found["b-menu-switch"][3])


@needs_browser
def test_real_browser_menu_switch_allows_an_all_categories_button_beside_the_menu(tmp_path):
    # 카드가 정한 전체 카테고리 단추는 960 이상에서도 주 메뉴 옆에 남는다(사이드메뉴가 아니라 판을 연다)
    text = mutate('<nav class="gnb" aria-label="주 메뉴">',
                  '<button class="icon-btn" type="button" data-mega="all" aria-controls="mega" aria-expanded="false" '
                  'aria-label="전체 카테고리 메뉴">전체</button><nav class="gnb" aria-label="주 메뉴">')

    assert "b-menu-switch" not in browser_errors(tmp_path, text)


@needs_browser
def test_real_browser_reduced_ignores_buttons_that_do_not_pause_a_slider(tmp_path):
    extra = ('<section><button type="button" class="view-display">목록으로 보기</button>'
             '<button type="button" class="video-btn">제품 영상 재생</button></section>')
    text = load("good.html").replace("</main>", extra + "</main>", 1)

    assert "b-reduced" not in browser_errors(tmp_path, text)


def landing_nav(second_href: str) -> str:
    text = load("good.html")
    text = text.replace('<li><button type="button" data-mega="care" aria-controls="mega" aria-expanded="false">스킨케어</button></li>',
                        '<li><a href="#care">스킨케어</a></li>', 1)
    return text.replace('<li><button type="button" data-mega="body" aria-controls="mega" aria-expanded="false">바디</button></li>',
                        f'<li><a href="{second_href}">바디</a></li>', 1)


@needs_browser
def test_real_browser_mega_passes_a_landing_menu_of_section_links(tmp_path):
    # 한 페이지 랜딩: 메뉴 몇 개가 모두 같은 페이지 구역으로 바로 간다. 판을 한 번 더 거칠 필요가 없다
    assert "b-mega" not in browser_errors(tmp_path, landing_nav("#body"))


@needs_browser
def test_real_browser_mega_still_requires_a_panel_when_a_menu_leaves_the_page(tmp_path):
    assert "b-mega" in browser_errors(tmp_path, landing_nav("/body.html"))


@needs_browser
def test_real_browser_word_break_skips_text_hidden_for_screen_readers_without_the_class(tmp_path):
    # 휴대폰 요금표에서 표 머리를 클래스 없이 「눈에만 감추기」로 줄였다 — 1px 칸에서 꺾여도 화면에는 보이지 않는다
    hidden = "position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0)"
    table = (f'<section><table><thead style="{hidden}"><tr><th>횟수·기간 안내</th><th>한 번 요금 계산</th></tr></thead>'
             '<tbody><tr><td>8회</td><td>22,500원</td></tr></tbody></table></section>')
    text = load("good.html").replace("</main>", table + "</main>", 1)

    assert "b-word-break" not in browser_errors(tmp_path, text)


@needs_browser
def test_real_browser_word_break_skips_chinese_and_japanese_which_have_no_spaces(tmp_path):
    # 띄어쓰기가 없는 말은 문장이 통째로 「낱말」이 되어, 줄이 바뀌는 것이 당연한데도 끊김으로 잡혔다
    lines = ('<section><div style="width: 90px"><p lang="zh">综合服务窗口提供电话翻译。</p>'
             '<p lang="ja">電話で通訳をご案内します。</p></div></section>')
    text = load("good.html").replace("</main>", lines + "</main>", 1)

    assert "b-word-break" not in browser_errors(tmp_path, text)


def narrow_line(width: int, words: str) -> str:
    line = f'<section><div style="width: {width}px; font: 16px sans-serif"><p>{words}</p></div></section>'
    return load("good.html").replace("</main>", line + "</main>", 1)


@needs_browser
@pytest.mark.parametrize("words", ["요금은 넉넉한 채(온돌방)", "방은 「온돌방」이라고 불러요"])
def test_real_browser_word_break_allows_the_break_a_browser_makes_beside_brackets(tmp_path, words):
    # keep-all 이어도 여는 괄호 앞과 닫는 괄호 뒤는 줄이 바뀌는 자리다. 칸이 낱말보다 훨씬 넓어도 꺾이고, 읽는 데도 걸리지 않는다
    assert "b-word-break" not in browser_errors(tmp_path, narrow_line(130, words))


@needs_browser
@pytest.mark.parametrize("width, words", [(40, "채(온돌방하나)"), (50, "사료·간식은")])
def test_real_browser_word_break_still_catches_a_split_that_is_not_beside_a_bracket(tmp_path, width, words):
    assert "b-word-break" in browser_errors(tmp_path, narrow_line(width, words))


@needs_browser
@pytest.mark.parametrize("hide", ['hidden', 'style="display: none"'])
def test_real_browser_word_break_also_measures_hidden_tab_panels(tmp_path, hide):
    # 탭은 한 번에 패널 하나만 보여 주므로, 처음 화면에 숨은 패널의 끊김도 재야 한다
    panels = ('<section><div role="tabpanel">첫 패널</div>'
              f'<div role="tabpanel" {hide}><div style="width: 40px"><p>좁은 칸에 갇혀 한 글자씩 줄이 바뀌는 설명</p></div></div></section>')
    text = load("good.html").replace("</main>", panels + "</main>", 1)

    assert "b-word-break" in browser_errors(tmp_path, text)


@needs_browser
def test_real_browser_reduced_still_catches_an_english_pause_button(tmp_path):
    text = load("good.html").replace('aria-label="자동 재생 일시정지"', 'aria-label="Pause autoplay"', 1)
    text = text.replace("if (!hasAutoplay) { button.hidden = true; return; }", "", 1)

    assert "b-reduced" in browser_errors(tmp_path, text)
