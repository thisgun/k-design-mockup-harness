"""판정자(사람·LLM)의 JSON 답을 읽고 검사한다. `run_eval.py --judgments`가 쓴다.

답 형식은 `run_eval.py --judge-out`이 판정 요청에 적는 것과 같다:
  {"scenario": "<id>", "results": [{"run": 1, "file": "...", "grader": "<기준 id>", "verdict": "PASS", "reason": "..."}]}
- `results`(필수), 각 항목의 `run`(1 이상 정수)·`grader`·`verdict`(PASS/FAIL, 대소문자 무시)는 필수다.
- `scenario`, `file`, `reason`은 선택이다. `file`이 있으면 파일 이름(폴더 뺀 것)이 그 실행의 파일 이름과 같아야 한다.
- 답 전체를 ```json … ``` 울타리로 감싼 것도 받는다(판정용 LLM이 자주 그렇게 답한다).
파이썬 표준 라이브러리만 쓴다. 오류는 모두 한 줄 한국어 메시지의 JudgmentError다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import MappingProxyType
from typing import Iterable, Mapping, Sequence

VERDICTS = {"PASS": True, "FAIL": False}
FENCE = re.compile(r"\A```[\w-]*[ \t]*\n(.*)\n```[ \t]*\Z", re.DOTALL)


class JudgmentError(Exception):
    """판정 파일을 읽을 수 없거나 형식·내용이 맞지 않을 때. 실행기는 종료 코드 2로 끝낸다."""


@dataclass(frozen=True)
class Verdict:
    run: int
    grader: str
    passed: bool
    reason: str
    file: str | None


@dataclass(frozen=True)
class VerdictSet:
    scenario: str | None
    items: tuple[Verdict, ...]


# ── 형식 ──

def strip_fence(text: str) -> str:
    stripped = text.strip()
    match = FENCE.match(stripped)
    return match.group(1) if match else stripped


def optional_str(item: Mapping, key: str, where: str) -> str | None:
    value = item.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise JudgmentError(f"{where}의 `{key}`는 문자열이어야 합니다(지금: {json.dumps(value, ensure_ascii=False)})")
    return value


def parse_item(item: object, where: str) -> Verdict:
    if not isinstance(item, dict):
        raise JudgmentError(f"{where}은 객체({{...}})여야 합니다")
    run = item.get("run")
    if not isinstance(run, int) or isinstance(run, bool) or run < 1:
        raise JudgmentError(f"{where}의 `run`은 1 이상의 정수여야 합니다(지금: {json.dumps(run, ensure_ascii=False)})")
    grader = optional_str(item, "grader", where)
    if not grader or not grader.strip():
        raise JudgmentError(f"{where}에 기준 id(`grader`)가 없습니다")
    raw = item.get("verdict")
    verdict = raw.strip().upper() if isinstance(raw, str) else None
    if verdict not in VERDICTS:
        raise JudgmentError(f"{where}의 `verdict`는 PASS 또는 FAIL이어야 합니다(지금: {json.dumps(raw, ensure_ascii=False)})")
    reason = optional_str(item, "reason", where) or ""
    return Verdict(run, grader.strip(), VERDICTS[verdict], reason.strip(), optional_str(item, "file", where))


def parse_verdicts(text: str, source: str) -> VerdictSet:
    """판정 JSON 글자를 읽는다. 내용 검사(기준 id, 실행 번호)는 check_verdicts가 한다."""
    try:
        payload = json.loads(strip_fence(text.lstrip("﻿")))
    except json.JSONDecodeError as error:
        raise JudgmentError(f"{source}: 올바른 JSON이 아닙니다({error.lineno}행 {error.colno}열 근처). "
                            "앞뒤 설명 없이 JSON 하나만 있어야 합니다") from None
    if not isinstance(payload, dict):
        raise JudgmentError(f"{source}: 맨 바깥은 {{\"results\": [...]}} 형태의 객체여야 합니다")
    results = payload.get("results")
    if not isinstance(results, list):
        raise JudgmentError(f"{source}: `results` 목록이 없습니다")
    scenario = optional_str(payload, "scenario", source)
    items = tuple(parse_item(item, f"{source}: results[{index}]") for index, item in enumerate(results))
    return VerdictSet(scenario, items)


def load_verdicts(path: Path) -> VerdictSet:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise JudgmentError(f"판정 파일 읽기 실패: {path} ({error.__class__.__name__})") from None
    return parse_verdicts(text, str(path))


# ── 내용 ──

def file_name(path: str) -> str:
    """윈도·유닉스 경로 모두에서 파일 이름만 뽑는다(판정은 다른 컴퓨터에서 했을 수 있다)."""
    return PurePosixPath(PureWindowsPath(path).as_posix()).name


def check_item(verdict: Verdict, grader_types: Mapping[str, str], run_files: Sequence[Path], where: str) -> None:
    kind = grader_types.get(verdict.grader)
    if kind is None:
        known = ", ".join(gid for gid, gtype in grader_types.items() if gtype == "llm") or "없음"
        raise JudgmentError(f"{where}: 이 시나리오에 없는 기준 id `{verdict.grader}`입니다(llm 기준: {known})")
    if kind != "llm":
        raise JudgmentError(f"{where}: `{verdict.grader}`는 코드 판정({kind}) 기준이라 판정 파일로 바꿀 수 없습니다")
    if verdict.run > len(run_files):
        raise JudgmentError(f"{where}: 실행 번호 {verdict.run}이 받은 결과 파일 {len(run_files)}개를 넘습니다")
    expected = run_files[verdict.run - 1].name
    if verdict.file is not None and file_name(verdict.file) != expected:
        raise JudgmentError(f"{where}: 실행 {verdict.run}의 파일이 {file_name(verdict.file)}로 적혀 있지만 "
                            f"받은 파일은 {expected}입니다(파일 순서를 판정 요청 때와 같게 주세요)")


def check_verdicts(
    verdicts: VerdictSet, scenario_id: str, grader_types: Mapping[str, str], run_files: Sequence[Path], source: str,
) -> Mapping[tuple[int, str], Verdict]:
    """시나리오·기준·실행과 맞춰 보고 (실행 번호, 기준 id) → 판정 사전을 돌려준다."""
    if verdicts.scenario is not None and verdicts.scenario != scenario_id:
        raise JudgmentError(f"{source}: 판정 파일의 시나리오 `{verdicts.scenario}`가 채점할 시나리오 `{scenario_id}`와 다릅니다")
    table: dict[tuple[int, str], Verdict] = {}
    for index, verdict in enumerate(verdicts.items):
        where = f"{source}: results[{index}]"
        check_item(verdict, grader_types, run_files, where)
        key = (verdict.run, verdict.grader)
        if key in table:
            raise JudgmentError(f"{where}: 실행 {verdict.run}의 `{verdict.grader}` 판정이 두 번 나옵니다")
        table[key] = verdict
    return MappingProxyType(table)


def read_judgments(
    path: Path, scenario_id: str, grader_types: Mapping[str, str], run_files: Sequence[Path],
) -> Mapping[tuple[int, str], Verdict]:
    return check_verdicts(load_verdicts(path), scenario_id, grader_types, run_files, str(path))


# ── 점수 ──

def weighted_mean(rows: Iterable[tuple[float, float]]) -> float | None:
    """(가중치, 통과율) 쌍의 가중 평균. 쌍이 없으면 None."""
    pairs = list(rows)
    total = sum(weight for weight, _ in pairs)
    return sum(weight * rate for weight, rate in pairs) / total if total else None
