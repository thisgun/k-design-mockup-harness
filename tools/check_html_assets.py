"""여러 파일로 나눈 시안의 로컬 CSS·JS를 HTML 안에 끼워 한 글로 만든다.

정밀 모드는 CSS·JS를 assets/에 나눠 둔다. HTML만 읽으면 그 안의 결함을 모두 놓치므로, `<link rel="stylesheet">`와
`<script src>` 자리에 파일 내용을 `<style>`·`<script>`로 넣어 단일 파일과 같은 검사를 받게 한다.
줄 번호는 line_map으로 원래 파일의 줄로 되돌린다. 연결한 로컬 파일이 없으면 글을 바꾸지 않는다.

시안 폴더 안의 파일만 읽는다. `<base href>`와 스크립트 안의 모듈 `import`는 따라가지 않는다(모듈은 file: 주소에서 열리지 않는다).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from dataclasses import replace as replace_fields
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from check_html_css import mask_css

BUNDLED_ATTR = "data-bundled-src"
LATE_ATTR = "data-bundled-late"  # defer·async·module: 첫 화면보다 늦게 실행된다
MOVED_ATTRS = {"rel", "href", "src", "type", "media", "defer", "async"}  # 끼워 넣을 때 따로 옮기는 속성
MAX_ASSET_BYTES = 5_000_000
FORBIDDEN_CHARS = re.compile(r'[\\:*?"<>|\x00-\x1f]')  # 네트워크 공유, 드라이브, 대체 스트림, 제어 문자
DEVICE_NAME = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", re.IGNORECASE)
# 지적의 줄 번호 자리는 맨 앞("3행 …")과 금지 단어의 "(처음 3행)" 두 곳뿐이다
LINE_REF = re.compile(r"(?:^|(?<=\(처음 (?=\d+행\)$)))(\d+)행(?![가-힣])")
CSS_IMPORT = re.compile(r"""@import\s*(?:url\(\s*(?:"([^"]*)"|'([^']*)'|([^)"'\s]+))\s*\)|"([^"]*)"|'([^']*)')""", re.IGNORECASE)


@dataclass(frozen=True)
class Bundle:
    text: str
    line_map: tuple = ()  # 합친 글의 줄마다 (파일 이름 | None=HTML, 그 파일의 줄)
    files: tuple = ()  # (파일 이름, 줄 수)
    missing: tuple = ()  # (HTML 줄, 주소)


@dataclass(frozen=True)
class _Link:
    kind: str  # link, script, inline(<style> 안의 @import)
    url: str
    line: int
    start: int
    raw: str
    attrs: tuple = ()
    late: bool = False
    media: str = ""  # 모든 화면이면 빈 글자
    imports: tuple = ()


class _LinkCollector(HTMLParser):
    """주석과 스크립트 문자열 안의 태그를 빼고, 로컬 CSS·JS를 부르는 태그만 모은다."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list = []
        self._line_starts = [0, *(m.end() for m in re.finditer("\n", text))]
        self._style: _Link | None = None
        self._css: list = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        line, column = self.getpos()
        start = self._line_starts[line - 1] + column
        media = values.get("media", "").strip()
        media = "" if media.lower() in ("all", "screen") else media
        if tag == "style":
            self._style, self._css = _Link("inline", "", line, start, "", media=media), []
            return
        if tag == "link" and "stylesheet" in values.get("rel", "").lower().split():
            url = values.get("href", "")
        elif tag == "script":
            url, media = values.get("src", ""), ""
        else:
            return
        if is_local(url):
            late = bool({"defer", "async"} & values.keys()) or values.get("type", "").lower() == "module"
            self.links.append(_Link(tag, url, line, start, self.get_starttag_text() or "", tuple(values.items()), late, media))

    def handle_data(self, data: str) -> None:
        if self._style:
            self._css.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "style" or not self._style:
            return
        urls = import_urls("".join(self._css))
        if urls:
            self.links.append(replace_fields(self._style, imports=tuple(urls)))
        self._style = None


class _Writer:
    """글을 이어 붙이면서 줄마다 원래 위치를 적는다."""

    def __init__(self) -> None:
        self.parts: list = []
        self.line_map: list = [(None, 1)]

    def add(self, text: str, line: int, label: str | None = None, fresh: bool = False) -> None:
        if fresh:
            self.line_map[-1] = (label, line)
        self.parts.append(text)
        self.line_map += [(label, line + offset) for offset in range(1, text.count("\n") + 1)]


def is_local(url: str) -> bool:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    return bool(parts.path) and not parts.scheme and not parts.netloc


def count_lines(text: str) -> int:
    return text.count("\n") + (0 if text.endswith("\n") or not text else 1)


def resolve(root: Path, folder: Path, url: str) -> Path | None:
    """주소가 가리키는 시안 폴더(root) 안의 경로. 밖이거나 파일 이름으로 쓸 수 없는 주소면 None.

    검사할 HTML은 믿을 수 없는 입력이다. 네트워크 공유(\\\\서버)와 장치 이름(CON)은 파일에 손대기만 해도
    접속하거나 멈추므로, 글자만 보고 먼저 거른다.
    """
    address = unquote(urlsplit(url.strip()).path)
    parts = [part for part in address.split("/") if part not in ("", ".")]
    if FORBIDDEN_CHARS.search(address) or any(DEVICE_NAME.fullmatch(part.split(".")[0].strip()) for part in parts):
        return None
    path = (root if address.startswith("/") else folder).joinpath(*parts)
    if not Path(os.path.normpath(path)).is_relative_to(root):
        return None
    real = path.resolve()  # 폴더 밖을 가리키는 심볼릭 링크도 거른다
    return real if real.is_relative_to(root) else None


def read_asset(path: Path | None) -> str | None:
    try:
        if path is None or not path.is_file() or path.stat().st_size > MAX_ASSET_BYTES:
            return None
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def import_urls(css: str) -> list:
    """주석과 문자열 안의 글자를 뺀 진짜 @import의 주소."""
    readable = mask_css(css, mask_strings=False)
    matches = (CSS_IMPORT.match(readable, found.start()) for found in re.finditer("@import", mask_css(css), re.IGNORECASE))
    urls = (next((group for group in match.groups() if group), "") for match in matches if match)
    return [url for url in urls if is_local(url)]


class _Loader:
    """시안 폴더 안의 파일을 읽는다. 같은 파일은 한 번만 넣는다(지적이 겹치지 않게)."""

    def __init__(self, base: Path) -> None:
        self.root = base.resolve()
        self._seen: set = set()

    def load(self, link: _Link) -> tuple:
        """(파일, 내용) 목록과 읽지 못한 주소 목록."""
        if link.kind == "inline":
            return self._imports(link.imports, self.root, link.media)
        if link.kind == "link":
            return self._css(link.url, self.root, link.media)
        path = resolve(self.root, self.root, link.url)
        text = read_asset(path)
        return ([], [link.url]) if text is None else ([(path, text)], [])

    def _css(self, url: str, folder: Path, media: str) -> tuple:
        """브라우저가 적용하는 순서(@import 먼저)로 돌려준다."""
        path = resolve(self.root, folder, url)
        if (path, media) in self._seen:
            return [], []
        text = read_asset(path)
        if text is None:
            return [], [url]
        self._seen.add((path, media))
        files, missing = self._imports(import_urls(text), path.parent, media)
        return [*files, (path, text)], [name if " → " in name else f"{self.label(path)} → {name}" for name in missing]

    def _imports(self, urls: list, folder: Path, media: str) -> tuple:
        files, missing = [], []
        for url in urls:
            inner_files, inner_missing = self._css(url, folder, media)
            files, missing = files + inner_files, missing + inner_missing
        return files, missing

    def label(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()


def open_tag(link: _Link, label: str, is_own_file: bool) -> str:
    """끼워 넣는 태그. 원래 태그의 주소와 속성은 그 태그가 부른 파일에만 남겨 금지 단어·로컬 주소 검사를 받게 한다."""
    attrs = [(BUNDLED_ATTR, label)]
    if link.kind == "script":
        attrs += [("type", value) for name, value in link.attrs if name == "type" and value]
    if link.late:
        attrs.append((LATE_ATTR, ""))
    if is_own_file and link.kind != "inline":
        attrs += [("data-bundled-url", link.url), *((name, value) for name, value in link.attrs if name not in MOVED_ATTRS)]
    written = " ".join(f'{name}="{escape(" ".join(value.split()))}"' for name, value in attrs)
    media = f"@media {' '.join(link.media.split())} {{" if link.media else ""
    return f"<{'script' if link.kind == 'script' else 'style'} {written}>{media}\n"


def bundle_assets(html: str, base: Path) -> Bundle:
    collector = _LinkCollector(html)
    collector.feed(html)
    collector.close()
    loader, writer, files, missing = _Loader(base), _Writer(), [], []
    cursor, line = 0, 1
    for link in collector.links:
        loaded, lost = loader.load(link)
        missing += [(link.line, name) for name in lost]
        if not loaded:
            continue
        writer.add(html[cursor:link.start], line)
        cursor = link.start + len(link.raw)
        line = link.line + link.raw.count("\n")
        tag = "script" if link.kind == "script" else "style"
        for number, (path, text) in enumerate(loaded, 1):
            label = loader.label(path)
            files.append((label, count_lines(text)))
            writer.add(open_tag(link, label, number == len(loaded)), line)
            body = re.sub(rf"</(?={tag})", r"<\\/", text, flags=re.IGNORECASE)
            writer.add(body if body.endswith("\n") else body + "\n", 1, label, fresh=True)
            writer.add(("}" if link.media else "") + f"</{tag}>", line, fresh=True)
    if not files:
        return Bundle(html, missing=tuple(missing))
    writer.add(html[cursor:], line)
    return Bundle("".join(writer.parts), tuple(writer.line_map), tuple(files), tuple(missing))


def relocate(detail: str, line_map: tuple) -> str:
    """세부 목록의 '합친 글의 N행'을 'HTML의 N행' 또는 '파일 N행'으로 바꾼다. 인용한 글자('3행사')는 건드리지 않는다."""
    def replace(match: re.Match) -> str:
        index = int(match.group(1)) - 1
        if not 0 <= index < len(line_map):
            return match.group(0)
        label, line = line_map[index]
        return f"{label} {line}행" if label else f"{line}행"
    return LINE_REF.sub(replace, detail)
