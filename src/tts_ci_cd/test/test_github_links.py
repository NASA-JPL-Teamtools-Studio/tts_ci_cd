import subprocess
from types import SimpleNamespace

import pytest

from tts_ci_cd.documentation.mkdocs_plugins.github_links import GitHubLinksPlugin


pytestmark = pytest.mark.unreviewed_ai


def _configured_plugin(tmp_path, **options):
    plugin = GitHubLinksPlugin()
    settings = {
        "repo_url": "https://github.example.test/team/docs///",
        "docs_dir": "/documentation/",
        **options,
    }
    errors, warnings = plugin.load_config(settings)
    assert not errors
    assert not warnings
    plugin.on_config(SimpleNamespace(config_file_path=str(tmp_path / "mkdocs.yml")))
    return plugin


def _page(source_path):
    return SimpleNamespace(file=SimpleNamespace(src_path=source_path))


def _clear_ref_env(monkeypatch):
    monkeypatch.delenv("GITHUB_REF_TYPE", raising=False)
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)


def test_page_link_normalizes_configured_url_parts_and_uses_link_text(tmp_path, monkeypatch):
    _clear_ref_env(monkeypatch)
    plugin = _configured_plugin(tmp_path, branch="release", link_text="Review this page")

    rendered = plugin.on_page_markdown("Page content", _page("guide/start.md"), None, None)

    assert (
        '<a href="https://github.example.test/team/docs/blob/release/documentation/guide/start.md" '
        'target="_blank" rel="noopener noreferrer">Review this page</a>'
    ) in rendered


def test_render_hook_preserves_source_prefix_and_is_deterministic(tmp_path, monkeypatch):
    _clear_ref_env(monkeypatch)
    plugin = _configured_plugin(tmp_path, branch="release")
    source = "# Heading\n\nExisting content"

    first = plugin.on_page_markdown(source, _page("index.md"), None, None)
    second = plugin.on_page_markdown(source, _page("index.md"), None, None)

    assert first.startswith(source)
    assert first == second


def test_existing_configs_without_branch_still_link_to_main(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REF_TYPE", "branch")
    monkeypatch.setenv("GITHUB_REF_NAME", "muszynsk/publish-docs")
    plugin = _configured_plugin(tmp_path)

    rendered = plugin.on_page_markdown("Page", _page("index.md"), None, None)

    assert "https://github.example.test/team/docs/blob/main/documentation/index.md" in rendered
    assert ">Edit/Comment on GitHub</a>" in rendered


def test_auto_branch_build_links_to_the_branch_it_was_built_from(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REF_TYPE", "branch")
    monkeypatch.setenv("GITHUB_REF_NAME", "muszynsk/publish-docs")
    plugin = _configured_plugin(tmp_path, branch="auto")

    rendered = plugin.on_page_markdown("Page", _page("index.md"), None, None)

    assert "https://github.example.test/team/docs/blob/muszynsk/publish-docs/documentation/index.md" in rendered
    assert ">Edit/Comment on GitHub</a>" in rendered


def test_auto_tag_build_is_marked_frozen_and_links_to_main(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.0")
    plugin = _configured_plugin(tmp_path, branch="auto")

    rendered = plugin.on_page_markdown("Page", _page("index.md"), None, None)

    assert "https://github.example.test/team/docs/blob/main/documentation/index.md" in rendered
    assert (
        "This documentation version is frozen with tag v1.2.0. "
        "Click to comment on or edit the version on main</a>"
    ) in rendered


def test_explicit_branch_option_overrides_the_build_ref(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.0")
    plugin = _configured_plugin(tmp_path, branch="release")

    rendered = plugin.on_page_markdown("Page", _page("index.md"), None, None)

    assert "/blob/release/documentation/index.md" in rendered
    assert "frozen" not in rendered


def test_local_auto_build_detects_the_checked_out_branch(tmp_path, monkeypatch):
    _clear_ref_env(monkeypatch)
    subprocess.run(["git", "init", "-q", "-b", "feature/local-docs", str(tmp_path)], check=True)
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.test", "-C", str(tmp_path),
                    "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    plugin = GitHubLinksPlugin()
    plugin.load_config({"repo_url": "https://github.example.test/team/docs", "docs_dir": "docs", "branch": "auto"})
    plugin.on_config(SimpleNamespace(config_file_path=str(tmp_path / "mkdocs.yml")))

    rendered = plugin.on_page_markdown("Page", _page("index.md"), None, None)

    assert "/blob/feature/local-docs/docs/index.md" in rendered
