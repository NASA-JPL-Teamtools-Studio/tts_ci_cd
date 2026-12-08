from types import SimpleNamespace

import pytest

from tts_ci_cd.documentation.mkdocs_plugins.version_selector import VersionSelectorPlugin


pytestmark = pytest.mark.unreviewed_ai

PAGE_HTML = "<html><head><title>T</title></head><body><p>x</p></body></html>"


def _plugin(**options):
    plugin = VersionSelectorPlugin()
    errors, warnings = plugin.load_config(options)
    assert not errors
    assert not warnings
    return plugin


def _render(plugin, page_url, html=PAGE_HTML):
    return plugin.on_post_page(html, SimpleNamespace(url=page_url), config=None)


def test_page_url_is_written_into_head():
    rendered = _render(_plugin(), "mission_system/sis/")
    assert '<meta name="tts-page-url" content="mission_system/sis/"></head>' in rendered


def test_root_page_has_empty_page_url():
    rendered = _render(_plugin(), "")
    assert '<meta name="tts-page-url" content=""></head>' in rendered


def test_page_url_is_html_escaped():
    rendered = _render(_plugin(), 'odd"<page>/')
    assert 'content="odd&quot;&lt;page&gt;/"' in rendered


def test_script_and_style_are_inserted_once_before_body_end():
    rendered = _render(_plugin(), "")
    assert rendered.count("<script>") == 1
    assert rendered.count("<style>") == 1
    assert rendered.index("<script>") < rendered.index("</body>")
    assert rendered.endswith("</body></html>")


def test_script_reads_manifest_from_root_and_mounts_in_sidebar():
    rendered = _render(_plugin(), "")
    assert "manifest.json" in rendered
    assert ".wy-side-nav-search" in rendered


def test_default_label_is_version():
    rendered = _render(_plugin(), "")
    assert 'label.textContent = "Version";' in rendered


def test_custom_label_is_used_in_script():
    rendered = _render(_plugin(label="Branch"), "")
    assert 'label.textContent = "Branch";' in rendered


def test_label_cannot_close_the_script_tag():
    rendered = _render(_plugin(label="</script><b>x</b>"), "")
    assert "</script><b>" not in rendered
    assert "\\u003c/script>" in rendered
