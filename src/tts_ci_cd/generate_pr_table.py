"""Collect per-Python-version CI results and render them as a PR results table.

`collect` reads one version's reports and writes summary-<version>.json. `render` reads
every summary, writes the markdown table to the job summary, and upserts the PR comment.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from defusedxml import ElementTree as ET
from pathlib import Path

MARKER = "<!-- tts-pr-table -->"
DEFAULT_VERSIONS = "3.6,3.7,3.8,3.9,3.10,3.11,3.12,3.13,3.14,3.15"
EMOJI = {"green": "🟢", "yellow": "🟡", "red": "🔴", "grey": "⚪"}
LEGEND = "🟢 pass · 🟡 warning · 🔴 fail · ⚪ not run"


def status_for_tests(tests):
    """Return the color for a tests summary: red on failure, yellow on skips, else green."""
    if tests is None:
        return "grey"
    if tests["failed"]:
        return "red"
    return "yellow" if tests["skipped"] else "green"


def status_for_coverage(coverage):
    """Return the color for a coverage summary: green at 85%+, yellow at 70%+, else red."""
    if coverage is None:
        return "grey"
    if coverage["percent"] >= 85:
        return "green"
    return "yellow" if coverage["percent"] >= 70 else "red"


def status_for_bandit(bandit):
    """Return the color for a bandit summary: red on any high, yellow on any medium, else green."""
    if bandit is None:
        return "grey"
    if bandit["high"]:
        return "red"
    return "yellow" if bandit["medium"] else "green"


def status_for_pip_audit(pip_audit):
    """Return the color for a pip-audit summary: red on any vulnerability, else green."""
    if pip_audit is None:
        return "grey"
    return "red" if pip_audit["vulnerabilities"] else "green"


def read_junit(path):
    """Count passed, skipped, and failed tests across every testsuite in a JUnit XML file."""
    suites = list(ET.parse(str(path)).getroot().iter("testsuite"))
    tests = sum(int(s.get("tests", 0)) for s in suites)
    failed = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    return {"passed": tests - failed - skipped, "skipped": skipped, "failed": failed}


def read_coverage(path):
    """Return the total line coverage percentage from a Cobertura XML file."""
    rate = ET.parse(str(path)).getroot().get("line-rate")
    return {"percent": round(float(rate) * 100, 2)}


def read_bandit(path):
    """Count bandit findings by severity from a bandit JSON report."""
    severities = [r["issue_severity"].upper() for r in json.loads(Path(path).read_text())["results"]]
    return {level: severities.count(level.upper()) for level in ("high", "medium", "low")}


def read_pip_audit(path):
    """Count known vulnerabilities across all dependencies in a pip-audit JSON report."""
    data = json.loads(Path(path).read_text())
    dependencies = data if isinstance(data, list) else data["dependencies"]
    return {"vulnerabilities": sum(len(d.get("vulns", [])) for d in dependencies)}


def _if_present(path, reader):
    """Return reader(path) if the report exists and parses, else None (rendered as not run)."""
    if not path.exists():
        return None
    try:
        return reader(path)
    except (ValueError, KeyError, TypeError, ET.ParseError):
        return None


def collect(python_version, machine_dir):
    """Build the summary dict for one Python version from the reports in machine_dir."""
    d = Path(machine_dir)
    v = python_version
    return {
        "python": v,
        "tests": _if_present(d / "results-{}.xml".format(v), read_junit),
        "coverage": _if_present(d / "coverage-{}.xml".format(v), read_coverage),
        "bandit": _if_present(d / "security-results-{}.json".format(v), read_bandit),
        "pip_audit": _if_present(d / "security-audit-{}.json".format(v), read_pip_audit),
    }


def _cell(text, status, url):
    """Return one table cell: a color emoji, the text, and a link to its report."""
    label = "{} {}".format(EMOJI[status], text)
    return "[{}]({})".format(label, url)


def _row(version, summary, base):
    """Return the markdown row for one Python version, or an all-not-run row if it has no summary."""
    if summary is None:
        return "| **{}** | ⚪ | ⚪ | ⚪ | ⚪ |".format(version)
    t, c, b, p = summary["tests"], summary["coverage"], summary["bandit"], summary["pip_audit"]
    cells = [
        _cell("{passed} passed / {skipped} skipped / {failed} failed".format(**t) if t else "not run",
              status_for_tests(t), "{}/html/report-{}.html".format(base, version)),
        _cell("{:.1f}%".format(c["percent"]) if c else "not run",
              status_for_coverage(c), "{}/html/coverage-html-{}/index.html".format(base, version)),
        _cell("{high} high / {medium} medium / {low} low".format(**b) if b else "not run",
              status_for_bandit(b), "{}/html/security-report-{}.html".format(base, version)),
        _cell("{vulnerabilities} vulnerabilities".format(**p) if p else "not run",
              status_for_pip_audit(p), "{}/html/security-audit-{}.html".format(base, version)),
    ]
    return "| **{}** | {} |".format(version, " | ".join(cells))


def render_table(summaries, versions, report_base_url):
    """Render the full markdown results table, marker first, for the given versions in order."""
    lines = [
        MARKER,
        "### 🧪 Python CI/CD Results",
        "",
        "| Version | Tests | Coverage | Bandit | pip-audit |",
        "|:---|:---:|:---:|:---:|:---:|",
    ]
    lines.extend(_row(v, summaries.get(v), report_base_url) for v in versions)
    lines.extend(["", LEGEND])
    return "\n".join(lines)


def render_standards_table(rows):
    """Render the agentic-standards checks as a table with one row per check."""
    lines = ["### 📋 Agentic standards", "", "| Check | Status | Detail |", "|:---|:---:|:---|"]
    lines.extend("| {} | {} | {} |".format(r["check"], EMOJI["green" if r["ok"] else "red"], r["detail"]) for r in rows)
    return "\n".join(lines)


def load_summaries(summary_dir, versions):
    """Map each version to its summary dict, or None if its summary file is absent."""
    d = Path(summary_dir)
    result = {}
    for v in versions:
        path = d / "summary-{}.json".format(v)
        result[v] = json.loads(path.read_text()) if path.exists() else None
    return result


def run_gh(args):
    """Run the gh CLI and return its stdout; raises CalledProcessError with stderr on failure."""
    return subprocess.run(["gh"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True, universal_newlines=True).stdout


def _body_file(body):
    """Write body to a temporary markdown file and return its path."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
    handle.write(body)
    handle.close()
    return handle.name


def upsert_comment(repo, pr_number, body, gh=run_gh):
    """Edit the PR comment carrying MARKER if one exists, otherwise post a new comment with body."""
    path = _body_file(body)
    try:
        pages = json.loads(gh(["api", "--paginate", "--slurp", "repos/{}/issues/{}/comments".format(repo, pr_number)]))
        comments = [c for page in pages for c in page]
        existing = next((c for c in comments if MARKER in c.get("body", "")), None)
        if existing:
            gh(["api", "-X", "PATCH", "repos/{}/issues/comments/{}".format(repo, existing["id"]), "-F", "body=@" + path])
        else:
            gh(["pr", "comment", str(pr_number), "--repo", repo, "--body-file", path])
    finally:
        os.remove(path)


def main(argv=None):
    """Entry point for tts-pr-table: runs the collect or render subcommand."""
    parser = argparse.ArgumentParser(description="Collect per-version CI results and render the PR results table.")
    sub = parser.add_subparsers(dest="command")

    c = sub.add_parser("collect", help="Write summary-<python>.json from one version's reports")
    c.add_argument("python_version")
    c.add_argument("machine_dir")

    r = sub.add_parser("render", help="Render the table to the job summary and the PR comment")
    r.add_argument("summary_dir")
    r.add_argument("--versions", default=DEFAULT_VERSIONS)
    r.add_argument("--report-base-url", required=True)
    r.add_argument("--step-summary", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    r.add_argument("--repo")
    r.add_argument("--pr", type=int)
    r.add_argument("--standards", help="JSON rows from validate_agent_pointers --json, rendered as a second table")

    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    if args.command == "collect":
        summary = collect(args.python_version, args.machine_dir)
        (Path(args.machine_dir) / "summary-{}.json".format(args.python_version)).write_text(json.dumps(summary, indent=2))
        return 0

    versions = [v.strip() for v in args.versions.split(",") if v.strip()]
    table = render_table(load_summaries(args.summary_dir, versions), versions, args.report_base_url)
    if args.standards:
        table += "\n\n" + render_standards_table(json.loads(Path(args.standards).read_text()))
    if args.step_summary:
        with open(args.step_summary, "a") as handle:
            handle.write(table + "\n")
    if args.repo and args.pr:
        try:
            upsert_comment(args.repo, args.pr, table)
        except (subprocess.CalledProcessError, OSError) as exc:
            detail = getattr(exc, "stderr", "") or exc
            print("warning: could not update PR comment ({}); job summary was still written".format(detail.strip() if isinstance(detail, str) else detail), file=sys.stderr)
    if not args.step_summary:
        print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
