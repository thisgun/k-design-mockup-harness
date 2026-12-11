"""check_html.py --browser 가 쓰는 브라우저 검사. Playwright가 있을 때만 동작한다.

Playwright가 없거나 브라우저를 열지 못하면 모든 항목을 '미검증'으로 돌려주고 오류로 세지 않는다.
각 항목은 따로 실행되어, 한 항목이 도중에 죽으면 그 항목만 '미검증'이 된다.
결과는 (수준, 키, 메시지, 세부 목록) 튜플의 목록이다.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

ERROR, UNVERIFIED = "오류", "미검증"
WIDTHS = (375, 960, 1024, 1100, 1440)
DESKTOP, MOBILE = 1440, 375
VIEW_HEIGHT = 900
SETTLE_MS = 400
WAIT_MS = 2000
SCROLL_PROBE_Y = 600
INSTALL_HINT = "설치하려면: pip install playwright && python -m playwright install chromium"


class Unverifiable(Exception):
    """페이지 탓이 아니라 검사 조건이 안 맞아 판정할 수 없을 때. 오류가 아니라 미검증으로 센다."""


@dataclass(frozen=True)
class BrowserCheck:
    title: str
    basis: str


BROWSER_CHECKS = {
    "b-console": BrowserCheck("콘솔 오류(브라우저)", "C9"),
    "b-overflow": BrowserCheck("가로 넘침 375·960·1024·1100·1440(브라우저)", "C6, html-from-prompt §5 ⑤"),
    "b-overlap": BrowserCheck("버튼·링크가 옆 요소와 겹침 375·960·1024·1100·1440(브라우저)", "C6"),
    "b-squeezed": BrowserCheck("좁은 칸에 찌그러진 글 375·960·1024·1100·1440(브라우저)", "C6"),
    "b-swiper": BrowserCheck(".swiper 초기화(브라우저)", "C11, C5"),
    "b-header": BrowserCheck("스크롤 헤더 is-scrolled 전환(브라우저)", "C3"),
    "b-mega": BrowserCheck("1440 hover 메가메뉴(브라우저)", "C4"),
    "b-drawer": BrowserCheck("375 햄버거 → 왼쪽 dialog, 딤·Esc로 닫힘(브라우저)", "C6"),
    "b-reduced": BrowserCheck("움직임 줄이기에서 일시정지 버튼 숨김(브라우저)", "C12"),
    "b-dark": BrowserCheck("다크 토글 → data-theme=\"dark\"(브라우저)", "C7"),
}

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

# 겹침: 버튼·링크의 상자가, 조상도 자손도 아니고 바탕색이 있는 요소와 가로·세로 모두 8px 이상 겹친 것.
# 둘 다 일반 흐름(공통 조상까지 absolute·fixed·sticky 없음)일 때만 본다. 일반 흐름의 상자는 원래 겹치지 않으므로
# 겹쳤다면 높이를 잘못 준 막대나 음수 여백이 버튼을 덮은 것이다. 배지·떠 있는 버튼처럼 일부러 띄운 요소는 보지 않는다.
# 슬라이더 안(변형·겹쳐 쌓기)과 등장 연출로 옮겨진 상태는 재지 않는다(연출의 이동과 전환을 잠깐 끄고 잰다.
# 전환을 끄지 않으면 이동을 끈 직후에도 요소가 옮겨지는 중이라 옆 요소와 겹친 것으로 재진다).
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
      for (const [el, r] of blocks) {
        if (el === control || el.contains(control) || control.contains(el)) continue;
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

SURVEY_JS = """() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
  squeezed: """ + SQUEEZED_JS + """,
  overlaps: """ + OVERLAP_JS + """,
  swipers: document.querySelectorAll('.swiper').length,
  idle: [...document.querySelectorAll('.swiper')].filter((el) => !el.classList.contains('swiper-initialized'))
    .map((el) => el.dataset.slider || el.className.slice(0, 40)) })"""

HEADER_SCROLLED_JS = """() => { const el = document.querySelector('.is-scrolled'); const h = document.querySelector('header');
  return !!el && !!h && (el === h || el.contains(h) || h.contains(el)); }"""

MARK_JS = """([selectors, mark, preferDialog]) => { """ + VISIBLE_JS + """
  for (const selector of selectors) {
    let found = [...document.querySelectorAll(selector)].filter(vis);
    if (preferDialog) {
      const toDialog = found.filter((el) => { const t = document.getElementById(el.getAttribute('aria-controls')); return t && t.tagName === 'DIALOG'; });
      found = toDialog.length ? toDialog : found;
    }
    if (found.length) { found[0].setAttribute(mark, '1'); return (found[0].getAttribute('aria-label') || found[0].textContent).trim().slice(0, 30); }
  }
  return null; }"""

MEGA_OPEN_JS = """() => { """ + VISIBLE_JS + """
  const t = document.querySelector('[data-check-mega]'); if (!t) return false;
  if (t.getAttribute('aria-expanded') === 'true') return true;
  const h = document.querySelector('header'); if (h && h.classList.contains('is-mega-open')) return true;
  return vis(document.getElementById(t.getAttribute('aria-controls'))); }"""

DIALOG_BOX_JS = """() => { const d = document.querySelector('dialog[open]'); if (!d) return null;
  const r = d.getBoundingClientRect(); return { left: r.left, right: r.right, width: innerWidth, height: innerHeight }; }"""

PAUSE_BUTTONS_JS = """() => { """ + VISIBLE_JS + """
  return [...document.querySelectorAll('button, [role="button"]')]
    .filter((b) => /일시\\s*정지|정지|재생|pause|play/i.test([b.getAttribute('aria-label'), b.title, b.className, b.textContent].join(' ')))
    .filter(vis).map((b) => (b.getAttribute('aria-label') || b.textContent).trim().slice(0, 30)); }"""

IS_DARK_JS = "() => document.documentElement.getAttribute('data-theme') === 'dark'"
DIALOG_OPEN_JS = "() => !!document.querySelector('dialog[open]')"
DIALOG_CLOSED_JS = "() => !document.querySelector('dialog[open]')"

MEGA_SELECTORS = ["header nav [data-mega]", "header [data-mega]", "header nav li > button[aria-controls]", "header nav [aria-haspopup]"]
BURGER_SELECTORS = ["header [aria-controls][aria-expanded]", "[aria-controls][aria-expanded]"]
THEME_SELECTORS = [
    "[data-theme-toggle]",
    "button[aria-label*='다크'], button[aria-label*='테마'], button[aria-label*='라이트'], button[aria-label*='dark' i], button[aria-label*='theme' i]",
]


def one_line(error: object) -> str:
    return " ".join(str(error).split())[:200]


def unverified_all(message: str) -> list:
    return [(UNVERIFIED, key, message, ()) for key in BROWSER_CHECKS]


def launch(playwright):
    """Playwright가 받아 둔 Chromium, 없으면 PC의 Chrome, Edge 순으로 연다."""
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


def survey_widths(browser, url: str, errors: list) -> dict:
    results = {}
    for width in WIDTHS:
        with opened(browser, url, width, errors) as page:
            results[width] = page.evaluate(SURVEY_JS)
    return results


def judge_overflow(survey: dict):
    over = [f"{w}px: scrollWidth {r['scrollWidth']} > innerWidth {r['innerWidth']}" for w, r in survey.items() if r["scrollWidth"] > r["innerWidth"]]
    return (f"가로로 넘치는 폭이 {len(over)}개 있습니다.", over) if over else None


def judge_squeezed(survey: dict):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("squeezed", []))
    if not found:
        return None
    return f"좁은 칸에 찌그러져 한두 글자씩 줄이 바뀌는 글이 {len(found)}곳 있습니다(격자 칸 지정이 다른 규칙에 덮였는지 확인).", found


def judge_overlap(survey: dict):
    found = group_by_width((w, text) for w, r in survey.items() for text in r.get("overlaps", []))
    if not found:
        return None
    return f"버튼·링크가 옆 요소와 겹친 곳이 {len(found)}곳 있습니다(막대·상자의 높이나 음수 여백을 확인).", found


def judge_swiper(survey: dict):
    first = survey[DESKTOP]
    if not first["swipers"]:
        return ".swiper 요소가 하나도 없습니다(슬라이더를 Swiper로 만들지 않았습니다).", []
    idle = group_by_width((w, name) for w, r in survey.items() for name in r["idle"])
    return ("초기화되지 않은 .swiper가 있습니다(Swiper 로드 실패, 해시 오류, 초기화 순서 문제).", idle) if idle else None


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
            return "1440에서 메가메뉴 트리거(header nav의 [data-mega] 또는 aria-controls 버튼)를 찾지 못했습니다.", []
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


def to_result(key: str, outcome) -> tuple:
    if outcome is None:
        return ()
    message, details = outcome
    return ((ERROR, key, message, tuple(details)),)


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
                  + to_result("b-squeezed", judge_squeezed(survey)) + to_result("b-swiper", judge_swiper(survey)))
    except Exception as error:  # 페이지를 열지 못하면 폭별 조사에 기대는 항목이 모두 미검증
        found += [(UNVERIFIED, key, f"페이지를 열지 못했습니다: {one_line(error)}", ())
                  for key in ("b-overflow", "b-overlap", "b-squeezed", "b-swiper")]
    for key, check in (("b-header", check_header), ("b-mega", check_mega), ("b-drawer", check_drawer),
                       ("b-reduced", check_reduced), ("b-dark", check_dark)):
        found += guarded(key, lambda check=check: check(browser, url, errors))
    unique = group_by_width(errors)
    if unique:
        found.append((ERROR, "b-console", f"콘솔·스크립트 오류 {len(unique)}건", tuple(unique)))
    return found


def run_browser_checks(path: Path) -> list:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return unverified_all(f"Playwright가 없어 브라우저 검사를 하지 못했습니다. {INSTALL_HINT}")
    try:
        with sync_playwright() as playwright:
            browser = launch(playwright)
            try:
                return run_all(browser, path.as_uri())
            finally:
                browser.close()
    except Exception as error:  # 브라우저를 열지 못하면 오류가 아니라 미검증으로 센다
        return unverified_all(f"브라우저 검사를 하지 못했습니다: {one_line(error)}")
