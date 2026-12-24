"""`<use>` 그림에 닿지 않는 칠(use-paint) 시험(tools/check_html_svg.py).

`<use>`가 그리는 사본에는 원본이 놓인 자리에서 맞는 규칙만 적용된다. 기대값은 Chromium으로 잰 것과 같다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_html as ch  # noqa: E402
from test_check_html import details, keys, load, mutate, static  # noqa: E402

SPRITE = """<svg class="sprite" id="sheet" aria-hidden="true"><defs><symbol id="m-1" class="sym" viewBox="0 0 24 24">
<g class="grp"><circle class="disc" cx="12" cy="12" r="10"/><path class="lit" d="M4 4h16v16H4z"/></g></symbol></defs></svg>
<div class="phase" id="moon"><svg><use href="#m-1"/></svg></div>"""


def page(css: str, markup: str = SPRITE, script: str = "") -> str:
    return mutate("</body>", f"{markup}<style>{css}</style><script>{script}</script></body>")


def warned(css: str, markup: str = SPRITE, script: str = "") -> bool:
    return "use-paint" in keys(static(page(css, markup, script)), ch.WARN)


def test_use_paint_is_registered_and_clean_on_the_good_page():
    assert ch.CHECKS["use-paint"].level == ch.WARN and ch.CHECKS["use-paint"].basis
    assert "use-paint" not in keys(static(load("good.html")), ch.WARN)


@pytest.mark.parametrize("css", [
    ".phase .disc { fill: none; stroke: var(--c-ink); }",
    '.phase[aria-current="true"] .lit { fill: var(--c-ink); }',
    ".phase > svg .lit { fill: var(--c-ink); }",
    ".phase .grp .lit { fill: var(--c-ink); }",
    "#moon .lit { fill: var(--c-ink); }",
    "div .lit { fill: var(--c-ink); }",
    ".lit:hover, .phase .lit { fill: var(--c-ink); }",
    "@media (min-width: 960px) { .phase .lit { stroke: var(--c-ink); } }",
    ".phase { .lit { fill: var(--c-ink); } }",
    ".phase { &:hover .lit { fill: var(--c-ink); } }",
    ".phase { .grp { @media (min-width: 960px) { .lit { fill: var(--c-ink); } } } }",
    ".lit { fill: var(--c-ink); } .phase .lit { fill: var(--c-moon); }",
    ":is(.phase, .card) .lit { fill: var(--c-ink); }",
    ":where(.phase) .lit { fill: var(--c-ink); }",
    ".phase :is(.lit, .disc) { fill: var(--c-ink); }",
    ".phase .lit { fill: var(--c-ink);",
])
def test_paint_from_an_ancestor_outside_the_symbol_is_reported(css):
    assert warned(css), css


@pytest.mark.parametrize("css", [
    ".lit { fill: var(--moon-lit); } .phase { --moon-lit: var(--c-ink); }",
    "circle.disc { fill: currentColor; }",
    ".phase svg { fill: var(--c-ink); }",
    ".phase path { fill: var(--c-ink); }",  # 실제로는 닿지 않는다. 태그로만 고른 주어는 보지 않는다(README 한계)
    ".grp .lit { fill: var(--c-ink); }",
    ".sym > .grp > .lit { fill: var(--c-ink); }",
    ".sprite .lit { fill: var(--c-ink); }",
    "#sheet .lit { fill: var(--c-ink); }",
    "symbol .lit { fill: var(--c-ink); }",
    ':root[data-theme="dark"] .lit { fill: var(--c-ink); }',
    '[data-theme="dark"] .lit { fill: var(--c-ink); }',
    "html.dark .lit { fill: var(--c-ink); }",
    "body.is-night .lit { fill: var(--c-ink); }",
    ":is(.phase, .grp) .lit { fill: var(--c-ink); }",
    ".phase :is(.lit, .other) { fill: var(--c-ink); }",
    r".w-1\/2 .lit { fill: var(--c-ink); }",
    ".disc + .lit { fill: var(--c-ink); }",
    ".phase .lit { transition: opacity .2s; }",
    ".phase .other { fill: var(--c-ink); }",
    "/* .phase .lit { fill: red; } */",
    "@media (min-width: 960px) { .grp { .lit { fill: var(--c-ink); } } }",
    ".lit { @media (min-width: 960px) { fill: var(--c-ink); } }",
])
def test_paint_that_reaches_or_is_out_of_scope_is_not_reported(css):
    assert not warned(css), css


@pytest.mark.parametrize("extra", [
    '<div class="phase"><svg><path class="lit" d="M0 0h4"/></svg></div>',
    '<template><div class="phase"><svg><path class="lit" d="M0 0h4"/></svg></div></template>',
])
def test_class_also_used_on_a_normal_drawing_is_not_reported(extra):
    assert not warned(".phase .lit { fill: var(--c-ink); }", SPRITE + extra)


def test_rule_that_reaches_one_of_several_originals_is_not_reported():
    other = '<svg><symbol id="m-2"><g class="alt"><path class="lit" d="M0 0h4v4z"/></g></symbol></svg>'
    assert not warned(".alt .lit { fill: var(--c-ink); }", SPRITE + other)
    assert warned(".phase .lit { fill: var(--c-ink); }", SPRITE + other)


def test_class_a_script_may_put_on_a_normal_drawing_is_not_reported():
    css = ".phase .lit { fill: var(--c-ink); }"
    assert not warned(css, script="shape.setAttribute('class', 'part lit');")
    assert not warned(css, script=r"const part = '<path class=\'lit\'/>';")
    assert warned(css, script="// 'lit'\nconst lit = 1; use(lit);")


@pytest.mark.parametrize("script", [
    "document.documentElement.classList.toggle('is-dark', on);",
    "document.documentElement.classList.add(\n  'is-dark');",
    "document.documentElement.setAttribute('class', 'is-dark');",
    "document.querySelector('html').classList.add('is-dark');",
    "const d = document.documentElement; d.classList.add('is-dark');",
    "const $page = document.body, on = true; $page.className = 'is-dark';",
])
def test_theme_class_a_script_puts_on_the_root_is_not_reported(script):
    assert not warned(".is-dark .lit { fill: var(--c-ink); }", script=script)


def test_state_class_a_script_puts_on_another_element_is_reported():
    assert warned(".is-on .lit { fill: var(--c-ink); }", script="const d = document.documentElement; card.classList.add('is-on');")


def test_message_names_the_line_the_selector_and_the_fix():
    text = page("\n.phase .disc { fill: none; stroke: var(--c-ink); }\n.phase .lit { fill: var(--c-ink); }\n")
    found = static(text)
    lines = details(found, "use-paint")
    row = text[:text.index(".phase .disc")].count("\n") + 1
    assert [line.split("행")[0] for line in lines] == [str(row), str(row + 1)]
    assert ".phase .disc" in lines[0] and "fill" in lines[0] and "stroke" in lines[0]
    assert "변수" in next(item.message for item in found if item.key == "use-paint")


def test_line_numbers_point_at_the_linked_css_file(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "main.css").write_text("\n\n.phase .lit { fill: var(--c-ink); }\n", encoding="utf-8")
    text = mutate("</head>", '<link rel="stylesheet" href="assets/main.css"></head>').replace("</body>", SPRITE + "</body>")
    found = ch.run_static(ch.parse_document(text, tmp_path), [])
    assert any("main.css" in line and "3행" in line for line in details(found, "use-paint"))
