"""Publish a built MkDocs site to gh-pages, one folder per branch or tag, with a root index.

A manifest records which folder belongs to which ref. Each publish removes folders
whose ref no longer exists on the remote, and leaves alone folders that are not in
the manifest. Refs matched by ci/docs_ignore_refs.txt are never published or indexed.
"""

import argparse
import fnmatch
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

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


def folder_for(ref_name):
    return ref_name.replace("/", "-")


def read_ignore_patterns(ignore_file):
    if not ignore_file.exists():
        return []
    lines = [line.strip() for line in ignore_file.read_text().splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def is_ignored(name, patterns):
    return name == PAGES_BRANCH or any(fnmatch.fnmatch(name, pattern) for pattern in patterns)


def remote_refs(remote):
    heads, tags = set(), set()
    for line in Git().ls_remote("--heads", "--tags", remote).splitlines():
        ref = line.split("\t")[1]
        if ref.startswith("refs/heads/"):
            heads.add(ref[len("refs/heads/"):])
        elif ref.startswith("refs/tags/"):
            tags.add(ref[len("refs/tags/"):].replace("^{}", ""))
    return heads, tags


def prune(pages, manifest, live, patterns):
    removed = []
    for folder, entry in list(manifest.items()):
        if is_ignored(entry["ref"], patterns) or entry["ref"] in live:
            continue
        shutil.rmtree(pages / folder, ignore_errors=True)
        del manifest[folder]
        removed.append(folder)
    return removed


def render_index(title, manifest, patterns):
    entries = [(folder, entry) for folder, entry in manifest.items() if not is_ignored(entry["ref"], patterns)]
    items = {"branch": [], "tag": []}
    for folder, entry in sorted(entries, key=lambda item: item[1]["ref"], reverse=True):
        items[entry["type"]].append(
            '<li><a href="{}/">{}</a> (published {})</li>'.format(folder, entry["ref"], entry["published"])
        )
    return INDEX_TEMPLATE.format(
        title=title, branches="".join(items["branch"]), tags="".join(items["tag"])
    )


def publish(site, ref_type, ref_name, remote="origin", ignore_file=IGNORE_FILE, title=None):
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


def main(argv=None):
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
