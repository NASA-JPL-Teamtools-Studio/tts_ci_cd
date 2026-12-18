import pytest

from tts_ci_cd.docs_publish import render_index, semver_key


pytestmark = pytest.mark.unreviewed_ai


def _entry(ref, ref_type="tag"):
    return {"ref": ref, "type": ref_type, "published": "2026-01-01"}


def _redirect_target(html_text):
    return html_text.split('url=', 1)[1].split('"', 1)[0]


def test_semver_key_accepts_only_plain_vxyz():
    assert semver_key("v0.10.0") == (0, 10, 0)
    assert semver_key("v1.0.0-rc1") is None
    assert semver_key("v1.0") is None
    assert semver_key("dev") is None


def test_index_redirects_to_highest_semver_release():
    manifest = {
        "main": _entry("main", "branch"),
        "v0.9.0": _entry("v0.9.0"),
        "v0.10.0": _entry("v0.10.0"),
        "v1.0.0-rc1": _entry("v1.0.0-rc1"),
        "dev": _entry("dev"),
    }

    assert _redirect_target(render_index("Docs", manifest, [])) == "v0.10.0/"


def test_index_skips_ignored_releases_when_choosing_latest():
    manifest = {"v0.9.0": _entry("v0.9.0"), "v0.10.0": _entry("v0.10.0")}

    assert _redirect_target(render_index("Docs", manifest, ["v0.10.0"])) == "v0.9.0/"


def test_index_redirects_to_main_when_there_are_no_releases():
    manifest = {"main": _entry("main", "branch"), "feature-x": _entry("feature/x", "branch")}

    assert _redirect_target(render_index("Docs", manifest, [])) == "main/"


def test_index_lists_branches_before_tags_when_nothing_to_redirect_to():
    manifest = {
        "feature-x": _entry("feature/x", "branch"),
        "stable": _entry("stable"),
        "beta": _entry("beta"),
    }
    page = render_index("Docs", manifest, [])

    assert "http-equiv" not in page
    assert page.index("feature/x") < page.index("stable") < page.index("beta")
