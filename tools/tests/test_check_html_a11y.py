"""check_html_a11y의 이름 검사와 check_html의 화면 폭 설정 시험.

  python -m pytest tools/tests/test_check_html_a11y.py -p no:cacheprovider
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_html as ch  # noqa: E402
import check_html_a11y as a11y  # noqa: E402


@pytest.mark.parametrize("snippet", [
    '<input aria-labelledby="absent">',
    '<h3 id="x"></h3><input aria-labelledby="x">',
    '<label for="x"></label><input id="x">',
    '<label for="x"><svg></svg></label><input id="x">',
    "<label><input></label>",
    "<label><select><option>서울</option></select></label>",
    "<label><textarea>미리 적은 글</textarea></label>",
    '<label for="other">날짜</label><input id="x">',
    "<label>날짜</label><input>",
    '<input aria-label=" ">',
    '<template><label for="x">날짜</label></template><input id="x">',
])
def test_a_field_whose_name_is_missing_or_empty_is_reported(snippet):
    assert len(a11y.form_label_problems(snippet)) == 1


@pytest.mark.parametrize("snippet", [
    '<input data-hint="a > b" aria-label="날짜">',
    "<input data-hint='a > b' aria-label='날짜'>",
    '<label data-hint="a > b" for="x">날짜</label><input id="x">',
    '<input id="x"><label for="x">날짜</label>',
    '<label for="x"><img src="a.png" alt="날짜"></label><input id="x">',
    '<label for="x"><svg aria-label="날짜"></svg></label><input id="x">',
    "<label><input type=checkbox><span>동의</span></label>",
    '<label>지역 <select><option>서울</option></select></label>',
    '<input aria-labelledby="absent here"><p id="here">날짜</p>',
    '<p id="here"><b>날짜</b></p><input aria-labelledby="here">',
    '<ul><li id="a">가<li>나</ul><input aria-labelledby="a">',
    '<span id="t" title="날짜"></span><input aria-labelledby="t">',
    '<input type="button" id="s" value="검색"><input aria-labelledby="s">',
    '<input type="hidden"><input type="submit"><input type="image">',
])
def test_a_field_with_a_real_name_passes(snippet):
    assert a11y.form_label_problems(snippet) == []


def test_the_line_of_the_field_is_reported():
    assert a11y.form_label_problems("<!-- 둘\n줄 -->\n<p>글</p>\n<select></select>") == ["4행 <select>"]


@pytest.mark.parametrize("snippet, count", [
    ('<button aria-labelledby="absent"><svg></svg></button>', 1),
    ('<button aria-labelledby="t"><svg></svg></button><h2 id="t">메뉴</h2>', 0),
    ('<button data-show="a > b"><svg></svg></button>', 1),
    ('<button><img src="a.png" title="a > b"></button>', 1),
    ('<button data-show="a > b" aria-label="닫기"><svg></svg></button>', 0),
    ("<button>3 < 5</button>", 0),
    ('<button><img data-x="a>b" alt="닫기"></button>', 0),
    ('<a href="#"><img src="a.png?w=1>0" alt=홈></a>', 0),
    ('<button><img src="a.png" alt=" "></button>', 1),
    ("<button><span data-k=it's></span></button>", 1),
])
def test_icon_buttons_are_named_by_what_they_point_at(snippet, count):
    assert len(a11y.icon_name_problems(snippet)) == count


def test_an_apostrophe_in_an_unquoted_value_does_not_swallow_the_tag():
    assert a11y.consent_form_problems("<form data-k=it's><input type=email></form>")
    assert a11y.empty_tab_panel_problems("<div role=tabpanel data-k=it's></div>")
    page = """<a title=Kim's href="#main">본문 바로가기</a><main id="main"></main>"""
    assert a11y.skip_link_problems(page, ch.parse_document(page).tags) == []


@pytest.mark.parametrize("content, ok", [
    ("width=device-width, initial-scale=1", True),
    ("initial-scale=1,width = device-width", True),
    ("WIDTH=Device-Width; initial-scale=1", True),
    ("x-width=device-width", False),
    ("width=device-width-x", False),
    ("min-width=device-width, width=1024", False),
    ("width=1024", False),
    ("", False),
])
def test_only_the_width_setting_itself_counts(content, ok):
    found = ch.check_viewport(ch.parse_document(f'<meta name="viewport" content="{content}">'))

    assert (found == []) is ok
