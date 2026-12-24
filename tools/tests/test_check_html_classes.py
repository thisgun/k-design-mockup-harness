"""마크업 클래스 색인(tools/check_html_classes.py) 시험."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_html_classes as cls  # noqa: E402


def test_index_keeps_each_element_with_its_tag_classes_and_text():
    index = cls.index_classes('<p class="a b">One <b class="c">Two</b></p><span class="a">셋</span>')
    assert [(e.tag, sorted(e.classes), e.text) for e in index.elements] == [
        ("p", ["a", "b"], "One Two"), ("b", ["c"], "Two"), ("span", ["a"], "셋"),
    ]


def test_index_skips_script_style_comments_and_unescapes_text():
    index = cls.index_classes('<div class="x">A<script>"한"</script><style>.k{}</style><!-- 글 -->&amp;B</div>')
    assert index.elements[0].text == "A&B"


def test_index_survives_void_unclosed_and_stray_tags():
    index = cls.index_classes('<ul><li class="i">A<li class="i">B</ul><img class="i"></div><br class="i"/>')
    assert [e.text for e in index.elements] == ["A", "B", "", ""]


@pytest.mark.parametrize("selector, expected", [
    (".mark", (None, "mark")), ("span.mark", ("span", "mark")), (" .logo__mark ", (None, "logo__mark")),
    (".a .b", None), (".a.b", None), (".a::after", None), (".a:hover", None), ("#id", None), ("span", None),
    ("[class=a]", None), ("& .a", None),
])
def test_simple_class(selector, expected):
    assert cls.simple_class(selector) == expected


@pytest.mark.parametrize("selector, expected", [
    (".eyebrow", (None, frozenset({"eyebrow"}))),
    (".head > p.eyebrow:not(.x .y)::before", ("p", frozenset({"eyebrow"}))),
    ("& .a.b", (None, frozenset({"a", "b"}))),
    (".a [data-x='b c']", (None, frozenset())),
    (".a + span", ("span", frozenset())),
])
def test_subject_of(selector, expected):
    assert cls.subject_of(selector) == expected


def test_count_matching_counts_each_element_once():
    index = cls.index_classes('<p class="a b">1</p><p class="a">2</p><span class="b">3</span>')
    assert index.count_matching([(None, frozenset({"a"})), (None, frozenset({"b"}))]) == 3
    assert index.count_matching([("p", frozenset({"b"}))]) == 1
    assert index.count_matching([(None, frozenset())]) == 0


def test_index_keeps_ids_and_ancestors_from_outermost_in():
    index = cls.index_classes('<svg id="s"><g class="grp"><path class="a"/><path class="b"/></g></svg><p class="c"></p>')
    found = {name: index.matching(None, name)[0] for name in ("a", "b", "c")}
    assert [(n.tag, n.element_id, sorted(n.classes)) for n in found["b"].ancestors] == [("svg", "s", []), ("g", "", ["grp"])]
    assert found["a"].ancestors == found["b"].ancestors and found["c"].ancestors == ()
