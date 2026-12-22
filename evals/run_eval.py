"""평가 시나리오 채점 실행기. 같은 프롬프트로 만든 단일 HTML 결과를 시나리오의 채점 기준으로 채점한다.

  python evals/run_eval.py <시나리오id> <결과.html> [<결과2.html> ...] [--browser] [--json] [--judge-out <경로>]
                           [--judgments <판정.json>]

- 파일 하나가 실행(run) 한 번이다. 채점 기준마다 실행 전체의 통과율을 낸다.
- 채점 기준 종류: tool(tools/check_html.py 판정), regex(정규식), llm(사람·LLM 판정. --judgments로 답을 받으면 합산).
- 종료 코드: 코드 판정 기준(tool, regex)이 하나라도 실패하면 1, 아니면 0, 입력 오류는 2. LLM 판정 실패는 넣지 않는다.
- 마지막 줄: `코드 판정 통과 N/M, LLM 판정 통과 K/L, 판정 필요 R` (모두 기준×실행 쌍의 수).
파이썬 표준 라이브러리만 쓴다(머리말은 직접 파싱한다).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping

EVALS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = EVALS_DIR.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import check_html as ch  # noqa: E402
import check_html_browser as cb  # noqa: E402
import judgments as jd  # noqa: E402

PASS, FAIL, JUDGE = "pass", "fail", "needs_judgment"
STATUS_LABEL = {PASS: "통과", FAIL: "실패", JUDGE: "판정 필요"}
GRADER_TYPES = ("tool", "regex", "llm")
CODE_TYPES = ("tool", "regex")
MATCH_MODES = ("contains", "not_contains")
TARGETS = ("visible_text", "file")
DEFAULT_RUNS = 3
MAX_SHOWN_DETAILS = 8
CONTEXT_CHARS = 18
SCENARIO_ID = re.compile(r"[\w-]+")
NO_BROWSER = "브라우저 검사를 하지 않았습니다(--browser 없음, 또는 채점 기준이 browser: false)."


class EvalInputError(Exception):
    """시나리오·채점 기준·입력 파일이 잘못되어 채점 자체를 못 할 때. 종료 코드 2."""


# ── 머리말 ──

@dataclass(frozen=True)
class FrontMatter:
    meta: Mapping[str, str]
    body: str


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_meta_lines(lines: list[str], source: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    for number, line in enumerate(lines, start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, colon, value = stripped.partition(":")
        key = key.strip()
        if not colon or not key:
            raise EvalInputError(f"{source} {number}행: 머리말 줄은 `key: value` 형식이어야 합니다(지금: {stripped[:40]})")
        if key in meta:
            raise EvalInputError(f"{source} {number}행: 머리말 키 `{key}`가 두 번 나옵니다")
        meta[key] = unquote(value.strip())
    return meta


def parse_front_matter(text: str, source: str) -> FrontMatter:
    """`---` 줄 사이의 `key: value` 줄과 그 뒤의 본문을 나눈다. 값은 문자열 그대로 둔다."""
    lines = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        raise EvalInputError(f"{source}: 첫 줄이 `---`가 아닙니다(머리말이 없습니다)")
    try:
        end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    except StopIteration:
        raise EvalInputError(f"{source}: 머리말을 닫는 `---` 줄이 없습니다") from None
    meta = parse_meta_lines(lines[1:end], source)
    return FrontMatter(MappingProxyType(meta), "\n".join(lines[end + 1:]))


def as_list(value: str) -> tuple[str, ...]:
    inner = value.strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    return tuple(item.strip() for item in inner.split(",") if item.strip())


def as_int(meta: Mapping[str, str], key: str, default: int, minimum: int, source: str) -> int:
    raw = meta.get(key, "").strip()
    if not raw:
        return default
    if not re.fullmatch(r"-?\d+", raw) or int(raw) < minimum:
        raise EvalInputError(f"{source}: `{key}`는 {minimum} 이상의 정수여야 합니다(지금: {raw})")
    return int(raw)


def as_weight(meta: Mapping[str, str], source: str) -> float:
    raw = meta.get("weight", "").strip()
    if not raw:
        return 1
    try:
        weight = float(raw)
    except ValueError:
        weight = -1.0
    if weight <= 0:
        raise EvalInputError(f"{source}: `weight`는 0보다 큰 수여야 합니다(지금: {raw})")
    return int(weight) if weight.is_integer() else weight


def as_bool(meta: Mapping[str, str], key: str, default: bool, source: str) -> bool:
    raw = meta.get(key, "").strip().lower()
    if not raw:
        return default
    if raw not in ("true", "false"):
        raise EvalInputError(f"{source}: `{key}`는 true 또는 false여야 합니다(지금: {raw})")
    return raw == "true"


def choice(meta: Mapping[str, str], key: str, allowed: tuple[str, ...], source: str) -> str:
    value = meta.get(key, "").strip()
    if value not in allowed:
        raise EvalInputError(f"{source}: `{key}`는 {' | '.join(allowed)} 중 하나여야 합니다(지금: {value or '없음'})")
    return value


# ── 화면 글자 ──

INLINE_TAGS = frozenset({
    "a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em", "i", "kbd", "label", "mark", "q",
    "rp", "rt", "ruby", "s", "samp", "small", "span", "strong", "sub", "sup", "time", "u", "var", "wbr",
})
RAW_TAGS = ("script", "style")


class _TextCollector(HTMLParser):
    """화면에 보이는 글자만 모은다. script·style·template 안과 주석은 뺀다. 블록 경계는 줄바꿈으로 둔다."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._raw_depth = 0
        self._template_depth = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in RAW_TAGS:
            self._raw_depth += 1
        elif tag == "template":
            self._template_depth += 1
        if tag not in INLINE_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in RAW_TAGS:
            self._raw_depth = max(0, self._raw_depth - 1)
        elif tag == "template":
            self._template_depth = max(0, self._template_depth - 1)
        if tag not in INLINE_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._raw_depth and not self._template_depth:
            self.parts.append(data)


def visible_text(html: str) -> str:
    collector = _TextCollector()
    collector.feed(html)
    collector.close()
    lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(collector.parts).split("\n"))
    return "\n".join(line for line in lines if line)


# ── 채점 기준 ──

@dataclass(frozen=True)
class ToolSpec:
    max_errors: int
    max_warnings: int
    browser: bool


@dataclass(frozen=True)
class RegexSpec:
    pattern: re.Pattern
    match: str
    target: str


@dataclass(frozen=True)
class Grader:
    id: str
    type: str
    weight: float
    description: str
    body: str
    source: Path
    spec: ToolSpec | RegexSpec | None

    @property
    def is_code(self) -> bool:
        return self.type in CODE_TYPES


def build_spec(kind: str, meta: Mapping[str, str], source: str) -> ToolSpec | RegexSpec | None:
    if kind == "tool":
        return ToolSpec(
            max_errors=as_int(meta, "max_errors", 0, 0, source),
            max_warnings=as_int(meta, "max_warnings", 0, 0, source),
            browser=as_bool(meta, "browser", False, source),
        )
    if kind == "regex":
        raw = meta.get("pattern", "")
        if not raw:
            raise EvalInputError(f"{source}: regex 기준에 `pattern`이 없습니다")
        try:
            pattern = re.compile(raw, re.IGNORECASE)
        except re.error as error:
            raise EvalInputError(f"{source}: `pattern`이 올바른 정규식이 아닙니다({error})") from None
        return RegexSpec(pattern, choice(meta, "match", MATCH_MODES, source), choice(meta, "target", TARGETS, source))
    return None


def read_source(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise EvalInputError(f"{what} 읽기 실패: {path} ({error.__class__.__name__})") from None


def load_grader(path: Path) -> Grader:
    source = str(path)
    doc = parse_front_matter(read_source(path, "채점 기준"), source)
    kind = choice(doc.meta, "type", GRADER_TYPES, source)
    return Grader(
        id=path.stem, type=kind, weight=as_weight(doc.meta, source),
        description=doc.meta.get("description", "").strip(), body=doc.body.strip(),
        source=path, spec=build_spec(kind, doc.meta, source),
    )


def load_graders(directory: Path) -> tuple[Grader, ...]:
    if not directory.is_dir():
        return ()
    return tuple(load_grader(path) for path in sorted(directory.glob("*.md")))


# ── 시나리오 ──

@dataclass(frozen=True)
class Scenario:
    id: str
    description: str
    tags: tuple[str, ...]
    runs: int
    expected_card: str | None
    industry: str
    prompt: str
    meta: Mapping[str, str]
    graders: tuple[Grader, ...]


def available_scenarios(evals_root: Path) -> list[str]:
    folder = evals_root / "scenarios"
    return sorted(path.parent.name for path in folder.glob("*/prompt.md")) if folder.is_dir() else []


def merge_graders(common: tuple[Grader, ...], own: tuple[Grader, ...]) -> tuple[Grader, ...]:
    """시나리오 전용 기준이 같은 id의 공통 기준을 덮어쓴다(공통 순서 유지, 전용만 있는 것은 뒤에)."""
    merged = {grader.id: grader for grader in common}
    merged.update({grader.id: grader for grader in own})
    return tuple(merged.values())


def load_scenario(evals_root: Path, scenario_id: str) -> Scenario:
    known = available_scenarios(evals_root)
    if not SCENARIO_ID.fullmatch(scenario_id or ""):
        raise EvalInputError(f"시나리오 id가 올바르지 않습니다: {scenario_id!r} (있는 것: {', '.join(known) or '없음'})")
    folder = evals_root / "scenarios" / scenario_id
    prompt_path = folder / "prompt.md"
    if not prompt_path.is_file():
        raise EvalInputError(f"시나리오를 찾지 못했습니다: {scenario_id} (있는 것: {', '.join(known) or '없음'})")
    source = str(prompt_path)
    doc = parse_front_matter(read_source(prompt_path, "시나리오"), source)
    card = doc.meta.get("expected_card", "").strip()
    return Scenario(
        id=scenario_id, description=doc.meta.get("description", "").strip(),
        tags=as_list(doc.meta.get("tags", "")), runs=as_int(doc.meta, "runs", DEFAULT_RUNS, 1, source),
        expected_card=None if card.lower() in ("", "none") else card,
        industry=doc.meta.get("industry", "").strip(), prompt=doc.body.strip(), meta=doc.meta,
        graders=merge_graders(load_graders(evals_root / "common-graders"), load_graders(folder / "graders")),
    )


# ── 판정 ──

@dataclass(frozen=True)
class Outcome:
    grader_id: str
    grader_type: str
    status: str
    message: str
    details: tuple[str, ...] = ()


def snippet(text: str, start: int, end: int) -> str:
    before = re.sub(r"\s+", " ", text[max(0, start - CONTEXT_CHARS):start])
    after = re.sub(r"\s+", " ", text[end:end + CONTEXT_CHARS])
    return f"\"{text[start:end]}\": …{before}[{text[start:end]}]{after}…"


def grade_regex(grader: Grader, html: str) -> Outcome:
    spec = grader.spec
    text = visible_text(html) if spec.target == "visible_text" else html
    matches = list(spec.pattern.finditer(text))
    where = "화면 글자" if spec.target == "visible_text" else "파일"
    hits = tuple(snippet(text, m.start(), m.end()) for m in matches)
    if spec.match == "not_contains":
        if not matches:
            return Outcome(grader.id, grader.type, PASS, f"{where}에 해당 표현이 없습니다.")
        return Outcome(grader.id, grader.type, FAIL, f"{where}에 들어가면 안 되는 표현 {len(matches)}곳", hits)
    if matches:
        return Outcome(grader.id, grader.type, PASS, f"{where}에서 찾았습니다({len(matches)}곳).", hits[:1])
    return Outcome(grader.id, grader.type, FAIL, f"{where}에서 찾지 못했습니다: {spec.pattern.pattern[:60]}")


def check_html_findings(path: Path, html: str, browser: bool) -> tuple:
    """tools/check_html.py의 판정을 직접 부른다. browser가 거짓이면 브라우저 항목은 미검증으로 센다."""
    found = list(ch.run_static(ch.parse_document(html, path.parent), None))
    if browser:
        found += [ch.Finding(*result) for result in cb.run_browser_checks(path.resolve())]
    else:
        found += [ch.Finding(ch.UNVERIFIED, key, NO_BROWSER) for key in cb.BROWSER_CHECKS]
    return tuple(found)


def grade_tool(grader: Grader, findings: tuple) -> Outcome:
    spec = grader.spec
    counts = {level: sum(1 for item in findings if item.level == level) for level in (ch.ERROR, ch.WARN, ch.UNVERIFIED)}
    errors, warnings = counts[ch.ERROR], counts[ch.WARN]
    message = (f"오류 {errors}개(허용 {spec.max_errors}), 주의 {warnings}개(허용 {spec.max_warnings}), "
               f"미검증 {counts[ch.UNVERIFIED]}개")
    details = tuple(f"[{item.level}] {item.key}: {item.message}" for item in findings if item.level in (ch.ERROR, ch.WARN))
    passed = errors <= spec.max_errors and warnings <= spec.max_warnings
    return Outcome(grader.id, grader.type, PASS if passed else FAIL, message, details)


def grade(grader: Grader, html: str, findings_for: Callable[[bool], tuple], cli_browser: bool) -> Outcome:
    if grader.type == "regex":
        return grade_regex(grader, html)
    if grader.type == "tool":
        return grade_tool(grader, findings_for(cli_browser and grader.spec.browser))
    return Outcome(grader.id, grader.type, JUDGE, grader.description or "사람·LLM 판정이 필요합니다.")


def apply_verdict(outcome: Outcome, verdict: jd.Verdict | None) -> Outcome:
    """판정 파일에 답이 있는 llm 기준의 "판정 필요"를 통과·실패로 바꾼다."""
    if verdict is None or outcome.status != JUDGE:
        return outcome
    status = PASS if verdict.passed else FAIL
    return Outcome(outcome.grader_id, outcome.grader_type, status, f"판정자: {verdict.reason or '(이유 없음)'}")


Verdicts = Mapping[tuple[int, str], jd.Verdict]
NO_VERDICTS: Verdicts = MappingProxyType({})


@dataclass(frozen=True)
class RunResult:
    index: int
    path: Path
    outcomes: tuple[Outcome, ...]


def evaluate_run(scenario: Scenario, index: int, path: Path, cli_browser: bool,
                 verdicts: Verdicts = NO_VERDICTS) -> RunResult:
    if not path.is_file():
        raise EvalInputError(f"결과 HTML 파일이 없습니다: {path}")
    html = read_source(path, "결과 HTML")
    memo: dict[bool, tuple] = {}

    def findings_for(browser: bool) -> tuple:
        if browser not in memo:
            memo[browser] = check_html_findings(path, html, browser)
        return memo[browser]

    outcomes = tuple(apply_verdict(grade(grader, html, findings_for, cli_browser), verdicts.get((index, grader.id)))
                     for grader in scenario.graders)
    return RunResult(index, path, outcomes)


# ── 집계 ──

@dataclass(frozen=True)
class GraderSummary:
    grader: Grader
    passed: int
    judged: int  # 통과·실패가 정해진 실행 수(코드 판정이거나, llm이면 판정 파일에 답이 있는 실행)
    needs_judgment: int

    @property
    def pass_rate(self) -> float | None:
        return self.passed / self.judged if self.judged else None


@dataclass(frozen=True)
class Counts:
    code_passed: int
    code_total: int
    llm_passed: int
    llm_total: int
    needs_judgment: int


def is_code_outcome(outcome: Outcome) -> bool:
    return outcome.grader_type in CODE_TYPES


@dataclass(frozen=True)
class Report:
    scenario: Scenario
    runs: tuple[RunResult, ...]
    browser: bool
    judgments: Path | None = None

    def outcomes(self) -> list[Outcome]:
        return [outcome for run in self.runs for outcome in run.outcomes]

    def summaries(self) -> tuple[GraderSummary, ...]:
        rows = []
        for grader in self.scenario.graders:
            mine = [o for o in self.outcomes() if o.grader_id == grader.id]
            rows.append(GraderSummary(
                grader, sum(1 for o in mine if o.status == PASS),
                sum(1 for o in mine if o.status in (PASS, FAIL)), sum(1 for o in mine if o.status == JUDGE),
            ))
        return tuple(rows)

    def counts(self) -> Counts:
        decided = [o for o in self.outcomes() if o.status in (PASS, FAIL)]
        code = [o for o in decided if is_code_outcome(o)]
        llm = [o for o in decided if not is_code_outcome(o)]
        return Counts(
            sum(1 for o in code if o.status == PASS), len(code), sum(1 for o in llm if o.status == PASS), len(llm),
            sum(1 for o in self.outcomes() if o.status == JUDGE),
        )

    def weighted_score(self, code_only: bool) -> float | None:
        """판정이 난 기준의 통과율을 weight로 가중 평균한다. 판정 필요만 있는 기준은 빠진다."""
        rows = [row for row in self.summaries()
                if row.pass_rate is not None and (row.grader.is_code or not code_only)]
        return jd.weighted_mean((row.grader.weight, row.pass_rate) for row in rows)

    def weighted_code_score(self) -> float | None:
        return self.weighted_score(code_only=True)

    @property
    def has_failure(self) -> bool:
        return any(o.status == FAIL and is_code_outcome(o) for o in self.outcomes())


def evaluate(scenario: Scenario, files: list[Path], cli_browser: bool,
             verdicts: Verdicts = NO_VERDICTS, judgments: Path | None = None) -> Report:
    runs = tuple(evaluate_run(scenario, index, path, cli_browser, verdicts)
                 for index, path in enumerate(files, start=1))
    return Report(scenario, runs, cli_browser, judgments)


def summary_line(report: Report) -> str:
    c = report.counts()
    return (f"코드 판정 통과 {c.code_passed}/{c.code_total}, LLM 판정 통과 {c.llm_passed}/{c.llm_total}, "
            f"판정 필요 {c.needs_judgment}")


# ── 출력 ──

def percent(rate: float | None) -> str:
    return "-" if rate is None else f"{rate * 100:.0f}%"


def header_lines(report: Report) -> list[str]:
    scenario = report.scenario
    code = sum(1 for g in scenario.graders if g.is_code)
    lines = [
        f"시나리오 {scenario.id}: {scenario.description}",
        f"기대 카드: {scenario.expected_card or '없음'} | 업종: {scenario.industry or '-'} | "
        f"채점 기준 {len(scenario.graders)}개(코드 판정 {code}, LLM 판정 {len(scenario.graders) - code}) | "
        f"브라우저 검사: {'켬' if report.browser else '끔'}",
    ]
    if report.judgments:
        lines.append(f"LLM 판정 파일: {report.judgments}")
    if len(report.runs) != scenario.runs:
        lines.append(f"안내: 이 시나리오는 같은 프롬프트로 {scenario.runs}회 실행을 권장합니다. 받은 파일은 {len(report.runs)}개입니다.")
    return lines


def run_lines(run: RunResult) -> list[str]:
    lines = [f"── 실행 {run.index}: {run.path}"]
    for outcome in run.outcomes:
        lines.append(f"[{STATUS_LABEL[outcome.status]}] {outcome.grader_id}({outcome.grader_type}): {outcome.message}")
        shown = outcome.details if outcome.status == FAIL else ()
        lines += [f"    - {detail}" for detail in shown[:MAX_SHOWN_DETAILS]]
        if len(shown) > MAX_SHOWN_DETAILS:
            lines.append(f"    - … 외 {len(shown) - MAX_SHOWN_DETAILS}곳(--json에 전부 있습니다)")
    return lines


def row_result(row: GraderSummary) -> str:
    parts = [f"{row.passed}/{row.judged} ({percent(row.pass_rate)})"] if row.judged or row.grader.is_code else []
    if row.needs_judgment:
        parts.append(f"판정 필요 {row.needs_judgment}")
    return ", ".join(parts)


def table_lines(report: Report) -> list[str]:
    lines = ["── 채점 기준별 통과율"]
    for row in report.summaries():
        grader = row.grader
        lines.append(f"  {grader.id:<22} {grader.type:<5} 가중치 {grader.weight:g}  {row_result(row)}")
    code_score, score = report.weighted_code_score(), report.weighted_score(code_only=False)
    pending = report.counts().needs_judgment
    lines.append(f"가중 점수(코드 판정 기준만): {percent(code_score) if code_score is not None else '코드 판정 기준 없음'}")
    lines.append(f"가중 점수(전체, 판정이 난 기준): {percent(score) if score is not None else '판정이 난 기준 없음'}"
                 + (f" (판정 필요 {pending}건은 빠짐)" if pending else ""))
    return lines


def render_text(report: Report) -> list[str]:
    lines = header_lines(report)
    for run in report.runs:
        lines += run_lines(run)
    return lines + table_lines(report)


def outcome_json(outcome: Outcome) -> dict:
    return {"grader": outcome.grader_id, "type": outcome.grader_type, "status": outcome.status,
            "message": outcome.message, "details": list(outcome.details)}


def report_json(report: Report) -> dict:
    scenario = report.scenario
    graders = [
        {"id": row.grader.id, "type": row.grader.type, "weight": row.grader.weight,
         "description": row.grader.description, "passed": row.passed, "judged": row.judged,
         "pass_rate": row.pass_rate, "needs_judgment": row.needs_judgment}
        for row in report.summaries()
    ]
    runs = [{"run": run.index, "file": str(run.path), "outcomes": [outcome_json(o) for o in run.outcomes]}
            for run in report.runs]
    return {
        "scenario": scenario.id, "description": scenario.description, "expected_card": scenario.expected_card,
        "industry": scenario.industry, "recommended_runs": scenario.runs, "browser": report.browser,
        "judgments": str(report.judgments) if report.judgments else None,
        "summary": asdict(report.counts()),
        "weighted_code_score": report.weighted_code_score(), "weighted_score": report.weighted_score(code_only=False),
        "graders": graders, "runs": runs,
    }


# ── 판정 요청 ──

def card_line(scenario: Scenario, repo_root: Path) -> str:
    if not scenario.expected_card:
        return (f"- 기대 카드: 없음. `references/industries.md`의 「{scenario.industry or '해당 업종'}」 항목을 "
                "구성 기준으로 본다.")
    relative = f"references/patterns/{scenario.expected_card}.md"
    exists = "" if (repo_root / relative).is_file() else " (이 저장소에서 파일을 찾지 못함)"
    return f"- 기대 카드: `{scenario.expected_card}` (`{relative}`{exists}를 열어 섹션 순서와 값을 확인한다)"


def judge_intro(report: Report, repo_root: Path) -> list[str]:
    scenario = report.scenario
    lines = [
        f"# 판정 요청: {scenario.id}", "",
        "아래 HTML 시안 각각에 대해, 아래 채점 기준 하나하나를 PASS 또는 FAIL로 판정한다.", "",
        "## 시나리오", f"- 설명: {scenario.description}", f"- 업종: {scenario.industry or '-'}",
        card_line(scenario, repo_root), "- 사용자 프롬프트:", "", f"> {scenario.prompt}", "",
        "## 판정할 HTML",
    ]
    lines += [f"{run.index}. `{run.path.resolve()}`" for run in report.runs]
    return lines + [
        "", "각 파일을 브라우저로 열어(1440×900, 375×800) 화면을 보고, 필요하면 소스를 읽는다. "
        "루브릭에 없는 기준으로 감점하지 않는다. 판단할 수 없으면 FAIL로 하고 이유에 적는다.", "",
    ]


def judge_answer_format(report: Report, llm: list[Grader]) -> list[str]:
    first = report.runs[0]
    example = {"scenario": report.scenario.id, "results": [{
        "run": first.index, "file": str(first.path.resolve()), "grader": llm[0].id,
        "verdict": "PASS", "reason": "판정 근거 한두 문장(화면 문구를 그대로 인용)",
    }]}
    return [
        "## 답 형식",
        f"아래 형식의 JSON 하나로만 답한다(앞뒤 설명 없이). `results`는 실행 {len(report.runs)}개 × 기준 {len(llm)}개 = "
        f"{len(report.runs) * len(llm)}개 항목이어야 하고, `verdict`는 \"PASS\" 또는 \"FAIL\"이다.",
        "```json", json.dumps(example, ensure_ascii=False, indent=2), "```",
    ]


def demote_headings(body: str) -> str:
    """루브릭 본문의 제목(#)을 판정 요청의 `### 기준` 아래로 내린다."""
    return re.sub(r"^(#{1,3})(?= )", lambda m: "#" * (len(m.group(1)) + 3), body, flags=re.MULTILINE)


def build_judge_prompt(report: Report, repo_root: Path) -> str:
    llm = [grader for grader in report.scenario.graders if grader.type == "llm"]
    lines = judge_intro(report, repo_root)
    if not llm:
        return "\n".join(lines + ["이 시나리오에는 판정할 llm 기준이 없습니다.", ""])
    lines.append("## 채점 기준")
    for grader in llm:
        lines += ["", f"### {grader.id} — {grader.description}", f"(가중치 {grader.weight:g})", "", demote_headings(grader.body)]
    return "\n".join(lines + [""] + judge_answer_format(report, llm)) + "\n"


def write_judge_prompt(report: Report, path: Path, repo_root: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(build_judge_prompt(report, repo_root), encoding="utf-8")
    except OSError as error:
        raise EvalInputError(f"판정 요청 파일을 쓰지 못했습니다: {path} ({error.__class__.__name__})") from None


# ── 명령줄 ──

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="평가 시나리오 채점(코드 판정 실행 + llm 판정 요청 모으기)")
    parser.add_argument("scenario", help="시나리오 id (evals/scenarios/<id>)")
    parser.add_argument("files", nargs="+", type=Path, help="채점할 결과 HTML. 파일 하나가 실행 한 번이다")
    parser.add_argument("--browser", action="store_true", help="browser: true인 tool 기준에서 브라우저 검사를 켠다")
    parser.add_argument("--json", action="store_true", help="첫 줄에 결과 JSON(한 줄), 마지막 줄에 요약")
    parser.add_argument("--judge-out", type=Path, help="llm 기준의 판정 요청 프롬프트를 쓸 파일")
    parser.add_argument("--judgments", type=Path, help="판정자의 JSON 답(--judge-out의 답 형식). llm 기준 점수에 합친다")
    return parser


def read_verdicts(scenario: Scenario, path: Path | None, files: list[Path]) -> Verdicts:
    if path is None:
        return NO_VERDICTS
    return jd.read_judgments(path, scenario.id, {g.id: g.type for g in scenario.graders}, files)


def main(argv: list[str] | None = None, evals_root: Path | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = evals_root or EVALS_DIR
    try:
        scenario = load_scenario(root, args.scenario)
        verdicts = read_verdicts(scenario, args.judgments, args.files)
        report = evaluate(scenario, args.files, args.browser, verdicts, args.judgments)
        if args.judge_out:
            write_judge_prompt(report, args.judge_out, root.parent)
    except (EvalInputError, jd.JudgmentError) as error:
        print(error)
        print("채점을 하지 못했습니다(종료 코드 2).")
        return 2
    lines = [json.dumps(report_json(report), ensure_ascii=False)] if args.json else render_text(report)
    if args.judge_out:
        lines.append(f"판정 요청을 썼습니다: {args.judge_out}")
    print("\n".join(lines + [summary_line(report)]))
    return 1 if report.has_failure else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
