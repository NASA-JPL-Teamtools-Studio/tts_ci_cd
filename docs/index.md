# tts_ci_cd

Shared CI/CD tooling for Teamtools Studio repositories.

## Pages

- [Agent skills](agents/README.md): per-repo instance data for agent skills.
- [API reference](reference/docs_publish.md): generated from the source docstrings by mkdocstrings.

## Building the docs

Built HTML is never committed to a branch. `site/` is gitignored.

```
mkdocs build --strict --site-dir site
```

CI runs the build and then `tts-docs-publish` on every push that changes the docs, which publishes the site to `gh-pages` under the branch's folder.
