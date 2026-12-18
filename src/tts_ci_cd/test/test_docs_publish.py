import json
from pathlib import Path

import pytest
from git import Actor, GitCommandError, Repo

from tts_ci_cd.docs_publish import publish, sync


pytestmark = pytest.mark.unreviewed_ai

AUTHOR = Actor("test", "test@example.test")


def _commit_on(repo, branch, path, text):
    repo.git.checkout("-B", branch)
    (Path(repo.working_dir) / path).parent.mkdir(parents=True, exist_ok=True)
    (Path(repo.working_dir) / path).write_text(text)
    repo.index.add([path])
    return repo.index.commit("commit on " + branch, author=AUTHOR, committer=AUTHOR)


@pytest.fixture
def remotes(tmp_path):
    bare = Repo.init(tmp_path / "remote.git", bare=True)
    work = Repo.init(tmp_path / "work")
    work.git.symbolic_ref("HEAD", "refs/heads/main")
    _commit_on(work, "main", "README.md", "hello")
    work.create_remote("origin", str(tmp_path / "remote.git")).push("main")
    return bare, work


@pytest.fixture
def site(tmp_path):
    def make(name, text="page"):
        path = tmp_path / "sites" / name
        path.mkdir(parents=True)
        (path / "index.html").write_text(text)
        return path
    return make


def _pages(bare, tmp_path):
    checkout = tmp_path / "pages-check"
    Repo.clone_from(bare.git_dir, checkout, branch="gh-pages")
    return checkout


def test_publish_creates_gh_pages_with_folder_manifest_and_index(remotes, site, tmp_path, monkeypatch):
    bare, work = remotes
    monkeypatch.chdir(work.working_dir)

    publish(site("main"), "branch", "main", title="Demo docs")

    pages = _pages(bare, tmp_path)
    manifest = json.loads((pages / "manifest.json").read_text())
    assert manifest["main"]["ref"] == "main"
    assert (pages / "main" / "index.html").exists()
    assert (pages / ".nojekyll").exists()
    assert 'href="main/"' in (pages / "index.html").read_text()


def test_publish_prunes_folders_for_branches_deleted_on_the_remote(remotes, site, tmp_path, monkeypatch):
    bare, work = remotes
    monkeypatch.chdir(work.working_dir)
    _commit_on(work, "feature/x", "x.md", "x")
    work.remotes.origin.push("feature/x")
    publish(site("feature-x"), "branch", "feature/x")
    work.git.checkout("main")
    work.remotes.origin.push(":feature/x")

    removed = publish(site("main"), "branch", "main")

    pages = _pages(bare, tmp_path)
    assert removed == ["feature-x"]
    assert not (pages / "feature-x").exists()
    assert "feature/x" not in (pages / "index.html").read_text()


def test_ignored_refs_are_not_published(remotes, site, tmp_path, monkeypatch):
    bare, work = remotes
    monkeypatch.chdir(work.working_dir)
    (Path(work.working_dir) / "ci").mkdir()
    (Path(work.working_dir) / "ci" / "docs_ignore_refs.txt").write_text("# legacy\nold-*\n")

    removed = publish(site("old-branch"), "branch", "old-branch")

    assert removed == []
    with pytest.raises(GitCommandError):
        Repo.clone_from(bare.git_dir, tmp_path / "check", branch="gh-pages")


def test_folders_outside_the_manifest_are_left_alone(remotes, site, tmp_path, monkeypatch):
    bare, work = remotes
    monkeypatch.chdir(work.working_dir)
    seed = Repo.init(tmp_path / "seed")
    (Path(seed.working_dir) / "legacy").mkdir()
    (Path(seed.working_dir) / "legacy" / "index.html").write_text("old")
    seed.index.add(["legacy/index.html"])
    seed.git.symbolic_ref("HEAD", "refs/heads/gh-pages")
    seed.index.commit("legacy", author=AUTHOR, committer=AUTHOR)
    seed.git.push(bare.git_dir, "HEAD:gh-pages")

    publish(site("main"), "branch", "main")

    assert (_pages(bare, tmp_path) / "legacy" / "index.html").read_text() == "old"


def test_refuses_to_prune_when_the_remote_has_no_refs(remotes, site, tmp_path, monkeypatch):
    bare, work = remotes
    empty = Repo.init(tmp_path / "empty.git", bare=True)
    work.remotes.origin.set_url(empty.git_dir)
    monkeypatch.chdir(work.working_dir)

    with pytest.raises(RuntimeError):
        publish(site("main"), "branch", "main")


def test_sync_prunes_deleted_branch_and_refreshes_index_without_building(remotes, site, tmp_path, monkeypatch):
    bare, work = remotes
    monkeypatch.chdir(work.working_dir)
    _commit_on(work, "feature/x", "x.md", "x")
    work.remotes.origin.push("feature/x")
    publish(site("feature-x"), "branch", "feature/x")
    publish(site("main"), "branch", "main")
    work.git.checkout("main")
    work.remotes.origin.push(":feature/x")

    removed = sync("Demo docs")

    pages = _pages(bare, tmp_path)
    assert removed == ["feature-x"]
    assert not (pages / "feature-x").exists()
    assert "feature-x" not in json.loads((pages / "manifest.json").read_text())
    assert "feature/x" not in (pages / "index.html").read_text()
    assert (pages / "main" / "index.html").exists()


def test_sync_does_not_push_when_nothing_changed(remotes, site, tmp_path, monkeypatch):
    bare, work = remotes
    monkeypatch.chdir(work.working_dir)
    publish(site("main"), "branch", "main", title="Demo docs")
    before = Repo(bare.git_dir).heads["gh-pages"].commit.hexsha

    removed = sync("Demo docs")

    assert removed == []
    assert Repo(bare.git_dir).heads["gh-pages"].commit.hexsha == before


def test_sync_does_nothing_when_gh_pages_does_not_exist(remotes, monkeypatch):
    bare, work = remotes
    monkeypatch.chdir(work.working_dir)

    assert sync("Demo docs") == []
    assert "gh-pages" not in [head.name for head in bare.heads]
