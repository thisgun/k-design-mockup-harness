"""이름을 긴 글로 바꿔 재는 검사(tools/check_html_long_text.py, 브라우저 항목 b-long-text) 시험."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import check_html_browser as cb  # noqa: E402
import check_html_long_text as lt  # noqa: E402

needs_browser = pytest.mark.skipif(os.environ.get("CHECK_HTML_BROWSER") != "1", reason="CHECK_HTML_BROWSER=1 일 때만 실행")
BASE = "* { box-sizing: border-box; margin: 0; } body { word-break: keep-all; overflow-wrap: break-word; font: 16px/1.5 sans-serif; } ul { list-style: none; padding: 0; } "
GRID = BASE + ".goods { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; } "
CARD = '<li class="card"><h3>{}</h3><p class="price">12,000원</p><a href="#">담기</a></li>'
NAMES = ("원목 도마", "면 행주 세트", "유리 물병")


def goods(card: str = CARD, names: tuple = NAMES, wrap: str = '<ul class="goods">{}</ul>') -> str:
    return wrap.format("".join(card.format(name) for name in names))


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        opened = cb.launch(playwright)
        yield opened
        opened.close()


def look(browser, css: str, main: str, width: int = 375, around: str = "{}") -> dict:
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.set_content(f'<!doctype html><html lang="ko"><style>{css}</style><body>{around.format(f"<main>{main}</main>")}')
    before = page.content()
    seen = cb.long_text(page, cb.LONG_MEASURE_JS)
    assert page.content() == before  # 재고 나면 글과 스타일이 처음 그대로다
    page.close()
    assert "failed" not in seen, seen
    return seen


def kinds(seen: dict) -> set:
    return {text.partition(":")[0] for text in seen["problems"]}


@needs_browser
def test_a_list_that_wraps_long_names_passes(browser):
    seen = look(browser, GRID, goods())

    assert seen == {"names": list(NAMES), "problems": []}


@needs_browser
def test_a_name_in_one_line_pushes_the_page_when_the_columns_cannot_shrink(browser):
    css = GRID.replace("minmax(0, 1fr)", "1fr") + "h3 { white-space: nowrap; }"

    assert "화면이 옆으로 밀림" in look(browser, css, goods())["problems"]
    # 본문의 넘침을 잘라 두면 스크롤은 없지만 카드가 화면 밖으로 나간다
    hidden = look(browser, css + "main { overflow-x: clip; }", goods())["problems"]
    assert {"화면 밖으로 잘림: 긴 이름 (ul)", "옆의 글이 사라짐: 「12,000원」 (p)"} & set(hidden) and "화면이 옆으로 밀림" not in hidden


@needs_browser
def test_a_name_cut_with_dots_passes(browser):
    assert look(browser, GRID + "h3 { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }", goods())["problems"] == []
    assert look(browser, GRID + "h3 { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }", goods())["problems"] == []


@needs_browser
def test_a_date_pushed_out_of_its_row_is_told(browser):
    css = BASE + "li { display: flex; overflow: hidden; } a { flex: none; white-space: nowrap; } time { flex: none; }"
    row = '<li><a href="#">{}</a><time>2026.12.31</time></li>'

    assert look(browser, css, goods(row))["problems"] == ["옆의 글이 사라짐: 「2026.12.31」 (time)"]
    assert look(browser, css.replace("a { flex: none;", "a { min-width: 0; overflow: hidden; text-overflow: ellipsis;"), goods(row))["problems"] == []


@needs_browser
def test_a_card_of_fixed_height_lets_the_name_out_or_over_the_price(browser):
    assert kinds(look(browser, GRID + ".card { height: 70px; }", goods())) == {"카드 밖으로 나감"}
    assert kinds(look(browser, GRID + "h3 { height: 24px; }", goods())) == {"이름이 옆의 글을 덮음", "카드 밖으로 나감"}


@needs_browser
def test_a_name_squeezed_to_a_few_letters_a_line_is_told_but_five_lines_are_fine(browser):
    css = BASE + "li { display: flex; } h3 { width: 40px; }"

    assert kinds(look(browser, css, goods())) == {"좁은 칸에 찌그러짐"}
    assert look(browser, css.replace("40px", "130px"), goods())["problems"] == []


@needs_browser
def test_a_problem_that_was_there_before_is_left_to_the_other_checks(browser):
    wide = GRID + "main { overflow-x: clip; } .price { width: 900px; text-align: right; }"

    assert look(browser, wide, goods())["problems"] == []
    # 값은 처음부터 카드 밖에 있고, 이름은 한 줄에서 말줄임된다
    short = GRID + ".card { height: 30px; } h3 { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }"
    assert look(browser, short, goods())["problems"] == []


@needs_browser
@pytest.mark.parametrize("main, around", [
    ("<p>글</p>", '<header>' + goods() + "</header>{}<footer>" + goods() + "</footer>"),         # 머리와 꼬리
    (goods(wrap="<nav><ul>{}</ul></nav>"), "{}"),                                               # 본문 안의 메뉴
    (goods(wrap='<section class="hero"><ul>{}</ul></section>'), "{}"),                          # 히어로
    (goods('<li><h3>{}</h3><p>처음부터 끝까지 살핍니다</p></li>'), "{}"),                       # 값도 날짜도 없는 소개 카드
    (goods('<li><b>01</b><h3>{}</h3></li>'), "{}"),                                              # 차례만 적힌 단계
    (goods(names=NAMES[:2]), "{}"),                                                              # 둘뿐인 짝
    (goods('<li><a href="#">자세히 보기</a><span>{}</span><p>12,000원</p></li>'), "{}"),        # 모두 같은 단추
    (goods("<div><strong>{}</strong><span>32,000원</span></div>", ("상품 금액", "배송비", "할인 금액")), "{}"),
    (goods("<li><h3>{}</h3><p>30분 동안 듣습니다</p><a href='#'>신청</a></li>", ("상담", "제작", "배송")), "{}"),
    (goods('<a href="#"><strong>{}</strong><span>12개</span></a>', ("주방", "욕실", "침실")), "{}"),
    (goods("<li><strong>{}</strong><p>2일 안에 보냅니다</p></li>", ("배송은 언제", "교환은 언제", "환불은 언제")), "{}"),
    (goods('<li><button type="button"><strong>{}</strong></button><p>배송비 3,000원을 냅니다</p></li>', ("교환", "반품", "취소")), "{}"),
    (goods('<li><label><input type="radio"><strong>{}</strong> 24,000원</label></li>'), "{}"),
    (goods("<div class=panel><h3>{}</h3><ul><li>첫 글<time>2026.12.31</time></li></ul></div>", ("자유게시판", "질문과 답변", "공지사항")), "{}"),
    (goods("<div class=panel><h3>{}</h3>" + "<p>글<time>2026.12.31</time></p>" * 5 + "</div>", ("자유게시판", "질문과 답변", "공지사항")), "{}"),
    ("<section><div><h1>공지사항</h1></div><ul><li>첫 글<time>2026.12.31</time></li></ul></section>", "{}"),
    (goods("<li><strong>{}</strong><span>02-123-4567</span></li>", ("본점", "강남점", "성수점")), "{}"),
    (goods('<li><strong>{}</strong><span>남은 수 3개</span></li>', ("12만원", "8만원", "3만원")), "{}"),  # 값을 굵게 쓴 줄
])
def test_words_chosen_by_the_designer_are_left_alone(browser, main, around):
    assert look(browser, GRID, main, around=around)["names"] == []


@needs_browser
def test_finds_names_in_rows_slides_and_the_title_of_one_product(browser):
    table = "<table><tbody>" + "".join(f'<tr><td><a href="#">{name}</a></td><td>2026-12-31</td></tr>' for name in NAMES) + "</tbody></table>"
    slides = '<div class="swiper"><div class="swiper-wrapper">' + "".join(f'<div class="swiper-slide"><em>BEST</em><strong>{name}</strong><span>4.8</span></div>' for name in NAMES) + "</div></div>"

    assert look(browser, BASE, table)["names"] == look(browser, BASE, slides)["names"] == list(NAMES)
    assert look(browser, BASE, '<section><div class="info"><h1>원목 도마</h1><p>12,000원</p></div></section>')["names"] == ["원목 도마"]
    assert look(browser, BASE, "<section><div><h1>부엌을 바꾸는 시간</h1><p>오래 쓰는 물건만 고릅니다</p></div></section>")["names"] == []


@needs_browser
@pytest.mark.parametrize("main, name", [
    ("<article><header><h1>원목 도마</h1><time>2026.12.31</time></header><p>글</p></article>", "원목 도마"),
    ("<article><h1>원목 도마</h1><p>2026.12.31</p></article>", "원목 도마"),
    ('<div class="info"><h1>원목 도마</h1><p><b>12,000</b>원</p></div>', "원목 도마"),
])
def test_finds_the_title_wherever_the_post_keeps_it(browser, main, name):
    assert look(browser, BASE, main)["names"] == [name]


@needs_browser
@pytest.mark.parametrize("card", [
    '<li><p class="goods-name">{}</p><strong>월 39,000원</strong><img alt=""></li>',             # 굵은 값
    '<li><b>30% 할인</b><p class="name">{}</p><p>12,000원</p><a href="#">담기</a></li>',          # 여러 줄에 똑같은 배지
    '<li><a href="#">{}</a><b>공지</b><span>12-31</span></li>',                                    # 배지와 짧은 날짜
    '<li><strong>{}</strong><span aria-label="별점 5점"></span></li>',
    '<li><article><h3>{}</h3><p>12,000원</p><a href="#">담기</a></article></li>',                 # li 를 다 채운 article
    '<li><p class="goods-name">{0}</p><b>{0} 함께 쓰는 물건</b><span>조회 128</span></li>',         # 이름 클래스가 굵은 글보다 먼저다
    '<li><p class="quantity">{0} 수량을 고르세요</p><a href="#">{0}</a><span>12.31</span></li>',     # quan-tit-y 는 제목이 아니다
])
def test_picks_the_name_among_the_other_words_of_a_card(browser, card):
    assert look(browser, BASE, goods(card))["names"] == list(NAMES)


@needs_browser
def test_a_bold_price_is_never_the_name(browser):
    rows = "".join(f'<li><a href="#">{name}</a><strong>월 {price}원</strong></li>' for name, price in zip(NAMES, ("39,000", "8,500", "120,000")))

    assert look(browser, BASE, f"<ul>{rows}</ul>")["names"] == list(NAMES)


@needs_browser
def test_a_board_list_inside_a_form_is_measured(browser):
    row = '<li><label><input type="checkbox">고르기</label><a href="#">{}</a><time>2026.12.31</time></li>'

    assert look(browser, BASE, goods(row, wrap="<form><ul>{}</ul></form>"))["names"] == list(NAMES)


@needs_browser
@pytest.mark.parametrize("who, kind, people", [
    ('<span class="name">{}</span>', "review", ("하늘빛", "바닷가", "노을진")),  # 후기 안의 이름
    ("<b>{}</b>", "talk", ("김서**", "박하*", "이도**")),                          # 가린 이름
])
def test_a_writer_gets_a_nickname_and_not_a_title(browser, who, kind, people):
    css = BASE + ".name, b { display: block; width: 260px; white-space: nowrap; } li { width: 300px; }"
    row = f'<li class="{kind}">' + who + "<p>잘 썰리고 가볍습니다</p><time>2026.12.01</time></li>"
    seen = look(browser, css, goods(row, people))

    assert seen == {"names": list(people), "problems": []}  # 13자는 들어가고 44자는 넘친다


@needs_browser
def test_a_name_that_was_already_cut_is_not_told_again(browser):
    css = BASE + "main { overflow-x: clip; } h3 { margin-left: 340px; white-space: nowrap; }"

    assert look(browser, css, f'<section id="goods">{goods()}</section>')["problems"] == []


@needs_browser
def test_a_link_pushed_onto_the_next_box_names_that_box(browser):
    css = BASE + ".two { display: flex; } ul { width: 200px; flex: none; } li { display: flex; } a { flex: none; white-space: nowrap; } .side { width: 150px; height: 200px; background: #eee; }"
    row = '<li><a href="#">{}</a><time>12.31</time></li>'

    assert "단추·링크가 겹침: 긴 이름 ↔ side" in look(browser, css, goods(row, wrap='<div class="two"><ul>{}</ul><p class="side">옆 칸</p></div>'))["problems"]


@needs_browser
def test_a_writer_becomes_long_too(browser):
    css = BASE + "li { display: flex; overflow: hidden; } h3 { flex: 1 1 0; min-width: 0; } .writer { flex: none; width: 60px; white-space: nowrap; } time { flex: none; }"
    row = '<li><h3>{}</h3><span class="writer">하늘</span><time>12.31</time></li>'
    seen = look(browser, css, goods(row))

    assert "하늘" in seen["names"] and seen["problems"] == ["이름이 옆의 글을 덮음: 「12.31」 (time)"]


@needs_browser
def test_a_list_waiting_to_appear_on_scroll_is_still_measured(browser):
    css = GRID.replace("minmax(0, 1fr)", "1fr") + "h3 { white-space: nowrap; } .reveal { opacity: 0; transform: translateY(24px); }"

    assert "화면이 옆으로 밀림" in look(browser, css, goods(wrap='<ul class="goods reveal">{}</ul>'))["problems"]


@needs_browser
def test_the_whole_check_tells_the_widths_where_it_breaks(browser, tmp_path):
    good = (Path(__file__).resolve().parent / "fixtures" / "good.html").read_text(encoding="utf-8")
    shelf = '<section id="goods"><style>.shelf { display: flex; gap: 12px; padding: 0; list-style: none; } .shelf h3 { font-size: 14px; white-space: nowrap; }</style>' + goods(wrap='<ul class="shelf">{}</ul>') + "</section></main>"
    page = tmp_path / "long.html"
    page.write_text(good.replace("</main>", shelf, 1), encoding="utf-8")

    found = [r for r in cb.run_all(browser, page.as_uri()) if r[1] in ("b-long-text", "b-overflow")]

    assert [(r[0], r[1]) for r in found] == [(cb.ERROR, "b-long-text")]
    assert any("320·375·960" in text for text in found[0][3])


def test_a_long_list_of_problems_is_cut_short():
    message, shown = lt.judge_long_text([f"문제 {n}" for n in range(lt.SHOWN + 3)])

    assert f"{lt.SHOWN + 3}곳" in message and shown[-1] == "외 3곳" and len(shown) == lt.SHOWN + 1
    assert lt.judge_long_text([]) is None


def test_a_measurement_that_died_is_unverified_but_never_hides_a_problem():
    dead, fine, broken = {"long": {"failed": "멈춤"}}, {"long": {"problems": []}}, {"long": {"problems": ["화면이 옆으로 밀림"]}}

    with pytest.raises(cb.Unverifiable, match="멈춤"):
        cb.judge_long({375: dead, 960: fine})
    assert cb.judge_long({375: dead, 960: broken})[1] == ["화면이 옆으로 밀림 (960px)"]
    assert cb.judge_long({375: fine, 960: {}}) is None
