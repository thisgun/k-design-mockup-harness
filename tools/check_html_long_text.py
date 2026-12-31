"""글 제목, 상품 이름, 작성자 이름이 길 때 화면이 버티는지 재고 판정한다(check_html_browser.py 의 b-long-text).

시안에는 길이가 고른 짧은 이름만 넣기 쉬워, 긴 이름 하나에 화면이 옆으로 밀리는 짜임도 다른 검사를 통과한다. 그래서 열어 놓은
화면의 이름만 긴 글로 바꿔 한 번 더 재고 바로 되돌린다. 시안 파일은 바뀌지 않는다.
시안의 링크는 대부분 # 이라 주소로는 이름을 가릴 수 없다. 그래서 같은 모양이 셋 이상 늘어선 카드나 줄 가운데, 날짜·평점·조회 수가
붙었거나 값과 함께 사진·링크·단추가 있는 것(운영하면 자료로 채워지는 자리)에서 찾는다. 메뉴, 히어로, 분류, 서비스 소개, 자주 묻는
질문처럼 만드는 사람이 정하는 글은 바꾸지 않는다.
"""
from __future__ import annotations

# 끝의 낱말은 모델명이나 주소처럼 줄이 바뀌지 않는 글이다
WORDS = {"title": "제목이 길어도 칸을 밀지 않고 줄이 바뀌거나 줄어듭니다 LongModelName", "nick": "열두글자까지긴닉네임입니다"}
NAME_LINES = 12  # 이름이 이보다 많은 줄로 접히면 한 줄에 서너 글자뿐이다
SHOWN = 8

# measure 로 바꾸기 전과 뒤를 재고, 새로 생긴 문제를 글로 낸다. 바꾸고 되돌리는 것이 한 번의 호출 안에서 끝나
# 슬라이더 같은 화면의 다른 스크립트가 끼어들지 못한다. 등장 연출로 숨은 구역도 재는 동안만 보이게 한다
LONG_TEXT_JS = r"""(measure, words, nameLines) => {
  // 메뉴와 첫 화면의 글은 만드는 사람이 정한다. 단추, 입력 칸의 이름, 접었다 펴는 질문도 그렇다
  const FIXED = 'nav, dialog, [role="tablist"], [aria-hidden="true"], .sr-only, .swiper-slide-duplicate, ' + ['hero', 'visual', 'banner'].map((w) => `[class*="${w}"], [id*="${w}"], [data-section*="${w}"]`).join(', ');
  const CONTROL = 'button, label, legend, summary, select, textarea';
  const ROW = 'li, tr, article, .swiper-slide';
  const clean = (text) => text.replace(/\s+/g, ' ').trim();

  // 운영하면 자료로 채워지는 줄에 붙는 글: 날짜, 며칠 전, 평점, 조회와 댓글 수. 「30분」 「12개」 같은 수는 소개 글에도 흔해 근거로 삼지 않는다
  const DATED = [/(?:\d{4}|\d{2})\s*[.\-\/년]\s*(?:0?[1-9]|1[0-2])\s*[.\-\/월]\s*\d{1,2}/, /^(?:0?[1-9]|1[0-2])\s*[.\-\/]\s*(?:[0-2]\d|3[01])(?![\d.\-]|\s*\p{L})/u, /\d{1,2}월\s*\d{1,2}일$/,
    /\d+\s*(?:분|시간|일|주|개월)\s*전$/, /[★☆]/, /^(?:평점|별점)?\s*[0-5]\.\d(?!\d|\s*\p{L})/u, /(?:조회|추천|댓글|리뷰|후기)\s*[\d,]+/];
  const PRICE = /\d[\d,]*\s*(?:만\s*)?원/;
  const letters = (text) => (text.match(/\p{L}/gu) || []).length;
  // 값, 날짜, 개수(월 39,000원, 12-31, 3개)는 이름이 아니다
  const lettered = (text) => letters(text) > 1 && !/^[^\p{L}]*\d[\d.,]*\s*\p{L}{1,3}$/u.test(clean(text)) && !(PRICE.test(text) && letters(text.replace(new RegExp(PRICE, 'g'), '')) < 4) && !DATED.some((d) => d.test(clean(text)));
  const nodesOf = (root) => { const list = [], walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) if (n.data.trim() && !n.parentElement.closest('script, style, svg, .sr-only')) list.push(n); return list; };

  // 글의 상자 가운데 조상의 overflow 에 잘리지 않고 보이는 부분. 옆으로 밀어서 볼 수 있는 상자(auto)는 자르는 것이 아니다
  const range = document.createRange();
  const boxes = (node) => { const el = node.parentElement;
    if (!el.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return [];
    range.selectNodeContents(node);
    let list = [...range.getClientRects()].map((r) => ({ left: r.left, top: r.top, right: r.right, bottom: r.bottom }));
    for (let p = el; p && p !== document.body; p = p.parentElement) { const s = getComputedStyle(p), b = p.getBoundingClientRect();
      if (/hidden|clip/.test(s.overflowX)) list = list.map((r) => ({ ...r, left: Math.max(r.left, b.left), right: Math.min(r.right, b.right) }));
      if (/hidden|clip/.test(s.overflowY)) list = list.map((r) => ({ ...r, top: Math.max(r.top, b.top), bottom: Math.min(r.bottom, b.bottom) })); }
    return list.filter((r) => r.right - r.left > 2 && r.bottom - r.top > 2); };
  const visible = (node) => boxes(node).length > 0;

  // 클래스는 낱말 단위로 본다(quantity 의 tit 은 제목이 아니다)
  const TITLE_CLASS = /(?:^|[-_])(?:title|tit|name|subject)(?:$|[-_])|(?:Name|Title|Subject)$/, WRITER_CLASS = /(?:^|[-_])(?:author|writer|nick|nickname|user|username|reviewer)(?:$|[-_])/i;
  const REVIEW = '[class*="review"], [class*="comment"], [class*="reply"]';
  const classed = (el, pattern) => [...el.classList].some((c) => pattern.test(c));
  const upTo = (node, item, test) => { for (let el = node.parentElement; el; el = el.parentElement) { if (test(el)) return true; if (el === item) return false; } return false; };
  // 줄 안에 또 늘어선 줄(게시판 묶음의 글 목록)의 글은 그 줄의 것이다. li 하나를 다 채운 article 은 그 li 와 같은 줄이다
  const rowOf = (el) => { let row = el.closest(ROW); while (row && row.matches('article:only-child') && row.parentElement.matches(ROW)) row = row.parentElement; return row; };
  const ownNodes = (item) => nodesOf(item).filter((n) => { const row = rowOf(n.parentElement); return !row || row.contains(item); });
  const isWriter = (node, item) => upTo(node, item, (el) => classed(el, WRITER_CLASS)) || /[*○●]{2,}|\p{L}[*○●]\p{L}?$|\p{L}님$/u.test(clean(node.data))
    || (!!node.parentElement.closest(REVIEW) && upTo(node, item, (el) => [...el.classList].some((c) => /(?:^|[-_])name$/.test(c))));

  // 줄 하나의 자료인지, 작성자와 이름일 수 있는 글(그럴듯한 차례)이 무엇인지
  const read = (item) => { const nodes = ownNodes(item), texts = nodes.map((n) => clean(n.data));
    const dated = texts.filter((t) => DATED.some((d) => d.test(t))).length + item.querySelectorAll('[aria-label*="별점"], [aria-label*="평점"]').length;
    const priced = PRICE.test(texts.join(' ')) && (item.matches('a') || item.querySelector('a, button, img, picture, svg'));
    if (!(dated || priced) || dated > 4) return { writer: null, names: [] };  // 날짜가 여럿이면 줄이 아니라 목록을 담은 칸이다
    const plain = nodes.filter((n) => visible(n) && !n.parentElement.closest(CONTROL));
    const writer = plain.find((n) => letters(n.data) && isWriter(n, item)) || null;
    const words = plain.filter((n) => lettered(n.data) && !isWriter(n, item)).sort((x, y) => y.data.trim().length - x.data.trim().length);
    const under = (test) => words.filter((n) => upTo(n, item, test));
    return { writer, names: [...new Set([...under((el) => el.matches('h2, h3, h4, h5, h6')), ...under((el) => classed(el, TITLE_CLASS)), ...under((el) => el.matches('strong, b')), ...under((el) => el.matches('a'))])] }; };

  // 같은 부모 밑에 같은 모양으로 셋 이상 늘어선 것
  const groups = new Map();
  for (const el of document.querySelectorAll('main li, main article, main tbody tr, main .swiper-slide, main a, main div')) {
    if (el.closest(FIXED)) continue;
    const kinds = groups.get(el.parentElement) || new Map(); groups.set(el.parentElement, kinds);
    const kind = el.tagName + '.' + (el.classList[0] || ''); kinds.set(kind, [...(kinds.get(kind) || []), el]); }

  const style = document.createElement('style');
  style.textContent = '.reveal, .reveal * { opacity: 1 !important; transform: none !important; translate: none !important; scale: none !important; clip-path: none !important; transition: none !important; animation: none !important; }';
  document.head.appendChild(style);
  const slots = new Map(), rows = new Set();
  const old = [];
  try {
    for (const items of [...groups.values()].flatMap((kinds) => [...kinds.values()]).filter((list) => list.length >= 3)) {
      const seen = items.map((item) => ({ item, ...read(item) }));
      const times = new Map(); seen.forEach(({ names }) => new Set(names.map((n) => clean(n.data))).forEach((text) => times.set(text, (times.get(text) || 0) + 1)));
      // 여러 줄에 똑같이 나오는 글(BEST, 30% 할인, 자세히 보기)은 이름이 아니다
      const named = seen.map(({ item, writer, names }) => ({ item, writer, name: names.find((n) => times.get(clean(n.data)) === 1) })).filter(({ writer, name }) => writer || name);
      if (named.length < 3) continue;
      for (const { item, writer, name } of named) { rows.add(item); if (name) slots.set(name, words.title); if (writer) slots.set(writer, words.nick); }
    }
    // 상품 상세나 글 보기의 큰 제목: 가까이에 값이나 날짜가 있다. 목록 위의 게시판 이름은 아래 목록에만 날짜가 있다
    for (const h1 of document.querySelectorAll('main h1')) { const up = h1.parentElement, box = up.parentElement.matches('main, body') ? up : up.parentElement;
      if (h1.closest(FIXED) || box.matches('main, body')) continue;
      const texts = ownNodes(box).filter((n) => !h1.contains(n)).map((n) => clean(n.data));
      if (!texts.some((t) => DATED.some((d) => d.test(t))) && !PRICE.test(texts.join(' '))) continue;
      const node = nodesOf(h1).filter((n) => lettered(n.data) && visible(n)).sort((x, y) => y.data.length - x.data.length)[0];
      if (node) { rows.add(box); slots.set(node, words.title); } }
    if (!slots.size) return { names: [], problems: [] };

    const names = [...slots.keys()].map((n) => clean(n.data));
    const label = (text, el) => { const box = el.closest('[data-section], [id]'); return '「' + clean(text).slice(0, 16) + '」 (' + ((box && (box.dataset.section || box.id)) || el.tagName.toLowerCase()) + ')'; };
    const beside = [...rows].map((row) => ({ row, texts: nodesOf(row).filter((n) => !slots.has(n) && visible(n)), mine: nodesOf(row).filter((n) => slots.has(n)) }));
    const meet = (a, b) => boxes(a).some((x) => boxes(b).some((y) => Math.min(x.right, y.right) - Math.max(x.left, y.left) > 3 && Math.min(x.bottom, y.bottom) - Math.max(x.top, y.top) > 3));
    const outside = (n, row) => { const b = row.getBoundingClientRect(); return boxes(n).some((r) => r.right > b.right + 3 || r.bottom > b.bottom + 3); };
    // 카드 안의 모습: 이름과 겹친 글, 카드 밖으로 나간 글
    const look = () => ({ met: beside.flatMap(({ texts, mine }) => mine.flatMap((m) => texts.filter((t) => meet(m, t)))),
      out: beside.flatMap(({ row, texts, mine }) => [...texts, ...mine].filter((n) => outside(n, row))) });
    const before = { page: measure(), cards: look() };
    slots.forEach((text, node) => { old.push([node, node.data]); node.data = text; });
    const after = { page: measure(), cards: look() };

    // 이미 있던 문제는 다른 항목이 알린다. 이름이 바뀌면 같은 문제도 글이 달라지므로 괄호 속 자리로 견준다
    const place = (told) => (told.match(/\([^()]*\)$|↔.*$/) || [''])[0];
    const added = (was = [], now = []) => { const rest = was.filter((t) => !now.includes(t)).map(place);
      return now.filter((t) => !was.includes(t)).filter((t) => { const at = place(t) ? rest.indexOf(place(t)) : -1; if (at < 0) return true; rest.splice(at, 1); return false; }); };
    // 긴 이름 자신을 가리키는 글이면 자리만 남긴다. 문장 앞머리는 어느 이름이든 같다
    const own = (told) => Object.values(words).some((text) => text.split(' ').some((word) => told.startsWith(word)));
    const problems = [];
    const tell = (kind, list) => [...new Set(list.map((told) => own(told.replace(/^「/, '')) ? '긴 이름 ' + place(told) : told))].forEach((text) => problems.push(kind + ': ' + text));
    const lines = (node) => { range.selectNodeContents(node); return new Set([...range.getClientRects()].filter((r) => r.width > 0).map((r) => Math.round(r.top))).size; };
    if (after.page.scrollWidth > Math.max(after.page.innerWidth, before.page.scrollWidth) + 1) problems.push('화면이 옆으로 밀림');
    tell('화면 밖으로 잘림', added(before.page.cut, after.page.cut));
    // 긴 이름이 다섯 줄로 접히는 것은 괜찮다. 옆의 글이 눌리거나 이름이 거의 한 글자씩 끊길 때만 알린다
    tell('좁은 칸에 찌그러짐', [...added(before.page.squeezed, after.page.squeezed).filter((t) => !own(t)),
      ...[...slots.keys()].filter((n) => lines(n) >= nameLines).map((n) => label(n.data, n.parentElement))]);
    tell('단추·링크가 겹침', added(before.page.overlaps, after.page.overlaps));
    tell('옆의 낱말이 끊김', added(before.page.brokenWords, after.page.brokenWords).filter((t) => !own(t)));
    tell('옆의 글이 사라짐', beside.flatMap(({ texts }) => texts.filter((n) => !visible(n))).map((n) => label(n.data, n.parentElement)));
    tell('이름이 옆의 글을 덮음', after.cards.met.filter((n) => !before.cards.met.includes(n)).map((n) => label(n.data, n.parentElement)));
    tell('카드 밖으로 나감', after.cards.out.filter((n) => !before.cards.out.includes(n)).map((n) => label(n.data, n.parentElement)));
    return { names, problems };
  } finally {
    old.forEach(([node, text]) => { node.data = text; });
    style.remove();
  }
}"""


def judge_long_text(found: list):
    """found: 폭으로 묶은 문제의 글. 통과면 None."""
    if not found:
        return None
    shown = found[:SHOWN] + ([f"외 {len(found) - SHOWN}곳"] if len(found) > SHOWN else [])
    return (f"글 제목·상품 이름·작성자 이름이 길어지면 화면이 어긋나는 곳이 {len(found)}곳 있습니다(격자 칸은 minmax(0, 1fr), flex 자식은 min-width: 0 으로 "
            "줄어들게 하고, 이름은 줄을 바꾸거나 말줄임합니다. 카드 높이를 고정하지 않습니다).", shown)
