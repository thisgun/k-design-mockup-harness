"""check_html.py --browser 가 쓰는 브라우저 검사. Playwright가 있을 때만 동작한다.

Playwright가 없거나 브라우저를 열지 못하면 모든 항목을 '미검증'으로 돌려주고 오류로 세지 않는다.
각 항목은 따로 실행되어, 한 항목이 도중에 죽으면 그 항목만 '미검증'이 된다.
결과는 (수준, 키, 메시지, 세부 목록) 튜플의 목록이다.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from check_html_long_text import LONG_TEXT_JS, NAME_LINES, WORDS, judge_long_text
from check_html_page_color import PAGE_COLOR_JS, judge_page_color

ERROR, WARN, UNVERIFIED = "오류", "주의", "미검증"
WIDTHS = (375, 960, 1024, 1100, 1440)
# 가로 넘침만 더 좁은 폭에서도 잰다. 다른 측정까지 넓히면 실행 시간이 늘고 새 오판정이 생긴다.
OVERFLOW_ONLY_WIDTHS = (320,)
DESKTOP, MOBILE = 1440, 375
VIEW_HEIGHT = 900
SETTLE_MS = 400
WAIT_MS = 2000
SCROLL_PROBE_Y = 600
INSTALL_HINT = "설치하려면: pip install playwright && python -m playwright install chromium"
# webkit 은 사파리(아이폰의 모든 브라우저)와 같은 엔진이다. 파이어폭스와 함께 마지막에 한 번 더 볼 때 고른다.
ENGINES = ("chromium", "webkit", "firefox")
DEFAULT_ENGINE = ENGINES[0]


class Unverifiable(Exception):
    """페이지 탓이 아니라 검사 조건이 안 맞아 판정할 수 없을 때. 오류가 아니라 미검증으로 센다."""


@dataclass(frozen=True)
class BrowserCheck:
    title: str
    basis: str
    level: str = ERROR


BROWSER_CHECKS = {
    "b-console": BrowserCheck("콘솔 오류(브라우저)", "C9"),
    "b-overflow": BrowserCheck("가로 넘침·화면 밖으로 잘린 글 320·375·960·1024·1100·1440(브라우저)", "C6, html-from-prompt §5 ⑤"),
    "b-overlap": BrowserCheck("버튼·링크가 옆 요소와 겹침 375·960·1024·1100·1440(브라우저)", "C6"),
    "b-squeezed": BrowserCheck("좁은 칸에 찌그러진 글 375·960·1024·1100·1440(브라우저)", "C6"),
    "b-svg-text": BrowserCheck("줄어든 그림 속 12px 미만 글자 375·960·1024·1100·1440(브라우저)", "C15, html-mockup-build 접근성·성능(글자 크기 하한)"),
    "b-legend-grid": BrowserCheck("사파리에서 묶음 이름(legend)이 선택지 옆 칸에 섞임 375·960·1024·1100·1440(브라우저)", "C6, html-mockup-build 브라우저 차이"),
    "b-swiper": BrowserCheck(".swiper 초기화(브라우저)", "C11, C5"),
    "b-header": BrowserCheck("스크롤 헤더 is-scrolled 전환(브라우저)", "C3"),
    "b-mega": BrowserCheck("1440 hover 메가메뉴(브라우저)", "C4"),
    "b-drawer": BrowserCheck("375 햄버거 → 왼쪽 dialog, 딤·Esc로 닫힘(브라우저)", "C6"),
    "b-reduced": BrowserCheck("움직임 줄이기에서 일시정지 버튼 숨김(브라우저)", "C12"),
    "b-dark": BrowserCheck("다크 토글 → data-theme=\"dark\"(브라우저)", "C7"),
    "b-word-break": BrowserCheck("낱말 하나가 두 줄로 끊김 375·960·1024·1100·1440(브라우저)", "C6, korean-typography 1절"),
    "b-contrast": BrowserCheck("글자와 바탕의 대비 4.5(큰 글자 3) 미만, 라이트 다섯 폭과 다크 1440(브라우저)", "C7"),
    "b-page-color": BrowserCheck("밝은 화면의 글이 흰색이 아닌 바탕에 놓임 1440(브라우저)", "html-mockup-build 밝은 화면의 바탕", WARN),
    "b-long-text": BrowserCheck("이름이 길어지면 어긋나는 화면 320·375·960·1024·1100·1440(브라우저)", "C6, html-mockup-build 긴 이름"),
    "b-popup-offscreen": BrowserCheck("꼬리의 펼침 목록이 화면 밖으로 열림 375·1440(브라우저)", "C6, html-mockup-build 꼬리"),
    "b-menu-switch": BrowserCheck("메뉴 전환 959 햄버거 → 960 가로 메뉴(브라우저)", "C4, C6, html-mockup-build 반응형(메뉴 전환 960px)"),
    "b-img": BrowserCheck("사진 파일·크기 속성·지연 로딩 375·1440(브라우저)", "references/photos.md"),
}
# 첫 화면 높이의 이 배수보다 아래에서 시작하는 사진은 지연 로딩해야 한다. 바로 아래 사진은 곧 보이므로 봐준다.
LAZY_BELOW_SCREENS = 1.5
PHOTO_PROBE_MS = 4000

VISIBLE_JS = """const vis = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
  return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity) > 0.05; };"""

# 찌그러진 글: 글자 12자 이상인 글 요소가 글자 6개 폭보다 좁은 칸에서 5줄 이상으로 접힌 것.
# 격자 칸 지정이 다른 규칙에 덮여 카드가 좁아질 때 생긴다. 가로 넘침이 없어 넘침 검사로는 보이지 않는다.
SQUEEZED_MAX_CHARS_WIDE = 6
SQUEEZED_MIN_LINES = 5
SQUEEZED_MIN_TEXT = 12
SQUEEZED_JS = """[...document.querySelectorAll('p, li, h1, h2, h3, h4, dd, dt, figcaption, blockquote')].filter((el) => {
    const text = (el.innerText || '').trim(); if (text.length < %d) return false;
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    if (r.width <= 0 || r.height <= 0 || s.visibility === 'hidden' || s.display === 'none') return false;
    const size = parseFloat(s.fontSize) || 16; const line = parseFloat(s.lineHeight) || size * 1.5;
    return r.width / size < %d && r.height / line >= %d;
  }).map((el) => (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 24))""" % (
    SQUEEZED_MIN_TEXT, SQUEEZED_MAX_CHARS_WIDE, SQUEEZED_MIN_LINES)

# 그림 속 글자: SVG 의 글자는 그림이 줄면 함께 줄어든다. CSS 에 적힌 크기가 아니라 화면에 그려지는 크기를 잰다.
SVG_TEXT_MIN_PX = 12
SVG_TEXT_JS = """[...document.querySelectorAll('svg text')].flatMap((el) => {
    const text = el.textContent.trim().replace(/\\s+/g, ' '); const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    const drawn = el.getScreenCTM();
    if (!text || !drawn || r.width <= 0 || r.height <= 0 || s.visibility === 'hidden') return [];
    const size = parseFloat(s.fontSize) * Math.hypot(drawn.b, drawn.d);
    return size < %d - 0.05 ? [text.slice(0, 24) + ' ' + size.toFixed(1) + 'px'] : [];
  })""" % SVG_TEXT_MIN_PX

# 묶음 이름: 사파리 계열(webkit 27.2 에서 확인)은 격자인 fieldset 에 min-width 를 주면(칸이 줄어들게 하는 min-width: 0 이 흔하다)
# legend 를 격자 칸 하나로 센다. min-width 가 기본값(min-content)이면 윗줄에 둔다. 크롬·파이어폭스는 늘 윗줄이다.
# 크롬에서는 멀쩡해 보이므로 모양이 아니라 짜임으로 찾는다: 칸이 나란한 격자이고, legend 가 줄을 다 쓰지도 흐름에서 빠지지도 않은 것.
LEGEND_GRID_JS = """[...document.querySelectorAll('fieldset > legend')].flatMap((legend) => {
    const group = legend.parentElement; const s = getComputedStyle(legend);
    const box = getComputedStyle(group); const outOfFlow = (style) => /absolute|fixed/.test(style.position);
    if (!/grid/.test(box.display) || box.minWidth === 'min-content' || !group.checkVisibility({ visibilityProperty: true })) return [];
    if (s.display === 'none' || outOfFlow(s) || s.float !== 'none') return [];
    const columns = box.gridTemplateColumns.split(' ').length; const end = s.gridColumnEnd;
    const reached = end.startsWith('span') ? parseInt(end.slice(4)) : parseInt(end) - 1;
    if (s.gridColumnStart === '1' && (end === '-1' || reached >= columns)) return [];
    const tops = [...group.children].filter((el) => el !== legend && !outOfFlow(getComputedStyle(el))).map((el) => el.getBoundingClientRect())
      .filter((r) => r.width > 0 && r.height > 0).map((r) => Math.round(r.top));
    return new Set(tops).size < tops.length ? [legend.textContent.trim().replace(/\\s+/g, ' ').slice(0, 24)] : [];
  })"""

# 겹침: 버튼·링크의 상자가, 조상도 자손도 아니고 바탕색이 있는 요소와 가로·세로 모두 8px 이상 겹친 것.
# 둘 다 일반 흐름(공통 조상까지 absolute·fixed·sticky 없음)일 때만 본다. 일반 흐름의 상자는 원래 겹치지 않으므로
# 겹쳤다면 높이를 잘못 준 막대나 음수 여백이 버튼을 덮은 것이다. 배지·떠 있는 버튼처럼 일부러 띄운 요소는 보지 않는다.
# 슬라이더 안(변형·겹쳐 쌓기)과 등장 연출로 옮겨진 상태는 재지 않는다(연출의 이동과 전환을 잠깐 끄고 잰다.
# 전환을 끄지 않으면 이동을 끈 직후에도 요소가 옮겨지는 중이라 옆 요소와 겹친 것으로 재진다).
# data-overlap-ok 를 단 요소(히어로 위로 올라온 바로가기 판처럼 디자인이 정한 겹침) 안의 단추·링크는 그 요소 밖과의
# 겹침을 세지 않는다. 그 판이 바깥의 단추를 덮는 것은 여전히 잡는다.
OVERLAP_MIN_PX = 8
OVERLAP_MAX_CONTROLS = 300
OVERLAP_JS = """(() => {
    const style = document.createElement('style');
    style.textContent = '.reveal, .reveal * { transform: none !important; translate: none !important; '
      + 'scale: none !important; transition: none !important; animation: none !important; }';
    document.head.appendChild(style);
    const shown = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
      return r.width >= %(min)d && r.height >= %(min)d && s.display !== 'none' && s.visibility !== 'hidden'; };
    const flowUpTo = (el, stop) => { for (let n = el; n && n !== stop; n = n.parentElement) {
      const p = getComputedStyle(n).position; if (p === 'absolute' || p === 'fixed' || p === 'sticky') return false; } return true; };
    const common = (a, b) => { for (let n = a.parentElement; n; n = n.parentElement) if (n.contains(b)) return n; return null; };
    const painted = (el) => { const m = getComputedStyle(el).backgroundColor.match(/[\\d.]+/g);
      return !!m && (m.length < 4 || parseFloat(m[3]) > 0.05) && !(m.length >= 4 && parseFloat(m[3]) === 0); };
    const name = (el) => ((el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 14)
      || el.className.toString().split(' ')[0] || el.tagName.toLowerCase());
    const controls = [...document.querySelectorAll('button, a[href]')].filter((el) => shown(el) && !el.closest('.swiper')).slice(0, %(max)d);
    const blocks = [...document.querySelectorAll('body *')].filter((el) => shown(el) && painted(el) && !el.closest('.swiper'))
      .map((el) => [el, el.getBoundingClientRect()]);
    const found = [];
    for (const control of controls) {
      const c = control.getBoundingClientRect();
      const intended = control.closest('[data-overlap-ok]');
      for (const [el, r] of blocks) {
        if (el === control || el.contains(control) || control.contains(el)) continue;
        if (intended && !intended.contains(el)) continue;
        const w = Math.min(c.right, r.right) - Math.max(c.left, r.left);
        const h = Math.min(c.bottom, r.bottom) - Math.max(c.top, r.top);
        if (w < %(min)d || h < %(min)d) continue;
        const root = common(control, el);
        if (!root || !flowUpTo(control, root) || !flowUpTo(el, root)) continue;
        found.push(name(control) + ' ↔ ' + (el.className.toString().split(' ')[0] || el.tagName.toLowerCase()));
        break;
      }
    }
    style.remove();
    return [...new Set(found)];
  })()""" % {"min": OVERLAP_MIN_PX, "max": OVERLAP_MAX_CONTROLS}

# 낱말 끊김: keep-all 이 걸린 글에서 낱말(공백으로 나눈 2~20자, 주소·경로 모양은 뺀다)의 글자 상자가 두 줄에 걸친 곳.
# 칸이 낱말보다 좁거나(「38,00 / 0원」), 가운뎃점·빗금이 줄바꿈 자리가 된 것(「사료 / ·간식」 — keep-all 이어도 꺾인다)이다.
# 처음 화면에 숨은 탭 패널도 재는 동안만 펼쳤다가 되돌린다(탭을 누르면 보일 글이다).
# 눈에만 감춘 글(클래스 없이 clip·1px 상자로 줄인 표 머리 등)은 화면 읽기 프로그램만 읽으므로 뺀다.
# 여는 괄호 앞과 닫는 괄호 뒤는 칸이 넉넉해도 브라우저가 줄을 바꾸는 자리라 세지 않는다(「넉넉한 채 / (온돌방)」).
# 중국어·일본어는 띄어쓰기가 없어 문장이 통째로 「낱말」이 되므로 뺀다(한글이 섞인 낱말은 그대로 본다).
WORD_BREAK_LIMIT = 12
WORD_BREAK_JS = """(() => {
    const shown = [...document.querySelectorAll('[role="tabpanel"]')].filter((p) => getComputedStyle(p).display === 'none')
      .map((p) => ({ p, hidden: p.hidden, style: p.getAttribute('style') }));
    shown.forEach(({ p }) => { p.hidden = false; p.style.setProperty('display', 'block', 'important'); });
    const found = []; const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const range = document.createRange();
    const clipped = (el) => { for (let n = el; n && n !== document.body; n = n.parentElement) { const s = getComputedStyle(n);
      if (s.clip === 'rect(0px, 0px, 0px, 0px)' || s.clipPath === 'inset(50%%)') return true;
      const b = n.getBoundingClientRect(); if (b.width <= 1 && b.height <= 1 && s.overflow !== 'visible') return true; } return false; };
    const topOf = (node, at) => { range.setStart(node, at); range.setEnd(node, at + 1);
      const b = [...range.getClientRects()].find((r) => r.width > 0); return b ? Math.round(b.top) : null; };
    const splitsInside = (node, start, word) => { let before = null;
      for (let i = 0; i < word.length; i += 1) { const top = topOf(node, start + i); if (top === null) continue;
        if (before !== null && top !== before && !/[(\\[{「『《〈（［｛【〔]/.test(word[i]) && !/[)\\]}」』》〉）］｝】〕]/.test(word[i - 1])) return true;
        before = top; }
      return false; };
    try {
    for (let node = walker.nextNode(); node && found.length < %d; node = walker.nextNode()) {
      const host = node.parentElement; if (!host) continue;
      const r = host.getBoundingClientRect(); const s = getComputedStyle(host);
      if (r.width <= 0 || r.height <= 0 || s.visibility === 'hidden' || s.display === 'none' || s.wordBreak !== 'keep-all'
        || host.closest('.swiper, [aria-hidden="true"], .sr-only, script, style, textarea, template') || clipped(host)) continue;
      for (const match of (node.nodeValue || '').matchAll(/\\S+/g)) {
        const word = match[0]; if (word.length < 2 || word.length > 20 || /[@:_-]|\\/\\//.test(word)) continue;
        if (/[\\p{Script=Han}\\p{Script=Hiragana}\\p{Script=Katakana}]/u.test(word) && !/\\p{Script=Hangul}/u.test(word)) continue;
        range.setStart(node, match.index); range.setEnd(node, match.index + word.length);
        const tops = new Set([...range.getClientRects()].filter((b) => b.width > 0).map((b) => Math.round(b.top)));
        if (tops.size > 1 && splitsInside(node, match.index, word)) { const box = host.closest('[data-section], [id]');
          found.push(word + ' (' + ((box && (box.dataset.section || box.id)) || host.tagName.toLowerCase()) + ')'); break; }
      }
    }
    } finally {
      shown.forEach(({ p, hidden, style }) => { p.hidden = hidden; if (style === null) p.removeAttribute('style'); else p.setAttribute('style', style); });
    }
    return [...new Set(found)].slice(0, 6);
  })()""" % WORD_BREAK_LIMIT

# 글자 대비: 화면에 그려진 글자색과, 그 글을 덮은 가장 가까운 칠한 바탕의 색을 비교한다(색 표기가 oklch 등이어도 캔버스에
# 칠해 RGB 로 읽는다). 바탕에 그림이 있으면(그라데이션 포함) 색을 알 수 없어 뺀다. 히어로 위에 투명하게 겹치는 머리,
# 슬라이더, 대화상자, 반투명 글자도 뺀다. 강조색 글자가 흰 바탕에서는 맞아도 회색 면 위에서 모자란 경우를 잡는다.
CONTRAST_JS = """(() => {
    const canvas = document.createElement('canvas'); canvas.width = 1; canvas.height = 1;
    const paint = canvas.getContext('2d', { willReadFrequently: true });
    const rgb = (value) => { paint.clearRect(0, 0, 1, 1); paint.fillStyle = '#000'; paint.fillStyle = value; paint.fillRect(0, 0, 1, 1);
      return [...paint.getImageData(0, 0, 1, 1).data.slice(0, 3)]; };
    const alpha = (value) => { paint.clearRect(0, 0, 1, 1); paint.fillStyle = 'rgba(0,0,0,0)'; paint.fillStyle = value; paint.fillRect(0, 0, 1, 1);
      return paint.getImageData(0, 0, 1, 1).data[3] / 255; };
    const channel = (v) => { const x = v / 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
    const luminance = (c) => 0.2126 * channel(c[0]) + 0.7152 * channel(c[1]) + 0.0722 * channel(c[2]);
    const backdrop = (el) => { for (let n = el; n; n = n.parentElement) { const s = getComputedStyle(n);
        if (s.backgroundImage !== 'none') return null; if (alpha(s.backgroundColor) > 0.95) return rgb(s.backgroundColor); }
      return rgb(getComputedStyle(document.documentElement).backgroundColor); };
    // 확인 — 조상만 따라가면 히어로처럼 바탕 그림을 형제 층(겹쳐 쌓은 칸, absolute 층)에 둔 짜임에서 바탕을 잘못 잡는다.
    // 기준에 못 미친 글만 화면 안으로 옮겨, 그 자리에 실제로 겹쳐 그려진 요소를 위에서부터 보고 글 바로 아래의 첫 칠한 바탕으로
    // 다시 잰다. 그 사이에 그림·영상이나 칠한 가상 요소가 있으면 바탕을 알 수 없어 null(뺀다). 화면 안으로 못 옮기는 글도 null
    const media = (el) => ['IMG', 'VIDEO', 'CANVAS', 'PICTURE', 'IFRAME', 'svg'].includes(el.tagName);
    const pseudoPainted = (el) => ['::before', '::after'].some((p) => { const s = getComputedStyle(el, p);
      return s.content !== 'none' && (s.backgroundImage !== 'none' || alpha(s.backgroundColor) > 0.05); });
    const stacked = (t) => { t.scrollIntoView({ block: 'center', behavior: 'instant' });
      const r = t.getBoundingClientRect(); const x = r.left + r.width / 2; const y = r.top + r.height / 2;
      if (x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) return null;
      const stack = document.elementsFromPoint(x, y); const at = stack.indexOf(t); if (at < 0) return null;
      for (const el of stack.slice(at)) { if (el.contains(t) && el !== document.documentElement && pseudoPainted(el)) return null;
        const s = getComputedStyle(el); if (s.backgroundImage !== 'none' || media(el)) return null;
        if (alpha(s.backgroundColor) > 0.95) return rgb(s.backgroundColor); }
      return rgb(getComputedStyle(document.documentElement).backgroundColor); };
    const loose = document.createElement('style'); loose.textContent = '* { pointer-events: auto !important; }';
    document.head.appendChild(loose);
    const ratioOf = (fg, bg) => { const [hi, lo] = [luminance(fg), luminance(bg)].sort((a, b) => b - a); return (hi + 0.05) / (lo + 0.05); };
    const found = [];
    for (const t of document.querySelectorAll('p, h1, h2, h3, h4, h5, li, dd, dt, td, th, label, span, a, small, strong, em, button')) {
      const text = (t.textContent || '').trim();
      if (t.children.length || text.length < 2 || t.closest('header, .swiper, dialog, [aria-hidden="true"], .sr-only, [disabled]')) continue;
      const r = t.getBoundingClientRect(); const s = getComputedStyle(t);
      if (r.width <= 0 || r.height <= 0 || s.visibility === 'hidden' || s.display === 'none' || parseFloat(s.opacity) < 1 || alpha(s.color) < 1) continue;
      const bg = backdrop(t); if (!bg) continue;
      const size = parseFloat(s.fontSize); const need = size >= 24 || (size >= 18.66 && parseInt(s.fontWeight, 10) >= 700) ? 3 : 4.5;
      if (ratioOf(rgb(s.color), bg) >= need) continue;
      const seen = stacked(t); if (!seen) continue;
      const ratio = ratioOf(rgb(s.color), seen);
      if (ratio < need) found.push(text.replace(/\\s+/g, ' ').slice(0, 16) + ' ' + ratio.toFixed(2));
    }
    loose.remove(); window.scrollTo({ top: 0, behavior: 'instant' });
    return [...new Set(found)].slice(0, 8);
  })()"""

# 꼬리의 펼침 목록: 꼬리는 페이지 맨 아래라 아래로 여는 목록(패밀리 사이트, 언어·통화 선택)은 화면 밖으로 나간다.
# 맨 아래까지 내린 채 꼬리의 펼침 단추를 하나씩 눌러, 새로 뜬 떠 있는 요소(absolute·fixed)가 화면 위아래 밖으로 나가는지 잰다.
# 흐름 안에서 펼쳐지는 접이식 칸(휴대폰 꼬리 아코디언)은 떠 있지 않아 보지 않는다. 잰 뒤 다시 눌러 닫는다.
FOOTER_POPUP_JS = """async (settleMs) => {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const shown = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 8 && r.height > 8 && s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > 0.05; };
  const floating = (el) => ['absolute', 'fixed'].includes(getComputedStyle(el).position) && shown(el);
  const footer = document.querySelector('footer'); if (!footer) return [];
  const buttons = [...footer.querySelectorAll('[aria-haspopup], [aria-expanded]')].filter(shown).slice(0, 6);
  const out = [];
  for (const button of buttons) {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' });
    await wait(200);
    const before = new Set([...footer.querySelectorAll('*')].filter(floating));
    button.click();
    await wait(settleMs);
    const label = (button.getAttribute('aria-label') || button.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 14);
    for (const el of [...footer.querySelectorAll('*')].filter((n) => floating(n) && !before.has(n) && !n.contains(button))) {
      const r = el.getBoundingClientRect();
      if (r.bottom > window.innerHeight + 1) { out.push(label + ' · 아래로 ' + Math.round(r.bottom - window.innerHeight) + 'px'); break; }
      if (r.top < -1) { out.push(label + ' · 위로 ' + Math.round(-r.top) + 'px'); break; }
    }
    button.click();
    await wait(200);
  }
  window.scrollTo({ top: 0, behavior: 'instant' });
  return [...new Set(out)];
}"""

# 잘린 글: main(이나 html·body)에 overflow-x: clip·hidden 을 걸면 가로 스크롤이 생기지 않아, 화면 밖으로 나간 글과 단추가
# 잘려도 scrollWidth 로는 보이지 않는다. 그 숨김과 등장 연출을 잠깐 끄고, 화면 가장자리를 넘은 글·단추·입력 칸·사진을 찾는다.
# 스스로 자르거나 넘기는 조상(표의 가로 넘기기, 슬라이더, 흐르는 띠) 안, aria-hidden 장식, 대체 글이 빈 사진, 안 보이는 요소,
# 화면 밖으로 통째로 치운 것(스킵 링크, 닫힌 붙박이 판)은 일부러 한 것이라 뺀다.
# 입력 칸과 사진은 브라우저 기본 스타일이 overflow: clip·auto 라 자기 자신의 값은 보지 않고 조상만 본다. 글은 담은 칸이
# 화면 안에 있을 때만 그 칸의 overflow 를 본다(말줄임). 칸째 밖으로 나갔으면 잘린 것이다.
# 등장 연출은 .reveal 자신의 이동만 끈다. 그 안의 transform 은 가운데 맞춤 같은 배치일 수 있다.
CUT_EDGE_PX = 2
CUT_LIMIT = 6
CUT_JS = """(() => {
    const roots = [document.documentElement, document.body, ...document.querySelectorAll('main')];
    const style = document.createElement('style');
    style.textContent = 'html, body, main { overflow-x: visible !important; } .reveal { opacity: 1 !important; transform: none !important; clip-path: none !important; '
      + 'translate: none !important; scale: none !important; transition: none !important; animation: none !important; }';
    document.head.appendChild(style);
    const crosses = (r) => r.width > 1 && r.height > 1 && r.right > 0 && (r.right > innerWidth + %(edge)d || r.left < -%(edge)d);
    const intended = (from, box) => { for (let n = from; n && !roots.includes(n); n = n.parentElement) { const s = getComputedStyle(n);
      if (s.overflowX !== 'visible' || s.clipPath !== 'none' || n.matches('.swiper, dialog, [aria-hidden="true"], .sr-only')
        || (s.position === 'fixed' && box.left >= innerWidth)) return true; } return false; };
    const seen = (el) => !el.closest('[aria-hidden="true"]') && el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
    const name = (el, text) => { const box = el.closest('[data-section], [id]');
      return (text.trim().replace(/\\s+/g, ' ').slice(0, 24) || el.tagName.toLowerCase())
        + ' (' + ((box && (box.dataset.section || box.id)) || el.tagName.toLowerCase()) + ')'; };
    const found = []; const range = document.createRange();
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const host = node.parentElement;
      if (!node.nodeValue.trim() || host.closest('script, style, template, noscript, svg')) continue;
      range.selectNodeContents(node);
      const out = [...range.getClientRects()].find(crosses);
      if (out && seen(host) && !intended(crosses(host.getBoundingClientRect()) ? host.parentElement : host, out)) found.push(name(host, node.nodeValue));
    }
    for (const el of document.querySelectorAll('button, a[href], input, select, textarea, img:not([alt=""])')) {
      const box = el.getBoundingClientRect();
      if (crosses(box) && seen(el) && !intended(el.parentElement, box)) {
        found.push(name(el, el.innerText || el.getAttribute('aria-label') || el.alt || el.placeholder || '')); }
    }
    style.remove();
    return [...new Set(found)].slice(0, %(limit)d);
  })()""" % {"edge": CUT_EDGE_PX, "limit": CUT_LIMIT}

WIDTH_JS = """() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
  cut: """ + CUT_JS + """ })"""

# 이름을 긴 글로 바꾸기 전과 뒤에 재는 것. 색과 글자 크기는 글이 길어져도 같으므로 뺀다
LONG_MEASURE_JS = """() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
  cut: """ + CUT_JS + """,
  squeezed: """ + SQUEEZED_JS + """,
  overlaps: """ + OVERLAP_JS + """,
  brokenWords: """ + WORD_BREAK_JS + """ })"""

SURVEY_JS = """() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
  squeezed: """ + SQUEEZED_JS + """,
  svgText: """ + SVG_TEXT_JS + """,
  legends: """ + LEGEND_GRID_JS + """,
  overlaps: """ + OVERLAP_JS + """,
  brokenWords: """ + WORD_BREAK_JS + """,
  faint: """ + CONTRAST_JS + """,
  painted: """ + PAGE_COLOR_JS + """,
  swipers: document.querySelectorAll('.swiper').length,
  idle: [...document.querySelectorAll('.swiper')].filter((el) => !el.classList.contains('swiper-initialized'))
    .map((el) => el.dataset.slider || el.className.slice(0, 40)),
  // 연출을 껐다 켜면 전환이 다시 돌므로 맨 끝에 잰다
  cut: """ + CUT_JS + """ })"""

HEADER_SCROLLED_JS = """() => { const el = document.querySelector('.is-scrolled'); const h = document.querySelector('header');
  return !!el && !!h && (el === h || el.contains(h) || h.contains(el)); }"""

MARK_JS = """([selectors, mark, preferDialog]) => { """ + VISIBLE_JS + """
  for (const selector of selectors) {
    let found = [...document.querySelectorAll(selector)].filter(vis);
    if (preferDialog) {
      const toDialog = found.filter((el) => { const t = document.getElementById(el.getAttribute('aria-controls')); return t && t.tagName === 'DIALOG'; });
      found = toDialog.length ? toDialog : found;
      // 머리에 검색 dialog 단추가 먼저 있어도 사이드메뉴 단추를 고른다: 이름에 메뉴, 없으면 대상에 drawer 클래스.
      const named = found.filter((el) => /메뉴|menu/i.test(el.getAttribute('aria-label') || el.textContent));
      const drawers = found.filter((el) => { const t = document.getElementById(el.getAttribute('aria-controls')); return t && t.classList.contains('drawer'); });
      found = named.length ? named : drawers.length ? drawers : found;
    }
    if (found.length) { found[0].setAttribute(mark, '1'); return (found[0].getAttribute('aria-label') || found[0].textContent).trim().slice(0, 30); }
  }
  return null; }"""

MEGA_OPEN_JS = """() => { """ + VISIBLE_JS + """
  const t = document.querySelector('[data-check-mega]'); if (!t) return false;
  if (t.getAttribute('aria-expanded') === 'true') return true;
  const h = document.querySelector('header'); if (h && h.classList.contains('is-mega-open')) return true;
  return vis(document.getElementById(t.getAttribute('aria-controls'))); }"""

MEGA_CLOSED_FOCUSABLE_JS = """() => {
  const t = document.querySelector('[data-check-mega]');
  const panels = new Set([document.getElementById(t && t.getAttribute('aria-controls')), ...document.querySelectorAll('header .mega')]);
  const out = [];
  for (const panel of panels) {
    if (!panel) continue;
    for (const el of panel.querySelectorAll('a[href], button, input, select, textarea, [tabindex]')) {
      if (el.tabIndex < 0 || el.closest('[inert]') || !el.checkVisibility({ visibilityProperty: true })) continue;
      out.push((el.getAttribute('aria-label') || el.textContent).trim().slice(0, 30));
    }
  }
  return [...new Set(out)]; }"""

DIALOG_BOX_JS = """() => { const d = document.querySelector('dialog[open]'); if (!d) return null;
  const r = d.getBoundingClientRect(); return { left: r.left, right: r.right, width: innerWidth, height: innerHeight }; }"""

PAUSE_BUTTONS_JS = """() => { """ + VISIBLE_JS + """
  // 자동 재생 슬라이더의 단추만 본다: data-autoplay-toggle, 슬라이더 안, 슬라이더를 가리키는 aria-controls,
  // 또는 슬라이더를 품은 같은 칸(부모·조부모의 자식, 단추가 감싸개 안에 있는 경우까지).
  const ofSlider = (b) => { const c = document.getElementById(b.getAttribute('aria-controls'));
    const near = (e) => !!(e && e.querySelector(':scope > .swiper'));
    return b.hasAttribute('data-autoplay-toggle') || !!b.closest('.swiper') || !!(c && (c.matches('.swiper') || c.querySelector('.swiper')))
      || near(b.parentElement) || near(b.parentElement && b.parentElement.parentElement); };
  return [...document.querySelectorAll('button, [role="button"]')]
    .filter((b) => /일시\\s*정지|정지|멈춤|재생|\\b(?:pause|play)\\b/i.test([b.getAttribute('aria-label'), b.title, b.textContent].join(' ')))
    .filter(ofSlider).filter(vis).map((b) => (b.getAttribute('aria-label') || b.textContent).trim().slice(0, 30)); }"""

IS_DARK_JS = "() => document.documentElement.getAttribute('data-theme') === 'dark'"
DIALOG_OPEN_JS = "() => !!document.querySelector('dialog[open]')"
DIALOG_CLOSED_JS = "() => !document.querySelector('dialog[open]')"

# 한 페이지 랜딩: 1440 에서 보이는 머리 nav 링크가 몇 개뿐이고 모두 같은 페이지 구역(#id)으로 바로 가면 메가메뉴를 두지 않는다.
LANDING_NAV_MAX = 4
LANDING_NAV_JS = """(() => {
    const links = [...document.querySelectorAll('header nav a[href]')].filter((a) => { const r = a.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
    return links.length > 0 && links.length <= %d && links.every((a) => /^#[^#\\s]+$/.test(a.getAttribute('href')));
  })()""" % LANDING_NAV_MAX
MEGA_SELECTORS = ["header nav [data-mega]", "header [data-mega]", "header nav li > button[aria-controls]", "header nav [aria-haspopup]"]
BURGER_SELECTORS = ["header [aria-controls][aria-expanded]", "[aria-controls][aria-expanded]"]
HEADER_BURGER_SELECTORS = BURGER_SELECTORS[:1]

# 메뉴 전환 폭: 959 이하는 햄버거, 960 이상은 머리 nav 의 가로 메뉴. 햄버거는 959 에서 b-drawer 와 같은 기준으로 고르고,
# 그 단추가 여는 사이드메뉴(aria-controls 대상)를 가리키는 머리 안 단추를 두 폭에서 센다. 전체 카테고리 단추([data-mega])는
# 960 이상에서도 주 메뉴 옆에 남을 수 있어 햄버거로 세지 않는다.
MENU_SWITCH = 960
# 사진마다 파일을 따로 불러 깨졌는지 본다. 지연 로딩이라 아직 받지 않은 사진도 같은 방법으로 잡는다.
# 같은 줄 판정: 사진에서 위로 올라가며 사진이 든 형제가 처음 생기는 부모를 그 사진의 줄(목록·격자)로, 형제를 카드로 본다.
# 구역(section·main·머리·꼬리·nav·aside·dialog)을 넘어 올라가지 않으니 구역이 다른 같은 사진은 세지 않는다.
# data: 그림(자리 표시)과 슬라이더가 복제한 슬라이드는 뺀다.
IMAGES_JS = """async ([probeMs, belowScreens]) => {
  const probe = (src) => new Promise((done) => { const im = new Image();
    const timer = setTimeout(() => done(true), probeMs);
    im.onload = () => { clearTimeout(timer); done(true); }; im.onerror = () => { clearTimeout(timer); done(false); }; im.src = src; });
  const H = innerHeight, W = innerWidth;
  const BOUNDARY = 'section, main, header, footer, nav, aside, dialog, body';
  const isShown = (img) => { const r = img.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && img.checkVisibility({ opacityProperty: true, visibilityProperty: true }); };
  const rowOf = (img) => { let card = img;
    while (card.parentElement) { const row = card.parentElement;
      if ([...row.children].some((c) => c !== card && c.querySelector('img'))) return [row, card];
      if (row.matches(BOUNDARY)) return [null, null];
      card = row; }
    return [null, null]; };
  const rows = new Map();
  for (const img of document.images) {
    const src = img.getAttribute('src') || '';
    if (!src || src.startsWith('data:') || !isShown(img) || img.closest('.swiper-slide-duplicate')) continue;
    const [row, card] = rowOf(img);
    if (!row) continue;
    const cards = rows.get(row) || new Map(); rows.set(row, cards);
    cards.set(src, (cards.get(src) || new Set()).add(card));
  }
  const repeated = new Set([...rows.values()].flatMap((cards) => [...cards].filter(([, set]) => set.size > 1).map(([src]) => src)));
  return Promise.all([...document.images].map(async (img) => {
    const src = img.getAttribute('src') || '';
    const r = img.getBoundingClientRect();
    const shown = isShown(img);
    const name = src.startsWith('data:') ? '(data: 그림)' : (src.split('/').pop() || '(src 없음)').slice(0, 60);
    return { name, repeat: shown && repeated.has(src), broken: src ? !(await probe(img.src)) : false,
      sized: img.hasAttribute('width') && img.hasAttribute('height'), lazy: img.loading === 'lazy',
      inFirst: shown && r.top < H && r.bottom > 0 && r.left < W && r.right > 0,
      belowFold: shown && r.top + scrollY >= H * belowScreens };
  }));
}"""

BURGER_TARGET_JS ="() => document.querySelector('[data-check-burger]').getAttribute('aria-controls')"
MENU_SEEN_JS = """(target) => {
  const seen = (el) => { const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1 && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight
      && el.checkVisibility({ opacityProperty: true, visibilityProperty: true }); };
  const name = (el) => (el.getAttribute('aria-label') || el.textContent).trim().slice(0, 30);
  const opensDrawer = (el) => !!target && el.getAttribute('aria-controls') === target && !el.matches('[data-mega]');
  const burgers = [...document.querySelectorAll('header [aria-controls]')].filter(opensDrawer).filter(seen).map(name);
  const nav = [...document.querySelectorAll('header nav a[href], header nav button')].filter((el) => !opensDrawer(el)).filter(seen).map(name);
  return { nav: [...new Set(nav)], burgers: [...new Set(burgers)] }; }"""
THEME_SELECTORS = [
    "[data-theme-toggle]",
    "button[aria-label*='다크'], button[aria-label*='테마'], button[aria-label*='라이트'], button[aria-label*='dark' i], button[aria-label*='theme' i]",
]


def one_line(error: object) -> str:
    return " ".join(str(error).split())[:200]


def unverified_all(message: str) -> list:
    return [(UNVERIFIED, key, message, ()) for key in BROWSER_CHECKS]


def launch(playwright, engine: str = DEFAULT_ENGINE):
    """Playwright가 받아 둔 Chromium, 없으면 PC의 Chrome, Edge 순으로 연다. 다른 엔진은 그 엔진만 연다(바꿔 열면 보지 않은 것을 본 것처럼 알린다)."""
    if engine != DEFAULT_ENGINE:
        try:
            return getattr(playwright, engine).launch()
        except Exception as error:
            raise RuntimeError(f"{engine} 을 열지 못했습니다. 설치하려면: python -m playwright install {engine} — {one_line(error)[:80]}") from error
    errors = []
    for channel in (None, "chrome", "msedge"):
        try:
            return playwright.chromium.launch(channel=channel) if channel else playwright.chromium.launch()
        except Exception as error:  # 브라우저마다 실패 이유가 달라 넓게 잡고 다음 것을 시도한다
            errors.append(f"{channel or 'chromium'}: {one_line(error)[:80]}")
    raise RuntimeError("브라우저를 열지 못했습니다 — " + " / ".join(errors))


@contextmanager
def opened(browser, url: str, width: int, errors: list, **options):
    context = browser.new_context(viewport={"width": width, "height": VIEW_HEIGHT}, **options)
    try:
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append((width, f"스크립트 오류: {one_line(error)}")))
        page.on("console", lambda msg: errors.append((width, f"콘솔 오류: {one_line(msg.text)}")) if msg.type == "error" else None)
        page.goto(url, wait_until="load")
        page.wait_for_timeout(SETTLE_MS)
        yield page
    finally:
        context.close()


def waits(page, script: str, timeout: int = WAIT_MS) -> bool:
    from playwright.sync_api import Error as PlaywrightError
    try:
        page.wait_for_function(script, timeout=timeout)
        return True
    except PlaywrightError:
        return False


# ── 항목별 검사: 통과면 None, 실패면 (메시지, 세부 목록) ──

def group_by_width(pairs) -> list:
    """(폭, 글) 목록을 같은 글끼리 묶어 '글 (375·1440px)'로 만든다."""
    widths: dict = {}
    for width, text in pairs:
        widths.setdefault(text, [])
        if width not in widths[text]:
            widths[text].append(width)
    return [f"{text} ({'·'.join(str(w) for w in sorted(ws))}px)" for text, ws in widths.items()]


def long_text(page, measure: str) -> dict:
    """열려 있는 화면의 이름을 긴 글로 바꿔 잰 결과. 이 측정이 죽어도 같은 화면에서 잰 다른 항목은 살린다."""
    try:
        return page.evaluate(f"([words, lines]) => ({LONG_TEXT_JS})({measure}, words, lines)", [WORDS, NAME_LINES])
    except Exception as error:  # 화면 스크립트와 부딪히는 이유는 여러 가지라 넓게 잡고 미검증으로 돌린다
        return {"failed": one_line(error)}


def survey_widths(browser, url: str, errors: list) -> dict:
    results = {}
    for width in OVERFLOW_ONLY_WIDTHS:
        with opened(browser, url, width, errors) as page:
            results[width] = {**page.evaluate(WIDTH_JS), "long": long_text(page, WIDTH_JS)}
    for width in WIDTHS:
        with opened(browser, url, width, errors) as page:
            results[width] = {**page.evaluate(SURVEY_JS), "long": long_text(page, LONG_MEASURE_JS)}
    return results


def judge_overflow(survey: dict):
    """가로 스크롤이 생기는 폭과, 스크롤은 없지만 화면 밖으로 잘린 글·단추를 함께 본다."""
    over = [f"{w}px: scrollWidth {r['scrollWidth']} > innerWidth {r['innerWidth']}" for w, r in survey.items() if r["scrollWidth"] > r["innerWidth"]]
    cut = group_by_width((w, text) for w, r in survey.items() for text in r.get("cut", []))
    if not over and not cut:
        return None
    messages = [f"가로로 넘치는 폭이 {len(over)}개 있습니다."] if over else []
    if cut:
        messages.append(f"화면 밖으로 잘린 글·단추가 {len(cut)}곳 있습니다(main 의 overflow-x: clip 은 스크롤만 없앤다. "
                        "격자 칸은 minmax(0, 1fr), flex 자식은 min-width: 0 으로 줄어들게 합니다).")
    return " ".join(messages), over + cut


def judge_squeezed(survey: dict):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("squeezed", []))
    if not found:
        return None
    return f"좁은 칸에 찌그러져 한두 글자씩 줄이 바뀌는 글이 {len(found)}곳 있습니다(격자 칸 지정이 다른 규칙에 덮였는지 확인).", found


def judge_svg_text(survey: dict):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("svgText", []))
    if not found:
        return None
    return (f"그림이 줄어 {SVG_TEXT_MIN_PX}px보다 작게 그려진 글자가 {len(found)}곳 있습니다(좁은 폭에서 그림 속 글자를 키우거나, 빼고 HTML 글로 옮깁니다).", found)


def judge_legend_grid(survey: dict):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("legends", []))
    if not found:
        return None
    return (f"사파리에서 이름이 선택지 옆 칸으로 들어가는 fieldset 이 {len(found)}곳 있습니다"
            "(legend 에 grid-column: 1 / -1 을 주거나, 격자를 fieldset 안쪽 div 에 겁니다).", found)


def judge_overlap(survey: dict):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("overlaps", []))
    if not found:
        return None
    return f"버튼·링크가 옆 요소와 겹친 곳이 {len(found)}곳 있습니다(막대·상자의 높이나 음수 여백을 확인).", found


def judge_word_break(survey: dict):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("brokenWords", []))
    if not found:
        return None
    return (f"낱말 하나가 두 줄로 끊긴 곳이 {len(found)}곳 있습니다(칸이 낱말보다 좁거나, 가운뎃점·빗금이 줄바꿈 자리가 됐습니다. "
            "짧은 이름표는 white-space: nowrap 으로 묶거나 쉼표로 띄어 씁니다).", found)


def judge_contrast(survey: dict, dark: list):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("faint", [])) + [f"다크: {text}" for text in dark]
    if not found:
        return None
    return f"글자와 바탕의 대비가 모자란 곳이 {len(found)}곳 있습니다(기준 4.5, 큰 글자 3. 회색 면 위의 강조색 글자를 확인).", found


def judge_long(survey: dict):
    failed = next((r["long"]["failed"] for r in survey.values() if "failed" in r.get("long", {})), None)
    found = judge_long_text(group_by_width((w, text) for w, r in survey.items() for text in r.get("long", {}).get("problems", [])))
    if failed and not found:
        raise Unverifiable(f"이름을 긴 글로 바꿔 재지 못했습니다: {failed}")
    return found


def judge_popups(results: dict):
    found = group_by_width((w, text) for w, texts in results.items() for text in texts)
    if not found:
        return None
    return f"꼬리의 펼침 목록이 화면 밖으로 열리는 곳이 {len(found)}곳 있습니다(꼬리에서는 위로 연다).", found


def judge_swiper(survey: dict):
    """슬라이더가 없는 페이지는 통과한다. 규칙은 「슬라이더가 있으면 Swiper」이고, 직접 만든 슬라이더는 정적 검사 swiper-dcl 이 잡는다."""
    idle = group_by_width((w, name) for w, r in survey.items() for name in r.get("idle", []))
    return ("초기화되지 않은 .swiper가 있습니다(Swiper 로드 실패, 해시 오류, 초기화 순서 문제).", idle) if idle else None


def judge_menu_switch(narrow: dict, wide: dict):
    """narrow 는 959, wide 는 960 에서 본 머리: {"nav": 보이는 주메뉴 이름, "burgers": 보이는 사이드메뉴 햄버거 이름}."""
    below, at = MENU_SWITCH - 1, MENU_SWITCH
    problems = []
    if not narrow["burgers"]:
        left = f"가로 메뉴 {', '.join(narrow['nav'])}만 보입니다" if narrow["nav"] else "가로 메뉴도 없습니다"
        problems.append(f"{below}px: 사이드메뉴를 여는 햄버거가 머리에 보이지 않습니다({left})")
    if not wide["nav"]:
        left = "햄버거만 보입니다" if wide["burgers"] else "햄버거도 숨어 메뉴가 없습니다"
        problems.append(f"{at}px: 머리 nav 의 주메뉴(링크·메가메뉴 트리거)가 보이지 않습니다({left})")
    if wide["burgers"]:
        problems.append(f"{at}px: 사이드메뉴 햄버거 {', '.join(wide['burgers'])}가 아직 보입니다"
                        "(전체 카테고리 단추라면 data-mega 를 붙이고 사이드메뉴가 아닌 판을 엽니다)")
    if not problems:
        return None
    if any(not side["nav"] and not side["burgers"] for side in (narrow, wide)):
        return f"가로 메뉴도 햄버거도 보이지 않아 메뉴가 하나도 없는 폭이 있습니다(메뉴 전환 폭은 {at}px).", problems
    return f"머리 메뉴가 {at}px 에서 바뀌지 않습니다({below} 이하 햄버거, {at} 이상 가로 메뉴와 햄버거 숨김).", problems


IMAGE_PROBLEMS = (
    (lambda p: p["broken"], "사진 파일을 불러오지 못했습니다(경로·파일 이름 확인)"),
    (lambda p: not p["sized"], "width·height 속성이 없습니다(사진이 뜰 때 아래 글이 밀립니다)"),
    (lambda p: p["inFirst"] and p["lazy"], "첫 화면에 보이는데 loading=\"lazy\"라 늦게 뜹니다"),
    (lambda p: p["belowFold"] and not p["lazy"], "첫 화면 아래인데 loading=\"lazy\"가 없습니다"),
    (lambda p: p.get("repeat"), "같은 줄(나란한 카드)에 같은 사진이 또 나옵니다(이름·맛이 다르면 사진을 따로 둔다)"),
)


def judge_images(results: dict):
    """results 는 폭마다 사진 목록: {"name", "broken", "sized", "lazy", "inFirst", "belowFold"}."""
    found = group_by_width((w, f"{p['name']}: {text}") for w, photos in results.items()
                           for p in photos for is_problem, text in IMAGE_PROBLEMS if is_problem(p))
    if not found:
        return None
    return f"사진 {len(found)}곳에 문제가 있습니다(깨진 파일, 크기 속성, 지연 로딩. references/photos.md).", found


def check_images(browser, url: str, errors: list):
    results = {}
    for width in (MOBILE, DESKTOP):
        with opened(browser, url, width, errors) as page:
            results[width] = page.evaluate(IMAGES_JS, [PHOTO_PROBE_MS, LAZY_BELOW_SCREENS])
    return judge_images(results)


def check_menu_switch(browser, url: str, errors: list):
    with opened(browser, url, MENU_SWITCH - 1, errors) as page:
        found = page.evaluate(MARK_JS, [HEADER_BURGER_SELECTORS, "data-check-burger", True])
        target = page.evaluate(BURGER_TARGET_JS) if found is not None else None
        narrow = page.evaluate(MENU_SEEN_JS, target)
    with opened(browser, url, MENU_SWITCH, errors) as page:
        wide = page.evaluate(MENU_SEEN_JS, target)
    return judge_menu_switch(narrow, wide)


def scroll_to(page, y: int) -> None:
    """scroll-behavior: smooth인 페이지도 바로 이동하도록 behavior: 'instant'로 스크롤한다."""
    page.evaluate(f"() => window.scrollTo({{ top: {y}, behavior: 'instant' }})")


def check_header(browser, url: str, errors: list):
    with opened(browser, url, DESKTOP, errors) as page:
        scroll_to(page, 0)
        page.wait_for_timeout(SETTLE_MS)
        if page.evaluate(HEADER_SCROLLED_JS):
            return "스크롤 0인데 헤더가 이미 is-scrolled입니다.", []
        scroll_to(page, SCROLL_PROBE_Y)
        if not waits(page, "() => window.scrollY > 40"):
            raise Unverifiable("페이지가 짧거나 창이 스크롤되지 않아 임계값 너머로 스크롤하지 못했습니다.")
        if not waits(page, HEADER_SCROLLED_JS):
            return f"{SCROLL_PROBE_Y}px 스크롤해도 헤더에 is-scrolled가 붙지 않습니다.", []
        scroll_to(page, 0)
        if not waits(page, f"() => !({HEADER_SCROLLED_JS})()"):
            return "맨 위로 돌아와도 is-scrolled가 떨어지지 않습니다.", []
    return None


def check_mega(browser, url: str, errors: list):
    with opened(browser, url, DESKTOP, errors) as page:
        label = page.evaluate(MARK_JS, [MEGA_SELECTORS, "data-check-mega", False])
        if label is None:
            if page.evaluate(LANDING_NAV_JS):
                return None
            return ("1440에서 메가메뉴 트리거(header nav의 [data-mega] 또는 aria-controls 버튼)를 찾지 못했습니다"
                    f"(메뉴가 {LANDING_NAV_MAX}개 이하의 같은 페이지 구역 링크뿐인 한 페이지 랜딩만 메가메뉴 없이 통과합니다).", [])
        reachable = page.evaluate(MEGA_CLOSED_FOCUSABLE_JS)
        if reachable:
            return (f"닫힌 메가메뉴 판의 링크·버튼 {len(reachable)}개가 Tab 포커스와 클릭을 받습니다"
                    "(닫을 때 opacity 와 함께 visibility: hidden 을 둡니다).", reachable)
        page.hover("[data-check-mega]")
        if not waits(page, MEGA_OPEN_JS):
            return f"메인메뉴 '{label}'에 마우스를 올려도 메가메뉴가 열리지 않습니다.", []
    return None


def backdrop_point(box: dict):
    if box["width"] - box["right"] >= 12:
        return (box["right"] + box["width"]) / 2, box["height"] / 2
    if box["left"] >= 12:
        return box["left"] / 2, box["height"] / 2
    return None


def drawer_cycle(page) -> list:
    problems = []
    box = page.evaluate(DIALOG_BOX_JS)
    if box["left"] > 2:
        problems.append(f"dialog가 왼쪽에 붙어 있지 않습니다(left {box['left']:.0f}px).")
    point = backdrop_point(box)
    if point is None:
        problems.append("dialog가 화면 전체를 덮어 딤을 누를 자리가 없습니다.")
    else:
        page.mouse.click(*point)
        if not waits(page, DIALOG_CLOSED_JS):
            problems.append("딤을 눌러도 닫히지 않습니다.")
    if not page.evaluate(DIALOG_OPEN_JS):
        page.click("[data-check-burger]")
        if not waits(page, DIALOG_OPEN_JS):
            return problems + ["닫은 뒤 다시 열리지 않습니다."]
    page.keyboard.press("Escape")
    if not waits(page, DIALOG_CLOSED_JS):
        problems.append("Esc를 눌러도 닫히지 않습니다.")
    return problems


def check_drawer(browser, url: str, errors: list):
    with opened(browser, url, MOBILE, errors) as page:
        label = page.evaluate(MARK_JS, [BURGER_SELECTORS, "data-check-burger", True])
        if label is None:
            return "375에서 햄버거 후보([aria-controls][aria-expanded])를 찾지 못했습니다.", []
        page.click("[data-check-burger]")
        if not waits(page, DIALOG_OPEN_JS):
            return f"햄버거 '{label}'를 눌러도 dialog[open]이 생기지 않습니다.", []
        page.wait_for_timeout(SETTLE_MS)
        problems = drawer_cycle(page)
    return ("사이드메뉴 동작이 규칙과 다릅니다.", problems) if problems else None


def check_reduced(browser, url: str, errors: list):
    with opened(browser, url, DESKTOP, errors, reduced_motion="reduce") as page:
        visible = page.evaluate(PAUSE_BUTTONS_JS)
    return ("prefers-reduced-motion: reduce인데 일시정지/재생 버튼이 보입니다.", visible) if visible else None


def check_dark(browser, url: str, errors: list):
    with opened(browser, url, DESKTOP, errors, color_scheme="light") as page:
        label = page.evaluate(MARK_JS, [THEME_SELECTORS, "data-check-theme", False])
        if label is None:
            return "1440에서 보이는 다크 토글([data-theme-toggle] 또는 aria-label에 다크·테마)을 찾지 못했습니다.", []
        for _ in range(2):
            page.click("[data-check-theme]")
            page.wait_for_timeout(SETTLE_MS)
            if page.evaluate(IS_DARK_JS):
                return None
    return f"토글 '{label}'를 두 번 눌러도 data-theme=\"dark\"가 되지 않습니다.", []


POPUP_SETTLE_MS = 500


def check_popups(browser, url: str, errors: list):
    results = {}
    for width in (MOBILE, DESKTOP):
        with opened(browser, url, width, errors) as page:
            results[width] = page.evaluate(FOOTER_POPUP_JS, POPUP_SETTLE_MS)
    return judge_popups(results)


def dark_contrast(browser, url: str, errors: list) -> list:
    """다크로 연 1440 에서 잰 대비(시안의 머리 스크립트가 prefers-color-scheme 를 따라 다크를 켠다)."""
    with opened(browser, url, DESKTOP, errors, color_scheme="dark") as page:
        return page.evaluate(f"() => {CONTRAST_JS}")


def to_result(key: str, outcome) -> tuple:
    if outcome is None:
        return ()
    message, details = outcome
    return ((BROWSER_CHECKS[key].level, key, message, tuple(details)),)


def guarded(key: str, run) -> tuple:
    try:
        return to_result(key, run())
    except Unverifiable as reason:
        return ((UNVERIFIED, key, str(reason), ()),)
    except Exception as error:  # 한 항목이 죽어도 나머지는 계속하고, 그 항목은 미검증으로 센다
        return ((UNVERIFIED, key, f"검사 도중 멈췄습니다: {one_line(error)}", ()),)


def run_all(browser, url: str) -> list:
    errors: list = []
    found: list = []
    try:
        survey = survey_widths(browser, url, errors)
        found += (to_result("b-overflow", judge_overflow(survey)) + to_result("b-overlap", judge_overlap(survey))
                  + to_result("b-squeezed", judge_squeezed(survey)) + to_result("b-svg-text", judge_svg_text(survey))
                  + to_result("b-legend-grid", judge_legend_grid(survey)) + to_result("b-swiper", judge_swiper(survey))
                  + to_result("b-word-break", judge_word_break(survey))
                  + to_result("b-page-color", judge_page_color(survey[DESKTOP].get("painted"))))
        found += guarded("b-long-text", lambda: judge_long(survey))
        found += guarded("b-contrast", lambda: judge_contrast(survey, dark_contrast(browser, url, errors)))
    except Exception as error:  # 페이지를 열지 못하면 폭별 조사에 기대는 항목이 모두 미검증
        found += [(UNVERIFIED, key, f"페이지를 열지 못했습니다: {one_line(error)}", ())
                  for key in ("b-overflow", "b-overlap", "b-squeezed", "b-svg-text", "b-legend-grid", "b-swiper", "b-word-break", "b-page-color", "b-long-text", "b-contrast")]
    for key, check in (("b-header", check_header), ("b-mega", check_mega), ("b-drawer", check_drawer),
                       ("b-reduced", check_reduced), ("b-dark", check_dark), ("b-popup-offscreen", check_popups),
                       ("b-menu-switch", check_menu_switch), ("b-img", check_images)):
        found += guarded(key, lambda check=check: check(browser, url, errors))
    unique = group_by_width(errors)
    if unique:
        found.append((ERROR, "b-console", f"콘솔·스크립트 오류 {len(unique)}건", tuple(unique)))
    return found


def run_browser_checks(path: Path, engine: str = DEFAULT_ENGINE) -> list:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return unverified_all(f"Playwright가 없어 브라우저 검사를 하지 못했습니다. {INSTALL_HINT}")
    try:
        with sync_playwright() as playwright:
            browser = launch(playwright, engine)
            try:
                return run_all(browser, path.as_uri())
            finally:
                browser.close()
    except Exception as error:  # 브라우저를 열지 못하면 오류가 아니라 미검증으로 센다
        return unverified_all(f"브라우저 검사를 하지 못했습니다: {one_line(error)}")
