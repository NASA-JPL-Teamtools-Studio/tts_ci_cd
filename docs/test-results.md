# Test results and audits

The latest test results and audits for `main` are published alongside the docs, under `test_artifacts/main/`:

- [Test reports and audits for main](../../test_artifacts/main/)

The index page there links the pytest HTML reports for each Python version, the coverage report, the bandit security report, the pip-audit report, and the machine-readable results.

## Other results

- **Pull requests:** each PR's reports are published to `test_artifacts/pr-<number>/`. The PR comment links to that folder.
- **Releases:** each published release gets a `test-reports-<tag>.tar.gz` asset, and a results table is added to its release notes.
