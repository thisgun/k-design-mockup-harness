"""tools/export_skills.py 시험. 원본은 tmp_path에 만든 합성 하네스를 쓴다.

  python -m pytest tools/tests/test_export_skills.py -p no:cacheprovider
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1]
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import export_skills as ex  # noqa: E402

FRONTMATTER = "---\nname: {name}\ndescription: 원본 머리말 .claude/skills/keep-me 그대로\n---\n"
PORTABLE = ("html-from-prompt", "html-mockup-build", "design-qa", "design-recon")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def make_source(root: Path) -> Path:
    """이식 대상 스킬 4개 + 오케스트레이터 + 제외 대상이 섞인 합성 하네스."""
    skills = root / ".claude" / "skills"
    for name in PORTABLE:
        write(skills / name / "SKILL.md", FRONTMATTER.format(name=name) + f"# {name}\n본문\n")
    write(
        skills / "html-from-prompt" / "SKILL.md",
        FRONTMATTER.format(name="html-from-prompt")
        + "# 진입\n규칙은 `.claude/skills/html-mockup-build/SKILL.md`를 따른다.\n"
        + "검수는 `.claude/skills/design-qa/SKILL.md`.\n",
    )
    write(skills / "design-qa" / "SKILL.md", FRONTMATTER.format(name="design-qa") + "검색 범위: `.claude/`, `README.md`\n")
    write(skills / "mockup-orchestrator" / "SKILL.md", FRONTMATTER.format(name="mockup-orchestrator") + "# 오케스트레이터\n")
    write(root / ".claude" / "agents" / "html-builder.md", "---\nname: html-builder\n---\n제작자\n")
    write(root / "LICENSE", "MIT License\n\nCopyright (c) 하네스\n")
    write(root / "references" / "README.md", "카드 모음\n")
    write(root / "references" / "patterns" / "card.md", "---\n업종: 테스트\n---\n카드\n")
    write(root / "references" / "local.md", "비공개 대응표\n")
    write(root / "references" / "raw" / "own-a" / "notes.md", "원본 분석\n")
    write(root / "tools" / "check_html.py", "# 판정 기준: .claude/skills/html-from-prompt/SKILL.md\nprint('ok')\n")
    write(root / "tools" / "README.md", "근거: `.claude/skills/html-from-prompt/SKILL.md`\n")
    write(root / "tools" / "tests" / "test_x.py", "def test_x():\n    pass\n")
    write(root / "tools" / "__pycache__" / "check_html.cpython-311.pyc", "bytes")
    write(root / "evals" / "prompts.md", "평가 프롬프트\n")
    write(root / "evals" / "results" / "model-P1.html", "<html></html>\n")
    write(root / "evals" / "tests" / "test_run_eval.py", "def test_x():\n    pass\n")
    return root


@pytest.fixture()
def source(tmp_path: Path) -> Path:
    return make_source(tmp_path / "src")


@pytest.fixture()
def target(tmp_path: Path) -> Path:
    return tmp_path / "dst"


def run(source: Path, target: Path, **kwargs: object) -> ex.Report:
    return ex.export(ex.Options(target=target, source=source, **kwargs))


def all_files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


# --- 경로 재작성 ---------------------------------------------------------------

def test_agents_layout_rewrites_skill_paths_in_body(source: Path, target: Path) -> None:
    report = run(source, target)

    text = (target / ".agents/skills/html-from-prompt/SKILL.md").read_text(encoding="utf-8")
    assert "`.agents/skills/html-mockup-build/SKILL.md`" in text
    assert "`.agents/skills/design-qa/SKILL.md`" in text
    assert ".claude/skills/html-mockup-build" not in text
    assert report.rewrites == 3  # html-from-prompt 2곳 + tools/README.md 1곳


def test_frontmatter_is_kept_verbatim(source: Path, target: Path) -> None:
    run(source, target)

    text = (target / ".agents/skills/html-from-prompt/SKILL.md").read_text(encoding="utf-8")
    assert text.startswith(FRONTMATTER.format(name="html-from-prompt"))


def test_supporting_markdown_is_rewritten_but_python_is_not(source: Path, target: Path) -> None:
    run(source, target)

    assert "`.agents/skills/html-from-prompt/SKILL.md`" in (target / "tools/README.md").read_text(encoding="utf-8")
    assert ".claude/skills/" in (target / "tools/check_html.py").read_text(encoding="utf-8")


def test_claude_layout_copies_without_rewriting(source: Path, target: Path) -> None:
    report = run(source, target, layout="claude")

    text = (target / ".claude/skills/html-from-prompt/SKILL.md").read_text(encoding="utf-8")
    assert "`.claude/skills/html-mockup-build/SKILL.md`" in text
    assert not (target / ".agents").exists()
    assert report.rewrites == 0
    assert report.warnings == ()


def test_crlf_line_endings_are_preserved(source: Path, target: Path) -> None:
    path = source / ".claude/skills/design-recon/SKILL.md"
    write(path, "---\r\nname: design-recon\r\n---\r\n`.claude/skills/design-qa/SKILL.md`\r\n")

    run(source, target)

    data = (target / ".agents/skills/design-recon/SKILL.md").read_bytes()
    assert data == b"---\r\nname: design-recon\r\n---\r\n`.agents/skills/design-qa/SKILL.md`\r\n"


# --- 고를 스킬과 제외 규칙 ------------------------------------------------------

def test_only_portable_skills_by_default(source: Path, target: Path) -> None:
    run(source, target)

    names = {p.name for p in (target / ".agents/skills").iterdir()}
    assert names == set(PORTABLE)
    assert not (target / ".claude").exists()


def test_include_orchestrator_adds_it(source: Path, target: Path) -> None:
    run(source, target, include_orchestrator=True)

    assert (target / ".agents/skills/mockup-orchestrator/SKILL.md").is_file()
    assert not (target / ".agents/agents").exists()


def test_claude_layout_with_orchestrator_also_copies_agents(source: Path, target: Path) -> None:
    run(source, target, layout="claude", include_orchestrator=True)

    assert (target / ".claude/skills/mockup-orchestrator/SKILL.md").is_file()
    assert (target / ".claude/agents/html-builder.md").is_file()


def test_exclusion_rules(source: Path, target: Path) -> None:
    run(source, target)

    files = all_files(target)
    assert "references/patterns/card.md" in files
    assert "references/README.md" in files
    assert "tools/check_html.py" in files
    assert "evals/prompts.md" in files
    excluded = ("references/local.md", "references/raw/", "evals/results/", "evals/tests/", "__pycache__", "tools/tests/")
    for part in excluded:
        assert not any(part in f for f in files), part


def test_export_tool_itself_is_not_exported(source: Path, target: Path) -> None:
    write(source / "tools" / "export_skills.py", "# 내보내기\n")
    write(source / "tools" / "EXPORT.md", "`.claude/skills/` 설명\n")

    run(source, target)

    assert not (target / "tools/export_skills.py").exists()
    assert not (target / "tools/EXPORT.md").exists()


# --- 덮어쓰지 않기 ---------------------------------------------------------------

def test_existing_files_are_skipped_without_force(source: Path, target: Path) -> None:
    write(target / "tools/README.md", "내 문서\n")

    report = run(source, target)

    assert (target / "tools/README.md").read_text(encoding="utf-8") == "내 문서\n"
    assert report.skipped == ("tools/README.md",)
    assert report.rewrites == 2  # 건너뛴 파일의 재작성은 세지 않는다


def test_force_overwrites_existing_files(source: Path, target: Path) -> None:
    write(target / "tools/README.md", "내 문서\n")

    report = run(source, target, force=True)

    assert "`.agents/skills/" in (target / "tools/README.md").read_text(encoding="utf-8")
    assert report.skipped == ()
    assert "tools/README.md" in report.copied


# --- 미리보기 ---------------------------------------------------------------------

def test_dry_run_writes_nothing(source: Path, target: Path) -> None:
    report = run(source, target, dry_run=True)

    assert not target.exists()
    assert ".agents/skills/html-from-prompt/SKILL.md" in report.copied
    assert report.rewrites == 3
    assert report.agents_md == "planned"


def test_dry_run_on_existing_target_changes_nothing(source: Path, target: Path) -> None:
    write(target / "keep.txt", "그대로\n")

    run(source, target, dry_run=True)

    assert all_files(target) == {"keep.txt"}


# --- AGENTS.md ---------------------------------------------------------------------

def test_agents_md_created_when_missing(source: Path, target: Path) -> None:
    report = run(source, target)

    text = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert report.agents_md == "created"
    assert "html-from-prompt" in text
    assert ".agents/skills/html-from-prompt/SKILL.md" in text
    assert "references/" in text
    assert "python tools/check_html.py" in text
    assert ".claude/" not in text


def test_agents_md_uses_claude_layout_path(source: Path, target: Path) -> None:
    run(source, target, layout="claude")

    assert ".claude/skills/html-from-prompt/SKILL.md" in (target / "AGENTS.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("force", [False, True])
def test_agents_md_is_never_overwritten(source: Path, target: Path, force: bool) -> None:
    write(target / "AGENTS.md", "내 규칙\n")

    report = run(source, target, force=force)

    assert (target / "AGENTS.md").read_text(encoding="utf-8") == "내 규칙\n"
    assert report.agents_md == "kept"


# --- 남은 .claude/ 참조 경고 ------------------------------------------------------

def test_remaining_claude_refs_are_reported(source: Path, target: Path) -> None:
    report = run(source, target)

    joined = "\n".join(report.warnings)
    assert ".agents/skills/design-qa/SKILL.md:5" in joined
    assert "tools/check_html.py:1" in joined
    assert ".agents/skills/html-from-prompt/SKILL.md:3" in joined  # 머리말은 그대로 두므로 남는다
    assert ".agents/skills/html-from-prompt/SKILL.md:6" not in joined  # 본문은 재작성됨
    assert ".agents/skills/html-from-prompt/SKILL.md:7" not in joined


# --- 명령줄 ---------------------------------------------------------------------------

def cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(TOOLS / "export_skills.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_cli_prints_summary_line_last(source: Path, target: Path) -> None:
    result = cli(str(target), "--source", str(source))

    assert result.returncode == 0, result.stderr
    last = result.stdout.strip().splitlines()[-1]
    assert last.startswith("복사 ")
    assert "건너뜀 0개" in last
    assert "경로 재작성 3곳" in last


def test_cli_dry_run_lists_plan(source: Path, target: Path) -> None:
    result = cli(str(target), "--source", str(source), "--dry-run")

    assert result.returncode == 0, result.stderr
    assert ".agents/skills/html-from-prompt/SKILL.md" in result.stdout
    assert "[미리보기]" in result.stdout
    assert not target.exists()


def test_cli_lists_skipped_files(source: Path, target: Path) -> None:
    write(target / "evals/prompts.md", "내 것\n")

    result = cli(str(target), "--source", str(source))

    assert result.returncode == 0
    assert "evals/prompts.md" in result.stdout
    assert "--force" in result.stdout


def test_cli_error_when_target_is_a_file(source: Path, tmp_path: Path) -> None:
    file_target = tmp_path / "file.txt"
    write(file_target, "x")

    result = cli(str(file_target), "--source", str(source))

    assert result.returncode == 2
    assert len(result.stdout.strip().splitlines()) == 1
    assert "폴더" in result.stdout


def test_cli_error_when_target_is_source(source: Path) -> None:
    result = cli(str(source), "--source", str(source))

    assert result.returncode == 2
    assert len(result.stdout.strip().splitlines()) == 1


def test_cli_error_when_skill_missing(source: Path, target: Path) -> None:
    (source / ".claude/skills/design-recon/SKILL.md").unlink()

    result = cli(str(target), "--source", str(source))

    assert result.returncode == 2
    assert "design-recon" in result.stdout
    assert not target.exists()


# --- 실제 저장소 --------------------------------------------------------------------

def test_real_repo_export_leaves_no_skill_path_in_skills(tmp_path: Path) -> None:
    report = ex.export(ex.Options(target=tmp_path / "out"))

    for name in PORTABLE:
        text = (tmp_path / "out" / ".agents/skills" / name / "SKILL.md").read_text(encoding="utf-8")
        assert ".claude/skills/" not in text, name
    assert report.rewrites >= 1


# --- 라이선스 -----------------------------------------------------------------------

@pytest.mark.parametrize("force", [False, True])
def test_the_harness_license_travels_with_the_files_and_the_projects_own_stays(source: Path, target: Path, force: bool) -> None:
    write(target / "LICENSE", "대상 프로젝트의 라이선스\n")

    run(source, target, force=force)

    assert (target / "HARNESS-LICENSE").read_text(encoding="utf-8").startswith("MIT License")
    assert (target / "LICENSE").read_text(encoding="utf-8") == "대상 프로젝트의 라이선스\n"
    assert "HARNESS-LICENSE" in (target / "AGENTS.md").read_text(encoding="utf-8")


def test_nothing_is_exported_without_a_license_to_send_along(source: Path, target: Path) -> None:
    (source / "LICENSE").unlink()

    with pytest.raises(ex.ExportError, match="라이선스"):
        run(source, target)
    assert not target.exists()


def test_real_repo_export_carries_the_mit_text(tmp_path: Path) -> None:
    ex.export(ex.Options(target=tmp_path / "out"))

    assert "Permission is hereby granted" in (tmp_path / "out" / "HARNESS-LICENSE").read_text(encoding="utf-8")
