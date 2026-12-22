"""여러 파일로 나눈 시안(index.html + assets/) 검사 시험(tools/check_html_assets.py)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_html as ch  # noqa: E402
import check_html_assets as assets  # noqa: E402
from test_check_html import details, keys, load  # noqa: E402

STYLE = re.compile(r"<style>(.*?)</style>", re.DOTALL)
BODY_SCRIPT = re.compile(r"<script>((?:(?!</script>).)*DOMContentLoaded.*?)</script>", re.DOTALL)


def write(folder: Path, name: str, text: str) -> None:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def split_good(folder: Path, extra_css: str = "", extra_js: str = "") -> list:
    """통과하는 단일 파일 픽스처를 정밀 모드 구조(CSS·JS 분리)로 나눠 검사한다."""
    html = load("good.html")
    css, script = STYLE.search(html), BODY_SCRIPT.search(html)
    assert css and script, "good.html의 구조가 바뀌었습니다"
    write(folder, "assets/css/sections.css", css.group(1).strip("\n") + "\n" + extra_css)
    write(folder, "assets/js/ui.js", script.group(1).strip("\n") + "\n" + extra_js)
    html = html.replace(script.group(0), '<script src="assets/js/ui.js"></script>')
    html = html.replace(css.group(0), '<link rel="stylesheet" href="assets/css/sections.css">')
    return check(folder, html)


def check(folder: Path, html: str) -> list:
    return ch.run_static(ch.parse_document(html, folder), [])


def test_split_mockup_gets_the_same_verdict_as_the_single_file(tmp_path):
    found = split_good(tmp_path)

    assert keys(found, ch.ERROR) == set()
    assert keys(found, ch.WARN) == set()


def test_defects_in_linked_files_are_reported_with_their_own_file_and_line(tmp_path):
    found = split_good(
        tmp_path,
        extra_css=".bad { color: #ff0000; font-size: 9px; transition: all .3s; }\n",
        extra_js="console.log('x');\n",
    )

    css_line = (tmp_path / "assets/css/sections.css").read_text(encoding="utf-8").count("\n")
    js_line = (tmp_path / "assets/js/ui.js").read_text(encoding="utf-8").count("\n")
    assert keys(found, ch.ERROR) == {"css-color"}
    assert {"small-text", "motion-props", "console-log"} <= keys(found, ch.WARN)
    assert details(found, "css-color")[0].startswith(f"assets/css/sections.css {css_line}행")
    assert details(found, "console-log")[0].startswith(f"assets/js/ui.js {js_line}행")


def test_html_line_numbers_do_not_shift_after_a_linked_file(tmp_path):
    write(tmp_path, "a.css", ".a {}\n" * 40)
    found = check(tmp_path, '<link rel="stylesheet" href="a.css">\n<h1>하나</h1>\n<h1>둘</h1>\n')

    assert details(found, "h1") == ("2행", "3행")


def test_imported_css_is_read_once_even_when_files_import_each_other(tmp_path):
    write(tmp_path, "css/main.css", '@import url("./tokens.css");\n.a { margin: 0; }\n')
    write(tmp_path, "css/tokens.css", '@import "main.css";\n.t { color: #abc; }\n')
    found = check(tmp_path, '<link rel="stylesheet" href="css/main.css?v=2">')

    assert details(found, "css-color") == ("css/tokens.css 2행 .t { color: … } → #abc",)


def test_missing_linked_file_is_an_error_not_a_silent_pass(tmp_path):
    found = check(tmp_path, '<h1>제목</h1>\n<link rel="stylesheet" href="assets/css/none.css">\n<script src="none.js"></script>')

    assert "asset-missing" in keys(found, ch.ERROR)
    assert details(found, "asset-missing") == ("2행: assets/css/none.css", "3행: none.js")


def test_missing_file_keeps_its_html_line_when_other_files_were_read(tmp_path):
    write(tmp_path, "a.css", ".a {}\n" * 30)
    found = check(tmp_path, '<link rel="stylesheet" href="a.css">\n<p>글</p>\n<script src="none.js"></script>')

    assert details(found, "asset-missing") == ("3행: none.js",)


@pytest.mark.parametrize("tag", [
    '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swiper@12.2.0/swiper-bundle.min.css">',
    '<link rel="icon" href="none.svg">',
    '<link rel="stylesheet" href="data:text/css,a{}">',
    '<!-- <link rel="stylesheet" href="none.css"> -->',
])
def test_remote_and_non_style_links_are_not_treated_as_local_files(tmp_path, tag):
    assert "asset-missing" not in keys(check(tmp_path, tag), ch.ERROR)


def test_theme_code_in_a_linked_head_script_is_the_toggle_not_the_inline_init(tmp_path):
    write(tmp_path, "ui.js", "document.documentElement.dataset.theme = 'dark';\n")
    html = '<html><head><script src="ui.js" defer></script></head><body><button data-theme-toggle>테마</button></body></html>'
    warned = keys(check(tmp_path, html), ch.WARN)

    assert "theme-init" in warned
    assert "theme-toggle" not in warned


def test_script_end_tag_inside_a_linked_file_does_not_end_the_script(tmp_path):
    write(tmp_path, "ui.js", "const s = '</script>';\nconsole.log(s);\n")
    found = check(tmp_path, '<script src="ui.js"></script>\n<h1>제목</h1>')

    assert details(found, "console-log") == ("ui.js 2행: console.log(",)
    assert "h1" not in keys(found, ch.ERROR)


def test_each_file_of_a_split_mockup_has_its_own_line_limit(tmp_path):
    write(tmp_path, "long.css", ".a {}\n" * 801)
    found = check(tmp_path, '<link rel="stylesheet" href="long.css">')

    assert details(found, "lines") == ("long.css 801줄",)


def test_single_file_document_is_unchanged_by_the_base_folder(tmp_path):
    html = load("good.html")

    assert ch.parse_document(html, tmp_path) == ch.parse_document(html)


def test_report_names_the_linked_files_it_read(tmp_path, capsys):
    write(tmp_path, "a.css", ".a {}\n")
    write(tmp_path, "index.html", '<link rel="stylesheet" href="a.css">\n')

    ch.main([str(tmp_path / "index.html")])

    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("index.html (1줄)")
    assert out[1].startswith("브라우저 검사:")
    assert out[2] == "함께 읽은 파일: a.css (1줄)"


def test_blocking_head_file_counts_as_theme_init_because_it_runs_before_the_first_paint(tmp_path):
    write(tmp_path, "theme-init.js", "document.documentElement.dataset.theme = 'dark';\n")
    html = '<html><head><script src="theme-init.js"{}></script></head><body></body></html>'

    assert "theme-init" not in keys(check(tmp_path, html.format("")), ch.WARN)
    for late in (" defer", " async", ' type="module"'):
        assert "theme-init" in keys(check(tmp_path, html.format(late)), ch.WARN)


def test_swiper_called_through_a_global_object_is_recognized(tmp_path):
    write(tmp_path, "sliders.js", "document.addEventListener('DOMContentLoaded', () => new global.Swiper(el, {}));\n")
    found = check(tmp_path, '<div class="swiper"></div><script src="sliders.js" defer></script>')

    assert "swiper-dcl" not in keys(found, ch.WARN)
    assert "swiper-guard" in keys(found, ch.WARN)


@pytest.mark.parametrize("url, allowed", [("https://cdn.jsdelivr.net", True), ("https://cdn.jsdelivr.net/", True), ("https://cdn.example.com", False)])
def test_preconnect_is_allowed_only_for_the_allowed_host(tmp_path, url, allowed):
    found = check(tmp_path, f'<link rel="preconnect" href="{url}" crossorigin>')

    assert ("external" not in keys(found, ch.ERROR)) is allowed

# ── 믿을 수 없는 입력 ──

@pytest.mark.parametrize("href", [
    "../outside/secret.css",
    "%2e%2e/outside/secret.css",
    "{drive}/outside/secret.css",
    "\\\\localhost\\C$\\secret.css",
    "..\\outside\\secret.css",
])
@pytest.mark.parametrize("through_import", [False, True])
def test_files_outside_the_mockup_folder_are_not_read(tmp_path, href, through_import):
    write(tmp_path, "outside/secret.css", ".TOPSECRET { color: #f00; }\n")
    (tmp_path / "site").mkdir()
    href = href.format(drive=tmp_path.as_posix().replace(":", "%3A"))
    if through_import:
        write(tmp_path, "site/a.css", f'@import "{href}";\n')
    doc = ch.parse_document(f'<link rel="stylesheet" href="{"a.css" if through_import else href}">', tmp_path / "site")

    assert "TOPSECRET" not in doc.text
    assert len(doc.missing) == 1


@pytest.mark.parametrize("src", ["CON", "nul.js", "sub/COM1.css", "a%00.js", "./a.js:stream", "folder"])
def test_device_names_and_odd_paths_are_missing_files_not_a_hang_or_crash(tmp_path, src):
    (tmp_path / "folder").mkdir()
    write(tmp_path, "a.js", ";")

    assert details(check(tmp_path, f'<script src="{src}"></script>'), "asset-missing") == (f"1행: {src}",)


def test_a_huge_file_is_reported_instead_of_read(tmp_path, monkeypatch):
    monkeypatch.setattr(assets, "MAX_ASSET_BYTES", 10)
    write(tmp_path, "a.js", ";" * 11)

    assert details(check(tmp_path, '<script src="a.js"></script>'), "asset-missing") == ("1행: a.js",)


def test_a_broken_address_does_not_crash(tmp_path):
    assert "asset-missing" not in keys(check(tmp_path, '<script src="//[x"></script>'), ch.ERROR)


def test_a_file_that_is_not_utf8_is_an_error(tmp_path):
    (tmp_path / "a.css").write_bytes("/* 한글 */".encode("cp949"))

    assert details(check(tmp_path, '<link rel="stylesheet" href="a.css">'), "asset-missing") == ("1행: a.css",)


# ── @import ──

@pytest.mark.parametrize("statement", [
    '@import "a.css";', '@import"a.css";', "@import 'a.css' screen;", "@import url(a.css);", '@import url( "a.css" );', '@IMPORT url("a.css");',
])
@pytest.mark.parametrize("inline", [False, True])
def test_every_import_form_is_followed_from_files_and_inline_styles(tmp_path, statement, inline):
    write(tmp_path, "a.css", "\n.a { color: #f00; }\n")
    write(tmp_path, "m.css", statement)
    html = f"<style>{statement}</style>" if inline else '<link rel="stylesheet" href="m.css">'

    assert details(check(tmp_path, html), "css-color") == ("a.css 2행 .a { color: … } → #f00",)


def test_missing_import_of_an_inline_style_is_an_error_and_line_numbers_stay(tmp_path):
    write(tmp_path, "a.css", ".a {}\n" * 9)
    html = '<p>글</p>\n<style>\n@import "a.css";\n@import url(none.css);\n.b { color: #f00; }\n</style>\n<h1>하나</h1><h1>둘</h1>'
    found = check(tmp_path, html)

    assert details(found, "asset-missing") == ("2행: none.css",)
    assert details(found, "css-color")[0].startswith("5행 .b")
    assert details(found, "h1") == ("7행", "7행")


def test_import_words_inside_strings_and_comments_are_not_imports(tmp_path):
    write(tmp_path, "m.css", '/* @import "c.css"; */\n.a::after { content: "@import guide.css"; }\n')

    assert "asset-missing" not in keys(check(tmp_path, '<link rel="stylesheet" href="m.css">'), ch.ERROR)


def test_imports_with_spaces_and_root_addresses_are_found(tmp_path):
    write(tmp_path, "assets/css/my tokens.css", ".a {}\n")
    write(tmp_path, "assets/css/t.css", ".t {}\n")
    write(tmp_path, "assets/css/m.css", '@import url("my tokens.css");\n@import "/assets/css/t.css";\n')
    doc = ch.parse_document('<link rel="stylesheet" href="assets/css/m.css">', tmp_path)

    assert doc.missing == ()
    assert [name for name, _ in doc.files] == ["assets/css/my tokens.css", "assets/css/t.css", "assets/css/m.css"]


def test_a_file_shared_by_two_stylesheets_is_counted_once(tmp_path):
    write(tmp_path, "t.css", ".t { color: #abc; }\n")
    write(tmp_path, "a.css", '@import "t.css";\n')
    write(tmp_path, "b.css", '@import "t.css";\n')
    links = "".join(f'<link rel="stylesheet" href="{name}.css">' for name in ("a", "b", "a"))
    found = check(tmp_path, links)

    assert len(details(found, "css-color")) == 1
    assert "asset-missing" not in keys(found, ch.ERROR)


# ── 단일 파일과 같은 판정 ──

def test_a_long_html_stays_an_error_when_a_small_file_is_linked(tmp_path):
    write(tmp_path, "a.js", ";\n")
    found = check(tmp_path, "<p>x</p>\n" * 2001 + '<script src="a.js"></script>')

    assert "lines" in keys(found, ch.ERROR)


def test_a_blocking_init_file_alone_is_not_the_theme_toggle(tmp_path):
    write(tmp_path, "i.js", "document.documentElement.dataset.theme = localStorage.t || 'light';\n")
    write(tmp_path, "u.js", "document.addEventListener('click', () => { document.documentElement.dataset.theme = 'dark'; });\n")
    html = '<html><head><script src="{}"></script></head><body><button data-theme-toggle>테마</button></body></html>'

    assert "theme-toggle" in keys(check(tmp_path, html.format("i.js")), ch.WARN)
    assert "theme-toggle" not in keys(check(tmp_path, html.format("u.js")), ch.WARN)


def test_line_numbers_are_moved_without_touching_quoted_words(tmp_path):
    write(tmp_path, "a.css", ".step-3행사 { color: #f00; }\n\n\n")

    assert details(check(tmp_path, '<link rel="stylesheet" href="a.css">'), "css-color") == ("a.css 1행 .step-3행사 { color: … } → #f00",)


def test_attributes_of_the_linking_tag_are_still_checked(tmp_path):
    write(tmp_path, "a.js", ";\n")
    html = '<p>글</p>\n<script src="a.js?from=BrandX&amp;u=http://localhost:3000"\n data-note="BrandY"></script>\n<h1>1</h1><h1>2</h1>'
    found = ch.run_static(ch.parse_document(html, tmp_path), ["BrandX", "BrandY"])

    assert details(found, "forbid") == ('"BrandX" 1곳(처음 2행)', '"BrandY" 1곳(처음 2행)')
    assert "local-address" in keys(found, ch.ERROR)
    assert details(found, "h1") == ("4행", "4행")


def test_media_of_a_linked_stylesheet_counts_as_a_media_block(tmp_path):
    html = load("good.html")
    dark = re.search(r"@media \(prefers-color-scheme: dark\)\s*\{(.*?\n?\s*\})\s*\}", html, re.DOTALL)
    assert dark, "good.html의 다크 블록 모양이 바뀌었습니다"
    write(tmp_path, "dark.css", dark.group(1))
    link = '<link rel="stylesheet" href="dark.css" media="(prefers-color-scheme: dark)">'
    split = html.replace(dark.group(0), "").replace("</head>", link + "</head>")

    assert "theme-meta" in keys(check(tmp_path, split.replace(link, "")), ch.WARN)
    assert "theme-meta" not in keys(check(tmp_path, split), ch.WARN)
