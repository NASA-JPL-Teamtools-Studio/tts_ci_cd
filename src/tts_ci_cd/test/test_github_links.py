from types import SimpleNamespace

import pytest

from tts_ci_cd.documentation.mkdocs_plugins.github_links import GitHubLinksPlugin


pytestmark = pytest.mark.unreviewed_ai


def _configured_plugin():
    plugin = GitHubLinksPlugin()
    errors, warnings = plugin.load_config(
        {
            "repo_url": "https://github.example.test/team/docs///",
            "branch": "release",
            "docs_dir": "/documentation/",
            "link_text": "Review this page",
        }
    )
    assert not errors
    assert not warnings
    return plugin


def _page(source_path):
    return SimpleNamespace(file=SimpleNamespace(src_path=source_path))


def test_page_link_normalizes_configured_url_parts_and_uses_link_text():
    plugin = _configured_plugin()

    rendered = plugin.on_page_markdown("Page content", _page("guide/start.md"), None, None)

    assert (
        '<a href="https://github.example.test/team/docs/blob/release/documentation/guide/start.md" '
        'target="_blank" rel="noopener noreferrer">Review this page</a>'
    ) in rendered


def test_render_hook_preserves_source_prefix_and_is_deterministic():
    plugin = _configured_plugin()
    source = "# Heading\n\nExisting content"

    first = plugin.on_page_markdown(source, _page("index.md"), None, None)
    second = plugin.on_page_markdown(source, _page("index.md"), None, None)

    assert first.startswith(source)
    assert first == second
