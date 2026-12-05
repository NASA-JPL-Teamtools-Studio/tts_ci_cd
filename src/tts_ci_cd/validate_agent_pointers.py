"""
Validate agent pointer conventions for a repo, or across the TTS workspace.

Per-repo checks (run with --repo):
- docs/agents/README.md exists
- It contains the required 5 fields: Issue tracker, Adapts, Triage labels, Domain context, Ownership
- AGENTS.md links to docs/agents/README.md
- No legacy docs/agents/{issue-tracker,domain,triage-labels}.md remain
- No ## Agent skills block in AGENTS.md

Without --repo, every in-scope repo under WORKSPACE_ROOT is checked.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

WORKSPACE_ROOT = Path("/Users/muszynsk/projects/tt_studio/dev")

POINTER = "docs/agents/README.md"
REQUIRED_FIELDS = ["Issue tracker:", "Adapts:", "Triage labels:", "Domain context:", "Ownership:"]
LEGACY_FILES = ["issue-tracker.md", "domain.md", "triage-labels.md"]


def is_in_scope(rel: str) -> bool:
    name = Path(rel).name
    if re.match(r"^tts_[a-z0-9_]+$", name):
        return True
    m = re.match(r"^([a-z0-9_]+)_([a-z0-9_]+)$", name)
    if m:
        mission, lib = m.groups()
        core_name = f"tts_{lib}"
        if (WORKSPACE_ROOT / "tts_core" / core_name).exists():
            return True
    return False


def _row(check, ok, detail):
    """Return one check result as a dict."""
    return {"check": check, "ok": ok, "detail": detail}


def check_repo(repo_path):
    """Run every per-repo check and return one result row per check."""
    repo = Path(repo_path)
    agents_dir = repo / "docs" / "agents"
    readme = agents_dir / "README.md"
    agents_md = repo / "AGENTS.md"
    agents_text = agents_md.read_text() if agents_md.exists() else None
    rows = []

    rows.append(_row("Pointer file exists", readme.exists(), POINTER if readme.exists() else POINTER + " missing"))

    if readme.exists():
        content = readme.read_text()
        missing = [f for f in REQUIRED_FIELDS if f not in content]
        rows.append(_row("Required fields", not missing,
                         "all five present" if not missing else "missing: " + ", ".join(missing)))
    else:
        rows.append(_row("Required fields", False, "no " + POINTER))

    if agents_text is None:
        rows.append(_row("AGENTS.md links to pointer", False, "AGENTS.md missing"))
    else:
        linked = POINTER in agents_text
        rows.append(_row("AGENTS.md links to pointer", linked,
                         "links to " + POINTER if linked else "no link to " + POINTER))

    legacy_block = agents_text is not None and re.search(r"^## Agent skills", agents_text, re.M) is not None
    rows.append(_row("No legacy Agent skills block", not legacy_block,
                     "clean" if not legacy_block else "## Agent skills block present in AGENTS.md"))

    legacy = [f for f in LEGACY_FILES if (agents_dir / f).exists()]
    rows.append(_row("No legacy pointer files", not legacy,
                     "clean" if not legacy else "present: " + ", ".join(legacy)))
    return rows


def validate_repo(repo_path, rel):
    """Return the failing detail strings for a repo, for the workspace report."""
    return [r["detail"] for r in check_repo(repo_path) if not r["ok"]]


def _workspace_report():
    repos = []
    for root, dirs, _ in Path(WORKSPACE_ROOT).walk():
        if (Path(root) / ".git").exists():
            repo_path = Path(root)
            rel = str(repo_path.relative_to(WORKSPACE_ROOT))
            if is_in_scope(rel):
                repos.append((repo_path, rel))
            dirs[:] = []
    ok = True
    for repo_path, rel in sorted(repos, key=lambda x: x[1]):
        issues = validate_repo(repo_path, rel)
        if issues:
            ok = False
            print(f"[FAIL] {rel}")
            for i in issues:
                print(f"  - {i}")
        else:
            print(f"[OK] {rel}")
    return 0 if ok else 1


def main(argv=None):
    """Run the checks for --repo, or the workspace report when --repo is omitted. Returns an exit code."""
    parser = argparse.ArgumentParser(description="Validate docs/agents pointer conventions.")
    parser.add_argument("--repo", help="check one repo at this path instead of the workspace")
    parser.add_argument("--json", help="with --repo, also write the check rows to this file")
    args = parser.parse_args(argv)
    if not args.repo:
        return _workspace_report()
    rows = check_repo(args.repo)
    if args.json:
        with open(args.json, "w") as handle:
            json.dump(rows, handle, indent=2)
    for r in rows:
        print("[{}] {}: {}".format("OK" if r["ok"] else "FAIL", r["check"], r["detail"]))
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
