"""하네스 스킬을 다른 코딩 에이전트 도구의 스킬 폴더 규칙으로 내보낸다.

  python tools/export_skills.py <대상 폴더> [--layout agents|claude] [--dry-run] [--force]
                                [--include-orchestrator]

스킬 본문은 `.claude/skills/...` 경로로 서로를 가리키므로 그대로 복사하면 경로가 깨진다.
이 도구는 이식 가능한 스킬을 대상 레이아웃으로 복사하면서 본문(머리말 제외)의 스킬 경로를 바꿔 쓰고,
스킬이 의존하는 references/, tools/, evals/를 대상 루트에 복사한다. 자세한 안내: tools/EXPORT.md
"""
from __future__ import annotations

import argparse
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_SKILLS = ".claude/skills/"
PORTABLE_SKILLS = ("html-from-prompt", "html-mockup-build", "design-qa", "design-recon")
CLAUDE_ONLY_SKILL = "mockup-orchestrator"
LAYOUT_SKILL_DIRS = {"agents": ".agents/skills/", "claude": ".claude/skills/"}

# 지원 폴더별 맨 위 단계에서 빼는 이름. 어느 깊이든 빼는 이름은 ALWAYS_EXCLUDED.
# 하네스의 라이선스 글. MIT 는 복사본에 이 글을 함께 두라고 한다. 대상 프로젝트의 LICENSE 와 섞이지 않게 다른 이름으로 둔다
LICENSE_SOURCE = "LICENSE"
LICENSE_TARGET = "HARNESS-LICENSE"
SUPPORT_DIRS = {
    "references": frozenset({"raw", "local.md"}),
    "tools": frozenset({"__pycache__", "tests", "export_skills.py", "EXPORT.md"}),
    "evals": frozenset({"results", "tests", "__pycache__"}),
}
ALWAYS_EXCLUDED = frozenset({"__pycache__", ".pytest_cache", ".DS_Store"})
EXCLUDED_SUFFIXES = (".pyc",)
REWRITE_SUFFIXES = (".md",)
SCAN_SUFFIXES = (".md", ".py", ".txt", ".json")
CLAUDE_MARK = ".claude/"
SNIPPET_WIDTH = 90


class ExportError(Exception):
    """내보내기를 시작할 수 없을 때. 메시지는 한 줄 한국어."""


@dataclass(frozen=True)
class Options:
    target: Path
    source: Path = REPO_ROOT
    layout: str = "agents"
    dry_run: bool = False
    force: bool = False
    include_orchestrator: bool = False


@dataclass(frozen=True)
class Action:
    src: Path
    rel: str  # 대상 루트 기준 경로(슬래시)
    exists: bool


@dataclass(frozen=True)
class Prepared:
    action: Action
    data: bytes
    rewrites: int


@dataclass(frozen=True)
class Report:
    copied: tuple[str, ...]
    skipped: tuple[str, ...]
    rewrites: int
    warnings: tuple[str, ...]
    agents_md: str  # created | kept | planned
    dry_run: bool


# --- 본문 재작성 ---------------------------------------------------------------------

def split_frontmatter(text: str) -> tuple[str, str]:
    """`---`로 시작하는 머리말과 본문을 나눈다. 머리말이 없으면 ('', text)."""
    first_break = text.find("\n")
    if first_break < 0 or text[:first_break].rstrip("\r") != "---":
        return "", text
    pos = first_break + 1
    while pos < len(text):
        line_end = text.find("\n", pos)
        end = len(text) if line_end < 0 else line_end + 1
        if text[pos:end].rstrip("\r\n") == "---":
            return text[:end], text[end:]
        pos = end
    return "", text


def rewrite_skill_paths(text: str, skills_dir: str) -> tuple[str, int]:
    """머리말은 그대로 두고 본문의 `.claude/skills/`를 대상 스킬 경로로 바꾼다."""
    head, body = split_frontmatter(text)
    if skills_dir == SOURCE_SKILLS:
        return text, 0
    count = body.count(SOURCE_SKILLS)
    return head + body.replace(SOURCE_SKILLS, skills_dir), count


def find_claude_refs(rel: str, text: str) -> list[str]:
    """`.claude/`가 남은 줄을 `경로:줄: 내용` 형식으로 돌려준다."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        if CLAUDE_MARK in line:
            snippet = line.strip()
            if len(snippet) > SNIPPET_WIDTH:
                start = max(0, snippet.find(CLAUDE_MARK) - SNIPPET_WIDTH // 3)
                snippet = "…" + snippet[start:start + SNIPPET_WIDTH] + "…"
            found.append(f"{rel}:{number}: {snippet}")
    return found


# --- 계획 ---------------------------------------------------------------------------

def is_excluded(parts: tuple[str, ...], top_excluded: frozenset[str]) -> bool:
    if parts and parts[0] in top_excluded:
        return True
    if any(part in ALWAYS_EXCLUDED for part in parts):
        return True
    return parts[-1].endswith(EXCLUDED_SUFFIXES)


def walk_files(root: Path, top_excluded: frozenset[str] = frozenset()) -> list[tuple[Path, str]]:
    """root 아래 파일을 (절대 경로, root 기준 상대 경로)로 정렬해 돌려준다."""
    files = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if path.is_file() and not is_excluded(parts, top_excluded):
            files.append((path, "/".join(parts)))
    return files


def selected_skills(options: Options) -> tuple[str, ...]:
    extra = (CLAUDE_ONLY_SKILL,) if options.include_orchestrator else ()
    return PORTABLE_SKILLS + extra


def plan(options: Options) -> list[Action]:
    skills_dir = LAYOUT_SKILL_DIRS[options.layout]
    pairs: list[tuple[Path, str]] = []
    for name in selected_skills(options):
        for path, rel in walk_files(options.source / SOURCE_SKILLS / name):
            pairs.append((path, f"{skills_dir}{name}/{rel}"))
    if options.layout == "claude" and options.include_orchestrator:
        for path, rel in walk_files(options.source / ".claude" / "agents"):
            pairs.append((path, f".claude/agents/{rel}"))
    pairs.append((options.source / LICENSE_SOURCE, LICENSE_TARGET))
    for folder, top_excluded in SUPPORT_DIRS.items():
        root = options.source / folder
        if root.is_dir():
            pairs.extend((path, f"{folder}/{rel}") for path, rel in walk_files(root, top_excluded))
    return [Action(src, rel, (options.target / rel).exists()) for src, rel in pairs]


def validate(options: Options) -> None:
    if options.layout not in LAYOUT_SKILL_DIRS:
        raise ExportError(f"레이아웃은 agents 또는 claude만 됩니다: {options.layout}")
    target = options.target.resolve()
    if target.exists() and not target.is_dir():
        raise ExportError(f"대상이 폴더가 아닙니다: {options.target}")
    if target == options.source.resolve():
        raise ExportError(f"대상 폴더가 원본 하네스와 같습니다: {options.target}")
    for name in selected_skills(options):
        if not (options.source / SOURCE_SKILLS / name / "SKILL.md").is_file():
            raise ExportError(f"원본에 스킬이 없습니다: {name} (찾은 곳: {SOURCE_SKILLS}{name}/SKILL.md)")
    if not (options.source / LICENSE_SOURCE).is_file():
        raise ExportError(f"원본에 라이선스 글이 없습니다: {LICENSE_SOURCE}")


# --- 실행 ---------------------------------------------------------------------------

def read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise ExportError(f"원본 읽기 실패: {path} ({error.__class__.__name__})") from error


def prepare(action: Action, skills_dir: str) -> Prepared:
    data = read_bytes(action.src)
    if not action.rel.endswith(REWRITE_SUFFIXES):
        return Prepared(action, data, 0)
    text, count = rewrite_skill_paths(data.decode("utf-8"), skills_dir)
    return Prepared(action, text.encode("utf-8"), count)


def write_file(dest: Path, src: Path, data: bytes, rewrites: int) -> None:
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if rewrites:
            dest.write_bytes(data)
        else:
            shutil.copy2(src, dest)
    except OSError as error:
        raise ExportError(f"파일 쓰기 실패: {dest} ({error.__class__.__name__})") from error


def scan_warnings(items: list[Prepared]) -> list[str]:
    warnings = []
    for item in items:
        if item.action.rel.endswith(SCAN_SUFFIXES):
            warnings.extend(find_claude_refs(item.action.rel, item.data.decode("utf-8", errors="replace")))
    return warnings


def agents_md_text(skills_dir: str) -> str:
    entry = f"{skills_dir}html-from-prompt/SKILL.md"
    return "\n".join([
        "# 에이전트 안내",
        "",
        f"- 웹사이트 HTML 디자인 시안 요청은 `html-from-prompt` 스킬(`{entry}`)을 읽고 그대로 따른다.",
        f"- 스킬 폴더: `{skills_dir}` (`html-from-prompt`, `html-mockup-build`, `design-qa`, `design-recon`).",
        "- 참고 문서: `references/patterns/`(패턴 카드), `references/industries.md`, "
        "`references/principles.md`, `references/writing.md`.",
        "- 평가 프롬프트: `evals/prompts.md`.",
        f"- 복사해 온 하네스 파일의 라이선스: `{LICENSE_TARGET}`(MIT). 지우지 않는다.",
        "- 결과 검사: `python tools/check_html.py <파일.html> --browser` "
        "(오류 0개까지 고친다. `--browser`는 Playwright가 있어야 한다. 자세한 내용은 `tools/README.md`).",
        "",
    ])


def handle_agents_md(options: Options) -> str:
    path = options.target / "AGENTS.md"
    if path.exists():
        return "kept"
    if options.dry_run:
        return "planned"
    try:
        path.write_text(agents_md_text(LAYOUT_SKILL_DIRS[options.layout]), encoding="utf-8", newline="\n")
    except OSError as error:
        raise ExportError(f"AGENTS.md 쓰기 실패: {path} ({error.__class__.__name__})") from error
    return "created"


def export(options: Options) -> Report:
    validate(options)
    skills_dir = LAYOUT_SKILL_DIRS[options.layout]
    actions = plan(options)
    to_write = [prepare(a, skills_dir) for a in actions if options.force or not a.exists]
    skipped = tuple(a.rel for a in actions if a.exists and not options.force)
    if not options.dry_run:
        for item in to_write:
            write_file(options.target / item.action.rel, item.action.src, item.data, item.rewrites)
    warnings = scan_warnings(to_write) if options.layout == "agents" else []
    return Report(
        copied=tuple(item.action.rel for item in to_write),
        skipped=skipped,
        rewrites=sum(item.rewrites for item in to_write),
        warnings=tuple(warnings),
        agents_md=handle_agents_md(options),
        dry_run=options.dry_run,
    )


# --- 명령줄 -------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="하네스 스킬을 다른 에이전트 도구의 스킬 폴더 규칙으로 내보낸다")
    parser.add_argument("target", type=Path, help="내보낼 대상 프로젝트 폴더")
    parser.add_argument("--layout", choices=sorted(LAYOUT_SKILL_DIRS), default="agents",
                        help="agents: <대상>/.agents/skills/ (기본), claude: <대상>/.claude/skills/")
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 할 일만 출력한다")
    parser.add_argument("--force", action="store_true", help="대상에 이미 있는 파일을 덮어쓴다(AGENTS.md 제외)")
    parser.add_argument("--include-orchestrator", action="store_true",
                        help="Claude Code 전용 mockup-orchestrator도 내보낸다")
    parser.add_argument("--source", type=Path, default=REPO_ROOT, help=argparse.SUPPRESS)
    return parser


def print_report(report: Report, options: Options) -> None:
    if report.dry_run:
        print("[미리보기] 파일을 쓰지 않습니다. 할 일:")
        for rel in report.copied:
            print(f"  쓰기  {rel}")
    if report.skipped:
        print(f"이미 있어 건너뛴 파일 {len(report.skipped)}개(--force로 덮어쓰기):")
        for rel in report.skipped:
            print(f"  건너뜀  {rel}")
    if report.warnings:
        print(f"[경고] 재작성 뒤에도 `{CLAUDE_MARK}` 참조가 남았습니다(Claude 전용 문서·폴더를 가리키는 곳):")
        for line in report.warnings:
            print(f"  {line}")
    if options.include_orchestrator and options.layout == "agents":
        print(f"[안내] {CLAUDE_ONLY_SKILL}는 서브에이전트와 SendMessage가 있는 도구에서만 동작합니다.")
    notes = {
        "created": "AGENTS.md를 만들었습니다.",
        "planned": "AGENTS.md를 만들 예정입니다.",
        "kept": "AGENTS.md가 이미 있어 그대로 둡니다. html-from-prompt 스킬 경로를 직접 추가하세요.",
    }
    print(notes[report.agents_md])
    prefix = "[미리보기] " if report.dry_run else ""
    print(f"{prefix}복사 {len(report.copied)}개, 건너뜀 {len(report.skipped)}개, "
          f"경로 재작성 {report.rewrites}곳, 경고 {len(report.warnings)}줄 (대상: {options.target})")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = Options(
        target=args.target,
        source=args.source,
        layout=args.layout,
        dry_run=args.dry_run,
        force=args.force,
        include_orchestrator=args.include_orchestrator,
    )
    try:
        report = export(options)
    except ExportError as error:
        print(error)
        return 2
    print_report(report, options)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
