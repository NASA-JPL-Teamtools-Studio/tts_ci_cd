"""Publish a built MkDocs site to gh-pages, one folder per branch or tag, with a root index.

This command only publishes. It doesn't build the site. The nominal way to run it is a
GitHub Action that builds with `mkdocs build --strict` and then calls this command. See
the `publish_docs.yml` workflow in any TTS repo that has docs, such as oco2_events or
tts_events, for an example.

Publishing does the following, in order:

1. Reads the live branch and tag names from the remote. If none are found, it stops
   without changing anything.
2. Clones gh-pages (or creates it if the remote doesn't have it yet).
3. Reads manifest.json from the gh-pages branch. The file isn't kept in source repos. The
   first publish creates it, and every publish rewrites it. If it's missing, the manifest
   starts empty.
4. Prunes folders whose ref no longer exists on the remote. Folders that aren't in the
   manifest are left alone, so sites published before this command existed are safe.
5. Replaces this ref's folder with the new site and records it in the manifest.
6. Rewrites the root index.html. It redirects to the highest vX.Y.Z release, or to main
   if there are no releases. Without either, it links every live ref that isn't ignored.
7. Commits and pushes gh-pages as the github-actions bot.

Refs matched by ci/docs_ignore_refs.txt are never published, pruned, or indexed. The
gh-pages branch itself is always ignored.
"""

import argparse
import fnmatch
import html
import json
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from git import Git, Repo


PAGES_BRANCH = "gh-pages"
MANIFEST = "manifest.json"
IGNORE_FILE = Path("ci/docs_ignore_refs.txt")
BOT_IDENTITY = {
    "GIT_AUTHOR_NAME": "github-actions[bot]",
    "GIT_AUTHOR_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "github-actions[bot]",
    "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
}

INDEX_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
</head>
<body>
    <h1>{title}</h1>
    <h2>Branches</h2>
    <ul>{branches}</ul>
    <h2>Tags</h2>
    <ul>{tags}</ul>
</body>
</html>
"""


REDIRECT_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta http-equiv="refresh" content="0; url={url}">
    <link rel="canonical" href="{url}">
    <title>{title}</title>
</head>
<body>
    <p>Redirecting to <a href="{url}">{url}</a>.</p>
</body>
</html>
"""

SEMVER = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def semver_key(ref_name: str) -> Optional[Tuple[int, int, int]]:
    """Return the (major, minor, patch) tuple for a vX.Y.Z name, or None for anything else.

    Args:
        ref_name: Branch or tag name.

    Returns:
        tuple[int, int, int] | None: The version numbers, or None if the name isn't a
        plain vX.Y.Z (so dev and rc tags return None).
    """
    match = SEMVER.match(ref_name)
    return tuple(int(part) for part in match.groups()) if match else None


def folder_for(ref_name: str) -> str:
    """Return the gh-pages folder name for a branch or tag.

    Args:
        ref_name: Branch or tag name, which may contain slashes.

    Returns:
        str: The name with "/" replaced by "-", so it's a single folder.
    """
    return ref_name.replace("/", "-")


def read_ignore_patterns(ignore_file: Path) -> List[str]:
    """Read the ignore patterns from a file, one fnmatch pattern per line.

    Blank lines and lines starting with "#" are skipped.

    Args:
        ignore_file: Path to the ignore file. A missing file means no patterns.

    Returns:
        list[str]: The patterns, in file order.
    """
    if not ignore_file.exists():
        return []
    lines = [line.strip() for line in ignore_file.read_text().splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def is_ignored(name: str, patterns: Iterable[str]) -> bool:
    """Return whether a branch or tag name is excluded from publishing.

    The gh-pages branch is always ignored.

    Args:
        name: Branch or tag name to check.
        patterns: fnmatch patterns from the ignore file.

    Returns:
        bool: True if the name is gh-pages or matches any pattern.
    """
    return name == PAGES_BRANCH or any(fnmatch.fnmatch(name, pattern) for pattern in patterns)


def remote_refs(remote: str) -> Tuple[Set[str], Set[str]]:
    """List the branch and tag names on a remote.

    Args:
        remote: Remote URL or name, passed straight to `git ls-remote`.

    Returns:
        tuple[set[str], set[str]]: Branch names and tag names. Peeled tag entries
        (ending in ^{}) are folded into their tag name.

    Raises:
        git.exc.GitCommandError: If the remote can't be reached.
    """
    heads, tags = set(), set()
    for line in Git().ls_remote("--heads", "--tags", remote).splitlines():
        ref = line.split("\t")[1]
        if ref.startswith("refs/heads/"):
            heads.add(ref[len("refs/heads/"):])
        elif ref.startswith("refs/tags/"):
            tags.add(ref[len("refs/tags/"):].replace("^{}", ""))
    return heads, tags


def prune(pages: Path, manifest: Dict[str, Dict[str, str]], live: Set[str], patterns: List[str]) -> List[str]:
    """Remove folders whose ref is gone from the remote.

    Entries are removed from the manifest as well as from disk. Ignored refs are kept.

    Args:
        pages: Path to the gh-pages checkout.
        manifest: Dict mapping folder name to {"ref", "type", "published"}. Modified in place.
        live: Set of branch and tag names that still exist on the remote.
        patterns: fnmatch patterns for refs that must never be pruned.

    Returns:
        list[str]: Names of the folders that were removed.
    """
    removed = []
    for folder, entry in list(manifest.items()):
        if is_ignored(entry["ref"], patterns) or entry["ref"] in live:
            continue
        shutil.rmtree(pages / folder, ignore_errors=True)
        del manifest[folder]
        removed.append(folder)
    return removed


def render_index(title: str, manifest: Dict[str, Dict[str, str]], patterns: List[str]) -> str:
    """Render the root index.html.

    Redirects to the highest vX.Y.Z tag. Without one, redirects to main. Without either,
    lists every published, non-ignored ref: branches first, then tags, each group in reverse
    name order.

    Args:
        title: Page title and heading.
        manifest: Dict mapping folder name to {"ref", "type", "published"}.
        patterns: fnmatch patterns for refs to leave out of the index.

    Returns:
        str: The complete HTML document.
    """
    entries = [(folder, entry) for folder, entry in manifest.items() if not is_ignored(entry["ref"], patterns)]
    releases = [(semver_key(entry["ref"]), folder) for folder, entry in entries if entry["type"] == "tag" and semver_key(entry["ref"])]
    target = max(releases)[1] if releases else next((folder for folder, entry in entries if entry["ref"] == "main"), None)
    if target:
        url = html.escape(target + "/")
        return REDIRECT_TEMPLATE.format(title=html.escape(title), url=url)
    items = {"branch": [], "tag": []}
    for folder, entry in sorted(entries, key=lambda item: item[1]["ref"], reverse=True):
        items[entry["type"]].append(
            '<li><a href="{}/">{}</a> (published {})</li>'.format(folder, entry["ref"], entry["published"])
        )
    return INDEX_TEMPLATE.format(
        title=title, branches="".join(items["branch"]), tags="".join(items["tag"])
    )


def publish(site: Path, ref_type: str, ref_name: str, remote: str = "origin", ignore_file: Path = IGNORE_FILE, title: Optional[str] = None) -> List[str]:
    """Publish a built site to its folder on gh-pages and prune deleted refs.

    Nothing is written to the remote if the ref is ignored or the publish fails before
    the commit. The site must already be built, for example with `mkdocs build`.

    Args:
        site: Path to the built site directory to publish.
        ref_type: "branch" or "tag". Used to group the ref in the index.
        ref_name: Branch or tag name. Its folder is `folder_for(ref_name)`.
        remote: Name of a remote in the current repository (found by searching upward
            from the working directory).
        ignore_file: Path to the ignore file, relative to the working directory.
        title: Heading for the root index page. Defaults to the ref name.

    Returns:
        list[str]: Names of the folders pruned during this publish. Empty if the ref
        was ignored.

    Raises:
        RuntimeError: If the remote reports no branches or tags, so pruning would
            delete everything.
        git.exc.GitCommandError: If the remote can't be reached or the push fails.
    """
    patterns = read_ignore_patterns(Path(ignore_file))
    if is_ignored(ref_name, patterns):
        return []
    remote_url = Repo(".", search_parent_directories=True).remote(remote).url
    live_heads, live_tags = remote_refs(remote_url)
    live = live_heads | live_tags
    if not live:
        raise RuntimeError("remote reported no refs; refusing to prune")
    with tempfile.TemporaryDirectory() as tmp:
        pages = Path(tmp)
        if PAGES_BRANCH in live_heads:
            Repo.clone_from(remote_url, pages, branch=PAGES_BRANCH, depth=1)
        else:
            repo = Repo.init(pages)
            repo.git.symbolic_ref("HEAD", "refs/heads/" + PAGES_BRANCH)
        manifest_path = pages / MANIFEST
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        removed = prune(pages, manifest, live, patterns)
        folder = folder_for(ref_name)
        shutil.rmtree(pages / folder, ignore_errors=True)
        shutil.copytree(str(site), str(pages / folder))
        manifest[folder] = {
            "ref": ref_name,
            "type": ref_type,
            "published": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        (pages / "index.html").write_text(render_index(title or ref_name, manifest, patterns))
        (pages / ".nojekyll").touch()
        repo = Repo(pages)
        repo.git.add("-A")
        with repo.git.custom_environment(**BOT_IDENTITY):
            repo.git.commit("--allow-empty", "-m", "Publish docs for {}; prune {}".format(folder, ", ".join(removed) or "nothing"))
            repo.git.push(remote_url, "HEAD:" + PAGES_BRANCH)
    return removed


def sync(title: str, remote: str = "origin", ignore_file: Path = IGNORE_FILE) -> List[str]:
    """Prune docs for deleted refs and rewrite the root index, without building a site.

    Dropdowns read manifest.json when a page loads, so updating the manifest refreshes them
    everywhere. Commits and pushes gh-pages only if something changed. Does nothing if
    gh-pages doesn't exist yet.

    Args:
        title: Heading for the root index page.
        remote: Name of a remote in the current repository.
        ignore_file: Path to the ignore file, relative to the working directory.

    Returns:
        list[str]: Names of the folders pruned. Empty if nothing changed.

    Raises:
        RuntimeError: If the remote reports no branches or tags, so pruning would
            delete everything.
        git.exc.GitCommandError: If the remote can't be reached or the push fails.
    """
    patterns = read_ignore_patterns(Path(ignore_file))
    remote_url = Repo(".", search_parent_directories=True).remote(remote).url
    live_heads, live_tags = remote_refs(remote_url)
    live = live_heads | live_tags
    if not live:
        raise RuntimeError("remote reported no refs; refusing to prune")
    if PAGES_BRANCH not in live_heads:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        pages = Path(tmp)
        Repo.clone_from(remote_url, pages, branch=PAGES_BRANCH, depth=1)
        manifest_path = pages / MANIFEST
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        removed = prune(pages, manifest, live, patterns)
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        (pages / "index.html").write_text(render_index(title, manifest, patterns))
        repo = Repo(pages)
        repo.git.add("-A")
        if not repo.git.status("--porcelain"):
            return removed
        with repo.git.custom_environment(**BOT_IDENTITY):
            repo.git.commit("-m", "Sync docs index; prune {}".format(", ".join(removed) or "nothing"))
            repo.git.push(remote_url, "HEAD:" + PAGES_BRANCH)
    return removed


def sync_main(argv: Optional[List[str]] = None) -> None:
    """Command-line entry point for `tts-docs-sync`.

    Options:
        --title: Heading for the root index page. Required.
        --remote: Remote to sync. Defaults to "origin".
        --ignore-file: Ignore patterns file. Defaults to ci/docs_ignore_refs.txt.
    """
    parser = argparse.ArgumentParser(description="Prune gh-pages docs for deleted refs and refresh the root index.")
    parser.add_argument("--title", required=True, help="heading for the root index page")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--ignore-file", default=str(IGNORE_FILE))
    args = parser.parse_args(argv)
    removed = sync(args.title, args.remote, Path(args.ignore_file))
    print("Pruned: " + ", ".join(removed) if removed else "Nothing to prune")


def main(argv: Optional[List[str]] = None) -> None:
    """Command-line entry point for `tts-docs-publish`.

    Args:
        argv: Argument list to parse. Defaults to sys.argv when None.

    Options:
        --site: Built site directory. Defaults to "site".
        --ref-type: "branch" or "tag". Required.
        --ref-name: Branch or tag name. Required.
        --remote: Remote to publish to. Defaults to "origin".
        --ignore-file: Ignore patterns file. Defaults to ci/docs_ignore_refs.txt.
        --title: Heading for the root index page. Defaults to the ref name.
    """
    parser = argparse.ArgumentParser(description="Publish a built MkDocs site to gh-pages.")
    parser.add_argument("--site", default="site", help="built MkDocs site directory")
    parser.add_argument("--ref-type", required=True, choices=["branch", "tag"])
    parser.add_argument("--ref-name", required=True)
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--ignore-file", default=str(IGNORE_FILE))
    parser.add_argument("--title", default=None, help="title for the root index page")
    args = parser.parse_args(argv)
    removed = publish(Path(args.site), args.ref_type, args.ref_name, args.remote, Path(args.ignore_file), args.title)
    if removed:
        print("Pruned: " + ", ".join(removed))
    print("Published {} to {}/".format(args.ref_name, folder_for(args.ref_name)))


if __name__ == "__main__":
    main()
