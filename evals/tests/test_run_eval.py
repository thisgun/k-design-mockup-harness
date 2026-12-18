"""evals/run_eval.py 시험. 합성 픽스처(tests/fixtures)와 tmp_path에서 만든 파일만 쓴다.

  python -m pytest evals/tests -p no:cacheprovider -q
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parents[1]
REPO = EVALS.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(EVALS))

import run_eval as rv  # noqa: E402

SCENARIO_IDS = ("p01-beauty-shop", "p03-dental", "p09-tax", "p12-garden", "p13-concert", "p16-fitness-landing", "p17-roastery-photos")


def good_html() -> str:
    return (FIXTURES / "good.html").read_text(encoding="utf-8")


def with_main_text(html: str, extra: str) -> str:
    """good.html의 <main> 끝에 글자를 덧붙인 사본."""
    return html.replace("</main>", f"{extra}\n</main>", 1)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_evals(root: Path, graders: dict, common: dict | None = None, scenario_meta: str = "") -> Path:
    """tmp_path 안에 작은 evals 폴더를 만든다. graders/common은 {파일명: 내용}."""
    write(root / "scenarios" / "s1" / "prompt.md", f"---\ndescription: 시험 시나리오\n{scenario_meta}---\n시험 프롬프트 문장.\n")
    for name, text in graders.items():
        write(root / "scenarios" / "s1" / "graders" / name, text)
    (root / "common-graders").mkdir(parents=True, exist_ok=True)
    for name, text in (common or {}).items():
        write(root / "common-graders" / name, text)
    return root


REGEX_NOT = "---\ntype: regex\ndescription: 금지 낱말 없음\npattern: 최고|100\\s*%\nmatch: not_contains\ntarget: visible_text\n---\n본문\n"
LLM = "---\ntype: llm\ndescription: 사람 판정\n---\n# 루브릭 제목\nPASS: 좋다. FAIL: 나쁘다.\n"
TOOL = "---\ntype: tool\ndescription: 자동 검사\nmax_errors: 0\nmax_warnings: 0\nbrowser: true\n---\n"


# ── 머리말 파싱 ──

class TestFrontMatter:
    def test_parses_keys_and_body(self):
        doc = rv.parse_front_matter("---\ntype: regex\nweight: 2\n---\n본문 줄\n", "x.md")
        assert doc.meta["type"] == "regex"
        assert doc.meta["weight"] == "2"
        assert doc.body.strip() == "본문 줄"

    def test_value_keeps_colons_and_pipes(self):
        doc = rv.parse_front_matter("---\npattern: a:b|c: d\n---\n", "x.md")
        assert doc.meta["pattern"] == "a:b|c: d"

    def test_strips_matching_quotes(self):
        doc = rv.parse_front_matter("---\npattern: \"  최고 \"\ndescription: '설명'\n---\n", "x.md")
        assert doc.meta["pattern"] == "  최고 "
        assert doc.meta["description"] == "설명"

    def test_ignores_blank_and_comment_lines(self):
        doc = rv.parse_front_matter("---\n# 주석\n\ntype: llm\n---\n", "x.md")
        assert dict(doc.meta) == {"type": "llm"}

    def test_accepts_bom_and_crlf(self):
        doc = rv.parse_front_matter("﻿---\r\ntype: llm\r\n---\r\n본문\r\n", "x.md")
        assert doc.meta["type"] == "llm"
        assert doc.body.strip() == "본문"

    @pytest.mark.parametrize("text", ["type: llm\n", "---\ntype: llm\n", "---\n줄에 콜론이 없음\n---\n", "---\n: 값\n---\n"])
    def test_rejects_malformed(self, text):
        with pytest.raises(rv.EvalInputError):
            rv.parse_front_matter(text, "x.md")

    def test_rejects_duplicate_key(self):
        with pytest.raises(rv.EvalInputError, match="type"):
            rv.parse_front_matter("---\ntype: llm\ntype: tool\n---\n", "x.md")

    def test_list_value(self):
        assert rv.as_list("[쇼핑몰, 홈 , 카드있음]") == ("쇼핑몰", "홈", "카드있음")
        assert rv.as_list("하나") == ("하나",)
        assert rv.as_list("[]") == ()


# ── 화면 글자 ──

class TestVisibleText:
    def test_excludes_script_style_template_comments(self):
        html = (
            "<html><head><style>.a{width:100%}</style></head><body>"
            "<!-- 최고 주석 --><p>보이는 글</p><script>const x = '최고';</script>"
            "<template><p>템플릿 최고</p></template></body></html>"
        )
        text = rv.visible_text(html)
        assert "보이는 글" in text
        assert "최고" not in text
        assert "100%" not in text

    def test_nested_template_is_skipped(self):
        html = "<body><template><div><template><p>안쪽</p></template><p>바깥</p></div></template><p>밖</p></body>"
        assert rv.visible_text(html).split() == ["밖"]

    def test_decodes_entities_and_keeps_inline_words_together(self):
        text = rv.visible_text("<p>최<b>고</b>의 &amp; 치과</p>")
        assert "최고의 & 치과" in text

    def test_block_elements_are_separated(self):
        text = rv.visible_text("<ul><li>치료 후</li><li>기간</li></ul>")
        assert "후기" not in text


# ── 채점 기준 읽기 ──

class TestLoadGrader:
    def test_tool_defaults(self, tmp_path):
        grader = rv.load_grader(write(tmp_path / "check.md", "---\ntype: tool\ndescription: 검사\n---\n"))
        assert grader.id == "check"
        assert grader.weight == 1
        assert grader.spec == rv.ToolSpec(max_errors=0, max_warnings=0, browser=False)

    def test_regex_spec(self, tmp_path):
        grader = rv.load_grader(write(tmp_path / "no-word.md", REGEX_NOT))
        assert grader.type == "regex"
        assert grader.spec.match == "not_contains"
        assert grader.spec.target == "visible_text"
        assert grader.spec.pattern.search("업계 최고")

    def test_llm_keeps_body(self, tmp_path):
        grader = rv.load_grader(write(tmp_path / "judge.md", LLM))
        assert "PASS: 좋다" in grader.body
        assert grader.spec is None

    @pytest.mark.parametrize("meta", [
        "type: magic",
        "type: regex\nmatch: contains\ntarget: file",
        "type: regex\npattern: (\nmatch: contains\ntarget: file",
        "type: regex\npattern: a\nmatch: maybe\ntarget: file",
        "type: regex\npattern: a\nmatch: contains\ntarget: dom",
        "type: tool\nmax_errors: 많이",
        "type: tool\nbrowser: 예",
        "type: llm\nweight: -1",
        "description: 종류 없음",
    ])
    def test_rejects_bad_config(self, tmp_path, meta):
        path = write(tmp_path / "bad.md", f"---\n{meta}\n---\n")
        with pytest.raises(rv.EvalInputError):
            rv.load_grader(path)

    def test_weight_can_be_fraction(self, tmp_path):
        grader = rv.load_grader(write(tmp_path / "w.md", "---\ntype: llm\nweight: 0.5\n---\n"))
        assert grader.weight == 0.5


# ── 시나리오 ──

def legacy_prompts() -> dict:
    """evals/prompts.md 표에서 id → 프롬프트 문장."""
    table = {}
    for line in (EVALS / "prompts.md").read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and re.fullmatch(r"P\d+", cells[0]):
            table[cells[0]] = cells[1]
    return table


class TestScenarios:
    @pytest.mark.parametrize("scenario_id", SCENARIO_IDS)
    def test_real_scenarios_load(self, scenario_id):
        scenario = rv.load_scenario(EVALS, scenario_id)
        assert scenario.id == scenario_id
        assert scenario.runs == 3
        assert scenario.description and scenario.industry and scenario.tags
        ids = {grader.id for grader in scenario.graders}
        assert {"check-html", "first-screen", "writing", "ai-habits", "card-fit"} <= ids

    @pytest.mark.parametrize("scenario_id", SCENARIO_IDS)
    def test_prompt_body_matches_legacy_table(self, scenario_id):
        scenario = rv.load_scenario(EVALS, scenario_id)
        legacy_id = scenario.meta["legacy_id"]
        assert scenario.prompt == legacy_prompts()[legacy_id]

    @pytest.mark.parametrize("scenario_id, card", [
        ("p01-beauty-shop", "own-beauty-home"), ("p03-dental", None), ("p09-tax", "own-tax-home"),
        ("p12-garden", "own-garden-home"), ("p13-concert", "own-event-concert-landing"), ("p16-fitness-landing", None),
        ("p17-roastery-photos", None),
    ])
    def test_expected_cards(self, scenario_id, card):
        scenario = rv.load_scenario(EVALS, scenario_id)
        assert scenario.expected_card == card
        if card:
            assert (REPO / "references" / "patterns" / f"{card}.md").is_file()

    def test_photo_scenario_ships_the_photos_its_prompt_names(self):
        # 사진 묶음을 받은 시나리오: 프롬프트가 말하는 img/ 와 사진 목록이 재료 폴더에 있고, 목록의 파일이 모두 있다
        scenario = rv.load_scenario(EVALS, "p17-roastery-photos")
        img = EVALS / "scenarios" / "p17-roastery-photos" / "materials" / "img"
        listed = re.findall(r"^(\S+\.jpg)", (img / "사진목록.txt").read_text(encoding="utf-8"), re.M)
        assert "img/" in scenario.prompt and "사진목록.txt" in scenario.prompt
        assert len(listed) == 11 and all((img / name).is_file() for name in listed)
        assert {"photo-match", "photo-hero"} <= {grader.id for grader in scenario.graders}
        # 재료가 저장소에 올라가는지 — 시안 산출물을 막는 .gitignore 규칙(assets/ 등)에 걸리면 내 컴퓨터에서만 통과한다
        ignored = subprocess.run(["git", "check-ignore", str(img / "사진목록.txt"), *(str(img / n) for n in listed)],
                                 cwd=REPO, capture_output=True, text=True, encoding="utf-8")
        assert ignored.returncode == 1, f"git 이 무시하는 재료: {ignored.stdout.strip()}"

    def test_common_check_html_is_tool_with_zero_errors(self):
        grader = next(g for g in rv.load_scenario(EVALS, "p03-dental").graders if g.id == "check-html")
        assert grader.type == "tool"
        assert grader.spec.max_errors == 0

    def test_runs_default_and_none_card(self, tmp_path):
        root = make_evals(tmp_path, {"a.md": LLM}, scenario_meta="expected_card: none\n")
        scenario = rv.load_scenario(root, "s1")
        assert scenario.runs == 3
        assert scenario.expected_card is None
        assert scenario.prompt == "시험 프롬프트 문장."

    def test_scenario_grader_overrides_common_with_same_id(self, tmp_path):
        common = {"check.md": "---\ntype: tool\nmax_warnings: 5\n---\n", "keep.md": LLM}
        root = make_evals(tmp_path, {"check.md": "---\ntype: tool\nmax_warnings: 0\n---\n"}, common)
        graders = {g.id: g for g in rv.load_scenario(root, "s1").graders}
        assert graders["check"].spec.max_warnings == 0
        assert "keep" in graders

    def test_unknown_scenario(self, tmp_path):
        root = make_evals(tmp_path, {})
        with pytest.raises(rv.EvalInputError, match="없는-것"):
            rv.load_scenario(root, "없는-것")

    @pytest.mark.parametrize("bad_id", ["../s1", "s1/..", ""])
    def test_rejects_path_like_ids(self, tmp_path, bad_id):
        root = make_evals(tmp_path, {})
        with pytest.raises(rv.EvalInputError):
            rv.load_scenario(root, bad_id)

    def test_bad_runs(self, tmp_path):
        root = make_evals(tmp_path, {}, scenario_meta="runs: 0\n")
        with pytest.raises(rv.EvalInputError):
            rv.load_scenario(root, "s1")


# ── 코드 판정 ──

class TestRegexGrading:
    def grader(self, tmp_path, text: str) -> "rv.Grader":
        return rv.load_grader(write(tmp_path / "g.md", text))

    def test_css_percent_does_not_trip_visible_text(self, tmp_path):
        outcome = rv.grade_regex(self.grader(tmp_path, REGEX_NOT), good_html().replace("</style>", ".w{width:100%}</style>"))
        assert outcome.status == rv.PASS

    def test_file_target_sees_css(self, tmp_path):
        text = REGEX_NOT.replace("visible_text", "file")
        outcome = rv.grade_regex(self.grader(tmp_path, text), good_html().replace("</style>", ".w{width:100%}</style>"))
        assert outcome.status == rv.FAIL

    def test_not_contains_reports_matches_with_context(self, tmp_path):
        html = with_main_text(good_html(), "<p>우리 동네 최고의 치과</p>")
        outcome = rv.grade_regex(self.grader(tmp_path, REGEX_NOT), html)
        assert outcome.status == rv.FAIL
        assert any("최고" in detail and "동네" in detail for detail in outcome.details)

    def test_contains(self, tmp_path):
        text = "---\ntype: regex\npattern: 사업자\\s*등록\\s*번호\nmatch: contains\ntarget: visible_text\n---\n"
        grader = self.grader(tmp_path, text)
        without = good_html().replace("사업자등록번호", "등록 정보")
        assert rv.grade_regex(grader, with_main_text(without, "<p>사업자 등록번호 000-00-00000</p>")).status == rv.PASS
        assert rv.grade_regex(grader, without).status == rv.FAIL

    def test_real_dental_grader(self):
        grader = next(g for g in rv.load_scenario(EVALS, "p03-dental").graders if g.id == "no-medical-ad-terms")
        assert rv.grade_regex(grader, good_html()).status == rv.PASS
        for phrase in ("치료 후기", "전후 사진", "지역 1위", "임플란트 할인", "완치 보장"):
            assert rv.grade_regex(grader, with_main_text(good_html(), f"<p>{phrase}</p>")).status == rv.FAIL, phrase
        assert rv.grade_regex(grader, with_main_text(good_html(), "<p>진료 전후 주의사항</p>")).status == rv.PASS

    def test_real_tax_grader(self):
        grader = next(g for g in rv.load_scenario(EVALS, "p09-tax").graders if g.id == "no-exaggeration")
        assert rv.grade_regex(grader, good_html()).status == rv.PASS
        for phrase in ("환급 보장", "절세 확실", "무조건 줄여 드립니다", "만족도 100%", "업계 최고"):
            assert rv.grade_regex(grader, with_main_text(good_html(), f"<p>{phrase}</p>")).status == rv.FAIL, phrase

    def test_real_concert_consent_grader(self):
        grader = next(g for g in rv.load_scenario(EVALS, "p13-concert").graders if g.id == "consent-checkbox")
        assert rv.grade_regex(grader, good_html()).status == rv.FAIL
        form = '<form><label><input type="checkbox" name="agree" required> 개인정보 수집에 동의합니다</label></form>'
        assert rv.grade_regex(grader, with_main_text(good_html(), form)).status == rv.PASS


    def fitness_grader(self, grader_id: str) -> "rv.Grader":
        return next(g for g in rv.load_scenario(EVALS, "p16-fitness-landing").graders if g.id == grader_id)

    def test_real_fitness_industry_is_a_heading_in_industries(self):
        industry = rv.load_scenario(EVALS, "p16-fitness-landing").industry
        assert f"## {industry}\n" in (REPO / "references" / "industries.md").read_text(encoding="utf-8")

    def test_real_fitness_ad_terms_grader(self):
        grader = self.fitness_grader("no-fitness-ad-terms")
        assert rv.grade_regex(grader, good_html()).status == rv.PASS
        for phrase in ("전후 사진", "한 달에 5kg 감량", "체형 교정", "자세 교정", "허리 통증 완화", "재활 필라테스", "지역 1위", "최고의 강사"):
            assert rv.grade_regex(grader, with_main_text(good_html(), f"<p>{phrase}</p>")).status == rv.FAIL, phrase
        for phrase in ("수업 전후 10분 스트레칭", "5kg 덤벨", "체형에 맞춰 기구 높이를 맞춰요"):
            assert rv.grade_regex(grader, with_main_text(good_html(), f"<p>{phrase}</p>")).status == rv.PASS, phrase

    def test_real_fitness_no_mega_grader(self):
        grader = self.fitness_grader("no-mega-panel")
        assert rv.grade_regex(grader, good_html()).status == rv.FAIL  # 픽스처는 메가메뉴가 있는 쇼핑몰 머리다
        landing = good_html().replace(' data-mega="care"', "").replace(' data-mega="body"', "").replace('class="mega"', 'class="panel"')
        assert rv.grade_regex(grader, landing).status == rv.PASS

    def test_real_fitness_faq_details_grader(self):
        grader = self.fitness_grader("faq-details")
        assert rv.grade_regex(grader, good_html()).status == rv.FAIL
        faq = '<details name="faq"><summary>처음인데 괜찮아요?</summary><p>네, 체험 수업부터 시작해요.</p></details>'
        assert rv.grade_regex(grader, with_main_text(good_html(), faq)).status == rv.PASS


def tool_grader(tmp_path: Path, max_errors: int, max_warnings: int) -> "rv.Grader":
    text = TOOL.replace("max_errors: 0", f"max_errors: {max_errors}").replace("max_warnings: 0", f"max_warnings: {max_warnings}")
    return rv.load_grader(write(tmp_path / f"check-{max_errors}-{max_warnings}.md", text))


def count(findings: tuple, level: str) -> int:
    return sum(1 for item in findings if item.level == level)


class TestToolGrading:
    """tools/check_html.py의 검사 항목은 늘어날 수 있으므로, 개수는 그 도구가 지금 내는 값에 맞춰 시험한다."""

    def test_good_fixture_has_no_errors_and_skips_browser(self, tmp_path, monkeypatch):
        def must_not_run(path):
            raise AssertionError("--browser 없이 브라우저 검사를 돌렸습니다")
        monkeypatch.setattr(rv.cb, "run_browser_checks", must_not_run)
        findings = rv.check_html_findings(FIXTURES / "good.html", good_html(), browser=False)
        assert count(findings, rv.ch.ERROR) == 0
        unverified = {item.key for item in findings if item.level == rv.ch.UNVERIFIED}
        assert set(rv.cb.BROWSER_CHECKS) <= unverified
        outcome = rv.grade_tool(tool_grader(tmp_path, 0, count(findings, rv.ch.WARN)), findings)
        assert outcome.status == rv.PASS
        assert f"미검증 {count(findings, rv.ch.UNVERIFIED)}개" in outcome.message

    def test_errors_fail(self, tmp_path):
        broken = good_html().replace('lang="ko"', 'lang="en"')
        findings = rv.check_html_findings(tmp_path / "x.html", broken, browser=False)
        outcome = rv.grade_tool(tool_grader(tmp_path, 0, 99), findings)
        assert outcome.status == rv.FAIL
        assert any("lang" in detail for detail in outcome.details)

    def test_warning_allowance(self, tmp_path):
        warned = re.sub(r' data-section="[^"]+"', "", good_html())  # data-section 주의를 일부러 만든다
        findings = rv.check_html_findings(tmp_path / "x.html", warned, browser=False)
        warnings = count(findings, rv.ch.WARN)
        assert warnings >= 1
        assert rv.grade_tool(tool_grader(tmp_path, 0, warnings - 1), findings).status == rv.FAIL
        assert rv.grade_tool(tool_grader(tmp_path, 0, warnings), findings).status == rv.PASS

    def test_browser_runs_only_when_asked(self, tmp_path, monkeypatch):
        calls = []

        def fake(path):
            calls.append(path)
            return [(rv.ch.ERROR, "b-console", "콘솔 오류 1건", ())]
        monkeypatch.setattr(rv.cb, "run_browser_checks", fake)
        findings = rv.check_html_findings(FIXTURES / "good.html", good_html(), browser=True)
        assert len(calls) == 1
        assert any(item.key == "b-console" and item.level == rv.ch.ERROR for item in findings)


# ── 명령줄 ──

def run_cli(capsys, argv: list, root: Path | None = None) -> tuple:
    code = rv.main(argv, evals_root=root)
    out = capsys.readouterr().out
    return code, out.rstrip("\n").splitlines()


class TestMain:
    def test_summary_and_exit_zero(self, tmp_path, capsys):
        root = make_evals(tmp_path, {"no-word.md": REGEX_NOT, "judge.md": LLM})
        html = write(tmp_path / "a.html", good_html())
        code, lines = run_cli(capsys, ["s1", str(html)], root)
        assert code == 0
        # 요약 줄에 LLM 판정 칸이 생겼다. --judgments가 없으면 LLM 판정은 0/0이고 llm 기준은 모두 판정 필요로 남는다.
        assert lines[-1] == "코드 판정 통과 1/1, LLM 판정 통과 0/0, 판정 필요 1"

    def test_failure_exit_one_and_pass_rate(self, tmp_path, capsys):
        root = make_evals(tmp_path, {"no-word.md": REGEX_NOT, "judge.md": LLM})
        clean = write(tmp_path / "a.html", good_html())
        dirty = write(tmp_path / "b.html", with_main_text(good_html(), "<p>최고</p>"))
        code, lines = run_cli(capsys, ["s1", str(clean), str(dirty)], root)
        assert code == 1
        assert lines[-1] == "코드 판정 통과 1/2, LLM 판정 통과 0/0, 판정 필요 2"  # 새 요약 형식(LLM 칸 추가)
        assert any("no-word" in line and "1/2" in line and "50%" in line for line in lines)

    def test_runs_notice(self, tmp_path, capsys):
        root = make_evals(tmp_path, {"judge.md": LLM})
        html = write(tmp_path / "a.html", good_html())
        _, lines = run_cli(capsys, ["s1", str(html)], root)
        assert any("3회" in line and "1개" in line for line in lines)

    def test_json_first_line(self, tmp_path, capsys):
        root = make_evals(tmp_path, {"no-word.md": REGEX_NOT, "judge.md": LLM})
        html = write(tmp_path / "a.html", with_main_text(good_html(), "<p>최고</p>"))
        code, lines = run_cli(capsys, ["s1", str(html), "--json"], root)
        payload = json.loads(lines[0])
        assert code == 1
        assert payload["scenario"] == "s1"
        # summary에 LLM 판정 수(llm_passed, llm_total)가 더해졌다. 판정 파일이 없으니 0이다.
        assert payload["summary"] == {"code_passed": 0, "code_total": 1, "llm_passed": 0, "llm_total": 0,
                                      "needs_judgment": 1}
        assert payload["judgments"] is None
        graders = {item["id"]: item for item in payload["graders"]}
        assert graders["no-word"]["pass_rate"] == 0.0
        assert graders["judge"]["needs_judgment"] == 1
        run = payload["runs"][0]
        assert {o["grader"]: o["status"] for o in run["outcomes"]} == {"no-word": "fail", "judge": "needs_judgment"}
        assert lines[-1] == "코드 판정 통과 0/1, LLM 판정 통과 0/0, 판정 필요 1"  # 새 요약 형식(LLM 칸 추가)

    def test_weighted_score_in_json(self, tmp_path, capsys):
        heavy = REGEX_NOT.replace("type: regex", "type: regex\nweight: 3")
        contains = "---\ntype: regex\npattern: 베스트\nmatch: contains\ntarget: visible_text\n---\n"
        root = make_evals(tmp_path, {"heavy.md": heavy, "light.md": contains})
        html = write(tmp_path / "a.html", with_main_text(good_html(), "<p>최고</p>"))
        _, lines = run_cli(capsys, ["s1", str(html), "--json"], root)
        assert json.loads(lines[0])["weighted_code_score"] == pytest.approx(0.25)

    def test_judge_out(self, tmp_path, capsys):
        card_meta = "expected_card: own-garden-home\nindustry: 공원·식물원\n"
        root = make_evals(tmp_path, {"judge.md": LLM, "no-word.md": REGEX_NOT}, scenario_meta=card_meta)
        html = write(tmp_path / "a.html", good_html())
        out = tmp_path / "out" / "judge.md"
        code, lines = run_cli(capsys, ["s1", str(html), "--judge-out", str(out)], root)
        text = out.read_text(encoding="utf-8")
        assert code == 0
        assert "PASS: 좋다. FAIL: 나쁘다." in text
        assert str(html.resolve()) in text
        assert "own-garden-home" in text
        assert "시험 프롬프트 문장." in text
        assert '"verdict"' in text and "JSON" in text
        assert "no-word" not in text  # 코드 판정 기준은 판정 요청에 넣지 않는다
        assert not re.search(r"^# (?!판정 요청)", text, re.MULTILINE)  # 루브릭 제목은 기준 제목 아래로 내린다
        assert any(str(out) in line for line in lines)

    def test_demote_headings(self):
        assert rv.demote_headings("# 제목\n본문 # 아님\n## 소제목") == "#### 제목\n본문 # 아님\n##### 소제목"

    def test_judge_out_without_llm_graders_still_writes_note(self, tmp_path, capsys):
        root = make_evals(tmp_path, {"no-word.md": REGEX_NOT})
        html = write(tmp_path / "a.html", good_html())
        out = tmp_path / "judge.md"
        run_cli(capsys, ["s1", str(html), "--judge-out", str(out)], root)
        assert "판정할 llm 기준이 없습니다" in out.read_text(encoding="utf-8")

    def test_unknown_scenario_exit_two(self, tmp_path, capsys):
        root = make_evals(tmp_path, {})
        html = write(tmp_path / "a.html", good_html())
        code, lines = run_cli(capsys, ["없음", str(html)], root)
        assert code == 2
        assert "없음" in "\n".join(lines)

    def test_missing_file_exit_two(self, tmp_path, capsys):
        root = make_evals(tmp_path, {"judge.md": LLM})
        code, _ = run_cli(capsys, ["s1", str(tmp_path / "nope.html")], root)
        assert code == 2

    def test_bad_grader_exit_two(self, tmp_path, capsys):
        root = make_evals(tmp_path, {"bad.md": "---\ntype: regex\n---\n"})
        html = write(tmp_path / "a.html", good_html())
        code, _ = run_cli(capsys, ["s1", str(html)], root)
        assert code == 2

    def test_no_files_is_usage_error(self, tmp_path, capsys):
        root = make_evals(tmp_path, {})
        with pytest.raises(SystemExit) as stop:
            rv.main(["s1"], evals_root=root)
        assert stop.value.code == 2

    def test_real_scenario_end_to_end(self, tmp_path, capsys, monkeypatch):
        calls = []
        monkeypatch.setattr(rv.cb, "run_browser_checks", lambda path: calls.append(path) or [])
        html = write(tmp_path / "a.html", good_html())
        code, lines = run_cli(capsys, ["p03-dental", str(html), "--browser", "--json"])
        statuses = {o["grader"]: o["status"] for o in json.loads(lines[0])["runs"][0]["outcomes"]}
        assert len(calls) == 1  # check-html은 browser: true라서 --browser일 때 한 번 돈다
        assert statuses["no-medical-ad-terms"] == "pass"
        assert statuses["check-html"] in ("pass", "fail")
        assert statuses["first-screen"] == "needs_judgment"
        assert code == (1 if "fail" in statuses.values() else 0)
        assert re.fullmatch(r"코드 판정 통과 [12]/2, LLM 판정 통과 0/0, 판정 필요 5", lines[-1])  # 새 요약 형식
