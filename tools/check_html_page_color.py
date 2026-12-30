"""밝은 화면에서 글이 어떤 색 위에 놓였는지 재고 판정한다(check_html_browser.py 의 b-page-color).

바탕에 색이 돌면 대비 수치가 충분해도 글이 바탕에 섞여 보인다. 바탕의 색 하나만 보지 않고 글자 수로 센다.
연한 회색 바탕에 흰 상자를 놓은 커뮤니티 홈은 글이 대부분 흰 상자 안에 있어 괜찮고, 바탕은 흰데 전체를 덮은 칸이
크림색이면 문제이기 때문이다.
"""
from __future__ import annotations

LIGHT_MEAN = 200   # 세 채널의 평균이 이보다 어두운 바탕(처음부터 어두운 시안, 짙은 구역)은 보지 않는다
WHITE_MIN = 254    # 가장 어두운 채널이 이 값 이상이면 흰색으로 본다
COVERED = 0.6      # 바탕이 흰색이어도 밝은 면에 놓인 글의 이만큼이 색이 도는 한 가지 면에 있으면 그 면이 사실상의 바탕이다
SHOWN = 3

# 글마다 그 글 밑에 칠한 색을 찾아 글자 수를 센다. 반투명한 색은 그 밑의 색과 섞어 화면에 보이는 색으로 읽는다.
# 그림·그라데이션 위의 글은 색을 알 수 없어 뺀다. 다만 페이지 전체의 바탕(html·body·main)이면 그라데이션은 색들의 평균,
# 무늬 그림은 함께 적은 배경색으로 본다. 닫힌 대화상자, 화면 옆으로 치워 둔 메뉴, 읽어 주기만 하는 글은 세지 않는다
PAGE_COLOR_JS = """(() => {
    const canvas = document.createElement('canvas'); canvas.width = 1; canvas.height = 1;
    const paint = canvas.getContext('2d', { willReadFrequently: true });
    const read = (value) => { paint.clearRect(0, 0, 1, 1); paint.fillStyle = value; paint.fillRect(0, 0, 1, 1);
      return [...paint.getImageData(0, 0, 1, 1).data]; };
    const WHITE = [255, 255, 255];
    const solid = (c) => c[3] === 255;
    const stops = (image) => (image.match(/(?:rgba?|hsla?|oklch|oklab|lch|lab|color)\\([^()]*\\)/g) || []).map(read);
    const pageWide = (el, style) => { const colors = stops(style.backgroundImage);
      if (colors.length && colors.every(solid)) return WHITE.map((_, i) => colors.reduce((sum, c) => sum + c[i], 0) / colors.length).concat(255);
      const color = read(style.backgroundColor); return solid(color) ? color : null; };
    const under = (el) => { const layers = []; let base = WHITE;
      for (let n = el; n; n = n.parentElement) { const s = getComputedStyle(n); let c = read(s.backgroundColor);
        if (s.backgroundImage !== 'none') { c = n.matches('html, body, main') ? pageWide(n, s) : null; if (!c) return null; }
        if (solid(c)) { base = c; break; }
        if (c[3]) layers.push(c); }
      return layers.reduceRight((below, c) => below.map((v, i) => v + (c[i] - v) * c[3] / 255), base.slice(0, 3)).map(Math.round); };
    const unseen = (el) => { const r = el.getBoundingClientRect();
      return r.width <= 1 || r.height <= 1 || r.right <= 0 || r.left >= window.innerWidth || getComputedStyle(el).visibility === 'hidden'; };
    const counts = new Map();
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const el = node.parentElement; const count = node.textContent.trim().length;
      if (!count || el.closest('script, style, template, noscript, dialog, svg, .sr-only')) continue;
      if (unseen(el)) continue;
      const color = under(el); if (!color) continue;
      counts.set(color.join(), (counts.get(color.join()) || 0) + count);
    }
    return { page: under(document.body), texts: [...counts].map(([key, count]) => ({ color: key.split(',').map(Number), count })) };
  })()"""


def is_light(color: list) -> bool:
    return sum(color) / 3 >= LIGHT_MEAN


def is_tinted(color: list) -> bool:
    """밝지만 흰색은 아니다."""
    return is_light(color) and min(color) < WHITE_MIN


def hex_of(color: list) -> str:
    return "#" + "".join(f"{channel:02x}" for channel in color)


def judge_page_color(painted: dict | None):
    """painted: {"page": 바탕색(그림이면 None), "texts": [{"color": 색, "count": 글자 수}]}. 통과면 None."""
    texts = (painted or {}).get("texts") or []
    light = sorted((item for item in texts if is_light(item["color"])), key=lambda item: -item["count"])
    if not light or not is_tinted(light[0]["color"]):
        return None
    total = sum(item["count"] for item in texts)
    page = painted.get("page")
    if not (page and is_tinted(page)) and light[0]["count"] / sum(item["count"] for item in light) <= COVERED:
        return None
    shares = [f"{hex_of(item['color'])} 위의 글 {item['count'] / total:.0%}" for item in light[:SHOWN]]
    return (f"밝은 화면의 글이 흰색이 아닌 바탕에 놓여 있습니다(가장 많은 바탕 {hex_of(light[0]['color'])}). 사용자가 바탕색을 직접 정하지 "
            "않았으면 바탕은 #ffffff 로 두고, 색은 사이사이의 옅은 구역과 강조색으로 냅니다.", shares)
