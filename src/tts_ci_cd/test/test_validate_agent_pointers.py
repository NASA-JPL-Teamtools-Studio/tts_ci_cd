import json

import pytest

from tts_ci_cd import validate_agent_pointers as vap


pytestmark = pytest.mark.unreviewed_ai

FIELDS = "Issue tracker: x\nAdapts: y\nTriage labels: z\nDomain context: w\nOwnership: v\n"


def _repo(tmp_path, readme=FIELDS, agents="# Agents\n\nSee docs/agents/README.md for skills.\n"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    if readme is not None:
        (tmp_path / "docs" / "agents").mkdir(parents=True)
        (tmp_path / "docs" / "agents" / "README.md").write_text(readme)
    if agents is not None:
        (tmp_path / "AGENTS.md").write_text(agents)
    return tmp_path


def _by_name(rows):
    return {r["check"]: r for r in rows}


class TestCheckRepo:
    def test_fully_compliant_repo_passes_every_check(self, tmp_path):
        rows = vap.check_repo(_repo(tmp_path))
        assert all(r["ok"] for r in rows)
        assert len(rows) == 5

    def test_missing_pointer_file_fails_pointer_check(self, tmp_path):
        rows = _by_name(vap.check_repo(_repo(tmp_path, readme=None)))
        assert rows["Pointer file exists"]["ok"] is False
        assert "docs/agents/README.md" in rows["Pointer file exists"]["detail"]

    def test_missing_required_fields_are_named(self, tmp_path):
        rows = _by_name(vap.check_repo(_repo(tmp_path, readme="Issue tracker: x\nAdapts: y\n")))
        assert rows["Required fields"]["ok"] is False
        assert "Ownership:" in rows["Required fields"]["detail"]
        assert "Adapts:" not in rows["Required fields"]["detail"]

    def test_agents_md_without_pointer_link_fails(self, tmp_path):
        rows = _by_name(vap.check_repo(_repo(tmp_path, agents="# Agents\n\nNo link here.\n")))
        assert rows["AGENTS.md links to pointer"]["ok"] is False

    def test_missing_agents_md_fails_link_check(self, tmp_path):
        rows = _by_name(vap.check_repo(_repo(tmp_path, agents=None)))
        assert rows["AGENTS.md links to pointer"]["ok"] is False
        assert "missing" in rows["AGENTS.md links to pointer"]["detail"]

    def test_legacy_agent_skills_block_fails(self, tmp_path):
        agents = "# Agents\n\nSee docs/agents/README.md\n\n## Agent skills\n\nold\n"
        rows = _by_name(vap.check_repo(_repo(tmp_path, agents=agents)))
        assert rows["No legacy Agent skills block"]["ok"] is False

    def test_legacy_pointer_files_fail(self, tmp_path):
        repo = _repo(tmp_path)
        (repo / "docs" / "agents" / "issue-tracker.md").write_text("old")
        rows = _by_name(vap.check_repo(repo))
        assert rows["No legacy pointer files"]["ok"] is False
        assert "issue-tracker.md" in rows["No legacy pointer files"]["detail"]


class TestRepoMode:
    def test_writes_rows_and_returns_zero_when_all_pass(self, tmp_path):
        out = tmp_path / "standards.json"
        repo = _repo(tmp_path / "good")
        assert vap.main(["--repo", str(repo), "--json", str(out)]) == 0
        assert len(json.loads(out.read_text())) == 5

    def test_returns_one_when_any_check_fails(self, tmp_path):
        out = tmp_path / "standards.json"
        repo = _repo(tmp_path / "bad", readme=None)
        assert vap.main(["--repo", str(repo), "--json", str(out)]) == 1
        assert any(not r["ok"] for r in json.loads(out.read_text()))
