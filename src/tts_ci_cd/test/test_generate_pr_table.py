import json

import pytest

from tts_ci_cd import generate_pr_table as gpt


pytestmark = pytest.mark.unreviewed_ai

MARKER = gpt.MARKER


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class TestStatusRules:
    def test_tests_red_on_failure(self):
        assert gpt.status_for_tests({"passed": 9, "skipped": 0, "failed": 1}) == "red"

    def test_tests_yellow_on_skip_only(self):
        assert gpt.status_for_tests({"passed": 9, "skipped": 2, "failed": 0}) == "yellow"

    def test_tests_green_when_clean(self):
        assert gpt.status_for_tests({"passed": 9, "skipped": 0, "failed": 0}) == "green"

    def test_missing_result_is_grey(self):
        assert gpt.status_for_tests(None) == "grey"
        assert gpt.status_for_coverage(None) == "grey"
        assert gpt.status_for_bandit(None) == "grey"
        assert gpt.status_for_pip_audit(None) == "grey"

    @pytest.mark.parametrize("percent,expected", [(85.0, "green"), (84.9, "yellow"), (70.0, "yellow"), (69.9, "red")])
    def test_coverage_thresholds(self, percent, expected):
        assert gpt.status_for_coverage({"percent": percent}) == expected

    def test_bandit_red_on_high_yellow_on_medium(self):
        assert gpt.status_for_bandit({"high": 1, "medium": 0, "low": 0}) == "red"
        assert gpt.status_for_bandit({"high": 0, "medium": 2, "low": 0}) == "yellow"
        assert gpt.status_for_bandit({"high": 0, "medium": 0, "low": 5}) == "green"

    def test_pip_audit_red_on_any_vulnerability(self):
        assert gpt.status_for_pip_audit({"vulnerabilities": 1}) == "red"
        assert gpt.status_for_pip_audit({"vulnerabilities": 0}) == "green"


class TestReadReports:
    def test_junit_counts_passed_skipped_failed(self, tmp_path):
        path = _write(
            tmp_path / "results.xml",
            '<testsuites><testsuite tests="10" failures="1" errors="1" skipped="2"></testsuite></testsuites>',
        )
        assert gpt.read_junit(path) == {"passed": 6, "skipped": 2, "failed": 2}

    def test_malformed_report_is_null_not_crash(self, tmp_path):
        _write(tmp_path / "security-results-3.14.json", "")
        _write(tmp_path / "results-3.14.xml", "<testsuite")
        summary = gpt.collect("3.14", tmp_path)
        assert summary["bandit"] is None
        assert summary["tests"] is None

    def test_coverage_line_rate_becomes_percent(self, tmp_path):
        path = _write(tmp_path / "coverage.xml", '<coverage line-rate="0.8512"></coverage>')
        assert gpt.read_coverage(path) == {"percent": 85.12}

    def test_bandit_counts_by_severity(self, tmp_path):
        findings = [{"issue_severity": "HIGH"}, {"issue_severity": "MEDIUM"}, {"issue_severity": "LOW"}, {"issue_severity": "LOW"}]
        path = _write(tmp_path / "bandit.json", json.dumps({"results": findings}))
        assert gpt.read_bandit(path) == {"high": 1, "medium": 1, "low": 2}

    def test_pip_audit_counts_vulnerabilities_across_dependencies(self, tmp_path):
        data = {"dependencies": [{"name": "a", "vulns": [{"id": "X"}]}, {"name": "b", "vulns": []}, {"name": "c", "vulns": [{"id": "Y"}, {"id": "Z"}]}]}
        path = _write(tmp_path / "audit.json", json.dumps(data))
        assert gpt.read_pip_audit(path) == {"vulnerabilities": 3}


    def test_pip_audit_accepts_bare_list_from_old_pip_audit(self, tmp_path):
        data = [{"name": "a", "version": "1", "vulns": [{"id": "X"}]}, {"name": "b", "version": "2", "vulns": []}]
        path = _write(tmp_path / "audit.json", json.dumps(data))
        assert gpt.read_pip_audit(path) == {"vulnerabilities": 1}


class TestCollect:
    def test_missing_report_is_null_not_zero(self, tmp_path):
        summary = gpt.collect("3.14", tmp_path)
        assert summary["tests"] is None
        assert summary["coverage"] is None
        assert summary["bandit"] is None
        assert summary["pip_audit"] is None

    def test_collect_reads_present_reports_and_writes_summary(self, tmp_path):
        _write(tmp_path / "results-3.14.xml", '<testsuite tests="3" failures="0" errors="0" skipped="0"></testsuite>')
        summary = gpt.collect("3.14", tmp_path)
        assert summary["python"] == "3.14"
        assert summary["tests"] == {"passed": 3, "skipped": 0, "failed": 0}
        assert summary["coverage"] is None


class TestRenderTable:
    def _summary(self, version, **overrides):
        base = {
            "python": version,
            "tests": {"passed": 10, "skipped": 0, "failed": 0},
            "coverage": {"percent": 90.0},
            "bandit": {"high": 0, "medium": 0, "low": 0},
            "pip_audit": {"vulnerabilities": 0},
        }
        base.update(overrides)
        return base

    def test_starts_with_marker_and_lists_every_version_in_order(self):
        summaries = {"3.6": None, "3.14": self._summary("3.14")}
        table = gpt.render_table(summaries, ["3.6", "3.14"], "https://example.test/pr-1")
        lines = table.splitlines()
        assert lines[0] == MARKER
        assert lines.index("| **3.6** | ⚪ | ⚪ | ⚪ | ⚪ |") < lines.index(
            [l for l in lines if l.startswith("| **3.14**")][0]
        )

    def test_cell_shows_numbers_with_color_emoji(self):
        summaries = {"3.14": self._summary("3.14", tests={"passed": 9, "skipped": 0, "failed": 1})}
        table = gpt.render_table(summaries, ["3.14"], "https://example.test/pr-1")
        assert "🔴 9 passed / 0 skipped / 1 failed" in table
        assert "🟢 90.0%" in table

    def test_links_each_cell_to_its_report(self):
        table = gpt.render_table({"3.14": self._summary("3.14")}, ["3.14"], "https://example.test/pr-1")
        assert "(https://example.test/pr-1/html/report-3.14.html)" in table
        assert "(https://example.test/pr-1/html/coverage-html-3.14/index.html)" in table


class TestUpsertComment:
    def test_edits_existing_comment_that_has_marker(self):
        calls = []

        def fake_gh(args):
            calls.append(args)
            if args[-1] == "repos/o/r/issues/7/comments":
                return json.dumps([[{"id": 11, "body": "other"}, {"id": 42, "body": MARKER + "\nold"}]])
            return ""

        gpt.upsert_comment("o/r", 7, MARKER + "\nnew", gh=fake_gh)
        patch = [c for c in calls if "PATCH" in c]
        assert patch and "repos/o/r/issues/comments/42" in patch[0]

    def test_creates_comment_when_none_has_marker(self):
        calls = []

        def fake_gh(args):
            calls.append(args)
            if args[-1] == "repos/o/r/issues/7/comments":
                return json.dumps([[{"id": 11, "body": "other"}]])
            return ""

        gpt.upsert_comment("o/r", 7, MARKER + "\nnew", gh=fake_gh)
        assert any(c[:2] == ["pr", "comment"] for c in calls)


class TestStandardsTable:
    def test_one_row_per_check_with_status_and_detail(self):
        rows = [
            {"check": "Pointer file exists", "ok": True, "detail": "docs/agents/README.md"},
            {"check": "Required fields", "ok": False, "detail": "missing: Ownership:"},
        ]
        table = gpt.render_standards_table(rows)
        assert "### 📋 Agentic standards" in table
        assert "| Pointer file exists | 🟢 | docs/agents/README.md |" in table
        assert "| Required fields | 🔴 | missing: Ownership: |" in table

    def test_render_command_appends_standards_table_to_same_summary(self, tmp_path):
        import json as _json
        summary_dir = tmp_path / "summaries"
        summary_dir.mkdir()
        (summary_dir / "summary-3.14.json").write_text(_json.dumps(TestRenderTable()._summary("3.14")))
        standards = tmp_path / "standards.json"
        standards.write_text(_json.dumps([{"check": "Pointer file exists", "ok": True, "detail": "ok"}]))
        out = tmp_path / "step.md"
        code = gpt.main(["render", str(summary_dir), "--versions", "3.14", "--report-base-url", "https://x.test",
                         "--step-summary", str(out), "--standards", str(standards)])
        text = out.read_text()
        assert code == 0
        assert text.index(MARKER) < text.index("### 📋 Agentic standards")
        assert "| **3.14** |" in text
