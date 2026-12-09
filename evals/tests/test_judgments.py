"""evals/judgments.py와 run_eval.py --judgments 시험. 판정 JSON은 tmp_path에 합성한다.

  python -m pytest evals/tests -p no:cacheprovider -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent))
sys.path.insert(0, str(TESTS))

import judgments as jd  # noqa: E402
from test_run_eval import LLM, REGEX_NOT, good_html, make_evals, run_cli, with_main_text, write  # noqa: E402

LLM_HEAVY = LLM.replace("type: llm", "type: llm\nweight: 3")
DEFAULT_GRADERS = {"no-word.md": REGEX_NOT, "judge.md": LLM, "look.md": LLM}


def answer(items: list, scenario: str | None = "s1") -> str:
    """(run, grader, verdict) 목록으로 판정 요청의 답 형식 JSON을 만든다."""
    results = [{"run": run, "grader": grader, "verdict": verdict, "reason": f"{grader} 실행{run} 근거"}
               for run, grader, verdict in items]
    payload: dict = {"results": results}
    if scenario is not None:
        payload["scenario"] = scenario
    return json.dumps(payload, ensure_ascii=False, indent=2)


def setup_case(tmp_path: Path, graders: dict | None = None, runs: int = 1, html: str | None = None) -> tuple:
    root = make_evals(tmp_path / "evals", graders or DEFAULT_GRADERS)
    files = [str(write(tmp_path / f"run{n}.html", html or good_html())) for n in range(1, runs + 1)]
    return root, files


def judge_file(tmp_path: Path, text: str) -> str:
    return str(write(tmp_path / "answer.json", text))


# ── 판정 JSON 읽기 ──

class TestParse:
    def test_reads_results(self):
        verdicts = jd.parse_verdicts(answer([(1, "judge", "PASS"), (2, "look", "FAIL")]), "a.json")
        assert verdicts.scenario == "s1"
        assert verdicts.items == (
            jd.Verdict(run=1, grader="judge", passed=True, reason="judge 실행1 근거", file=None),
            jd.Verdict(run=2, grader="look", passed=False, reason="look 실행2 근거", file=None),
        )

    def test_verdict_ignores_case_and_spaces(self):
        text = json.dumps({"results": [{"run": 1, "grader": "judge", "verdict": " pass "}]})
        verdict = jd.parse_verdicts(text, "a.json").items[0]
        assert verdict.passed is True
        assert verdict.reason == ""

    def test_accepts_code_fence_around_json(self):
        text = "```json\n" + answer([(1, "judge", "FAIL")]) + "\n```\n"
        assert jd.parse_verdicts(text, "a.json").items[0].passed is False

    def test_invalid_json(self):
        with pytest.raises(jd.JudgmentError, match="JSON"):
            jd.parse_verdicts('{"results": [', "a.json")

    @pytest.mark.parametrize("text", [
        "[]",
        "{}",
        '{"results": {}}',
        '{"results": ["PASS"]}',
        '{"results": [{"run": 1, "verdict": "PASS"}]}',
        '{"results": [{"run": "1", "grader": "judge", "verdict": "PASS"}]}',
        '{"results": [{"run": 0, "grader": "judge", "verdict": "PASS"}]}',
        '{"results": [{"run": true, "grader": "judge", "verdict": "PASS"}]}',
        '{"results": [{"run": 1, "grader": "judge", "verdict": "MAYBE"}]}',
        '{"results": [{"run": 1, "grader": "judge", "verdict": "PASS", "reason": 3}]}',
        '{"scenario": 3, "results": []}',
    ])
    def test_rejects_bad_format_with_one_line(self, text):
        with pytest.raises(jd.JudgmentError) as error:
            jd.parse_verdicts(text, "a.json")
        assert "\n" not in str(error.value)
        assert "a.json" in str(error.value)


# ── 명령줄 합산 ──

class TestJudgmentsCli:
    def test_full_merge(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        path = judge_file(tmp_path, answer([(1, "judge", "PASS"), (1, "look", "FAIL")]))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 0  # LLM 판정 실패는 종료 코드에 넣지 않는다(코드 판정만 게이트)
        assert any(line.startswith("[통과] judge(llm)") and "judge 실행1 근거" in line for line in lines)
        assert any(line.startswith("[실패] look(llm)") and "look 실행1 근거" in line for line in lines)
        assert not any(line.startswith("[판정 필요]") for line in lines)
        assert lines[-1] == "코드 판정 통과 1/1, LLM 판정 통과 1/2, 판정 필요 0"

    def test_partial_judgments_keep_needs_judgment(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        path = judge_file(tmp_path, answer([(1, "judge", "PASS")]))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 0
        assert any(line.startswith("[판정 필요] look(llm)") for line in lines)
        assert any("look" in line and "판정 필요 1" in line and "가중치" in line for line in lines)
        assert lines[-1] == "코드 판정 통과 1/1, LLM 판정 통과 1/1, 판정 필요 1"

    def test_unknown_grader_id_exit_two(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        path = judge_file(tmp_path, answer([(1, "없는-기준", "PASS")]))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 2
        assert len(lines) == 2 and "없는-기준" in lines[0]
        assert "종료 코드 2" in lines[1]

    def test_code_grader_id_is_rejected(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        path = judge_file(tmp_path, answer([(1, "no-word", "PASS")]))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 2
        assert "no-word" in lines[0] and "코드 판정" in lines[0]

    def test_invalid_json_exit_two(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        path = judge_file(tmp_path, '{"results": [{"run": 1,')
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 2
        assert len(lines) == 2 and "JSON" in lines[0]

    def test_missing_judgments_file_exit_two(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        code, _ = run_cli(capsys, ["s1", *files, "--judgments", str(tmp_path / "없음.json")], root)
        assert code == 2

    def test_weights_in_overall_score(self, tmp_path, capsys):
        graders = {"no-word.md": REGEX_NOT, "heavy.md": LLM_HEAVY}
        root, files = setup_case(tmp_path, graders, html=with_main_text(good_html(), "<p>최고</p>"))
        path = judge_file(tmp_path, answer([(1, "heavy", "PASS")]))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path, "--json"], root)
        payload = json.loads(lines[0])
        assert code == 1  # regex 실패
        assert payload["weighted_code_score"] == pytest.approx(0.0)
        assert payload["weighted_score"] == pytest.approx(0.75)  # (1×0 + 3×1) / 4

    def test_text_shows_both_scores(self, tmp_path, capsys):
        graders = {"no-word.md": REGEX_NOT, "heavy.md": LLM_HEAVY}
        root, files = setup_case(tmp_path, graders, html=with_main_text(good_html(), "<p>최고</p>"))
        path = judge_file(tmp_path, answer([(1, "heavy", "PASS")]))
        _, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert "가중 점수(코드 판정 기준만): 0%" in lines
        assert any(line.startswith("가중 점수(전체") and "75%" in line for line in lines)

    def test_multiple_runs(self, tmp_path, capsys):
        root, files = setup_case(tmp_path, runs=3)
        items = [(1, "judge", "PASS"), (2, "judge", "FAIL"), (3, "judge", "PASS"), (2, "look", "PASS")]
        path = judge_file(tmp_path, answer(items))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path, "--json"], root)
        payload = json.loads(lines[0])
        graders = {item["id"]: item for item in payload["graders"]}
        assert code == 0
        assert (graders["judge"]["passed"], graders["judge"]["judged"], graders["judge"]["needs_judgment"]) == (2, 3, 0)
        assert graders["judge"]["pass_rate"] == pytest.approx(2 / 3)
        assert (graders["look"]["passed"], graders["look"]["judged"], graders["look"]["needs_judgment"]) == (1, 1, 2)
        statuses = [{o["grader"]: o["status"] for o in run["outcomes"]} for run in payload["runs"]]
        assert [s["judge"] for s in statuses] == ["pass", "fail", "pass"]
        assert [s["look"] for s in statuses] == ["needs_judgment", "pass", "needs_judgment"]
        assert payload["summary"] == {"code_passed": 3, "code_total": 3, "llm_passed": 3, "llm_total": 4,
                                      "needs_judgment": 2}
        assert payload["judgments"] == path
        assert lines[-1] == "코드 판정 통과 3/3, LLM 판정 통과 3/4, 판정 필요 2"

    def test_run_number_out_of_range(self, tmp_path, capsys):
        root, files = setup_case(tmp_path, runs=2)
        path = judge_file(tmp_path, answer([(3, "judge", "PASS")]))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 2
        assert "3" in lines[0] and "2개" in lines[0]

    def test_duplicate_pair(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        path = judge_file(tmp_path, answer([(1, "judge", "PASS"), (1, "judge", "FAIL")]))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 2
        assert "judge" in lines[0]

    def test_scenario_mismatch(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        path = judge_file(tmp_path, answer([(1, "judge", "PASS")], scenario="p03-dental"))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 2
        assert "p03-dental" in lines[0]

    def test_file_name_must_match_run(self, tmp_path, capsys):
        root, files = setup_case(tmp_path, runs=2)
        swapped = {"scenario": "s1", "results": [
            {"run": 1, "file": "/다른/곳/run2.html", "grader": "judge", "verdict": "PASS", "reason": ""}]}
        path = judge_file(tmp_path, json.dumps(swapped, ensure_ascii=False))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 2
        assert "run2.html" in lines[0] and "run1.html" in lines[0]

    def test_file_in_other_folder_with_same_name_is_fine(self, tmp_path, capsys):
        root, files = setup_case(tmp_path)
        same = {"scenario": "s1", "results": [
            {"run": 1, "file": "D:\\다른\\곳\\run1.html", "grader": "judge", "verdict": "PASS", "reason": ""}]}
        path = judge_file(tmp_path, json.dumps(same, ensure_ascii=False))
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 0
        assert lines[-1] == "코드 판정 통과 1/1, LLM 판정 통과 1/1, 판정 필요 1"

    def test_judge_out_answer_example_is_readable(self, tmp_path, capsys):
        """--judge-out이 적는 답 형식 예시를 그대로 --judgments로 넣으면 읽힌다."""
        root, files = setup_case(tmp_path)
        out = tmp_path / "judge.md"
        run_cli(capsys, ["s1", *files, "--judge-out", str(out)], root)
        text = out.read_text(encoding="utf-8")
        example = text.split("```json\n", 1)[1].split("```", 1)[0]
        path = judge_file(tmp_path, example)
        code, lines = run_cli(capsys, ["s1", *files, "--judgments", path], root)
        assert code == 0
        assert lines[-1] == "코드 판정 통과 1/1, LLM 판정 통과 1/1, 판정 필요 1"
