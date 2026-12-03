"""MkDocs plugin for adding source repository links to rendered pages."""

import os
import subprocess

from mkdocs.config import config_options
from mkdocs.plugins import BasePlugin


DEFAULT_BRANCH = "main"


def _git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def _build_ref(cwd):
    ref_type = os.environ.get("GITHUB_REF_TYPE")
    ref_name = os.environ.get("GITHUB_REF_NAME")
    if ref_type and ref_name:
        return ref_type, ref_name
    tag = _git(cwd, "describe", "--tags", "--exact-match")
    if tag:
        return "tag", tag
    branch = _git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    return "branch", branch if branch and branch != "HEAD" else DEFAULT_BRANCH


class GitHubLinksPlugin(BasePlugin):
    """Append a configurable GitHub source link to each rendered MkDocs page.

    With ``branch: auto``, branch builds link to the branch they were built from,
    and tag builds are frozen: they link to the default branch and say which tag
    the page is frozen at. Any other ``branch`` value pins every link to that branch.
    """

    config_scheme = (
        ("repo_url", config_options.Type(str, required=True)),
        ("branch", config_options.Type(str, default=DEFAULT_BRANCH)),
        ("docs_dir", config_options.Type(str, default="docs")),
        ("link_text", config_options.Type(str, default="Edit/Comment on GitHub")),
        (
            "frozen_link_text",
            config_options.Type(
                str,
                default="This documentation version is frozen with tag {tag}. "
                "Click to comment on or edit the version on {branch}",
            ),
        ),
    )

    def on_config(self, config):
        """Resolve which branch and link text this build should use.

        Args:
            config: Active MkDocs configuration, used to locate the checkout.

        Returns:
            config: The unchanged MkDocs configuration.
        """
        if self.config["branch"] != "auto":
            self.link_ref, self.link_text = self.config["branch"], self.config["link_text"]
            return config
        cwd = os.path.dirname(config.config_file_path) or "."
        ref_type, ref_name = _build_ref(cwd)
        if ref_type == "tag":
            self.link_ref = DEFAULT_BRANCH
            self.link_text = self.config["frozen_link_text"].format(tag=ref_name, branch=DEFAULT_BRANCH)
        else:
            self.link_ref, self.link_text = ref_name, self.config["link_text"]
        return config

    def on_page_markdown(self, markdown, page, config, files):
        """Append the current page's repository link to its rendered Markdown.

        Args:
            markdown: Markdown content for the current page.
            page: MkDocs page whose source path identifies the repository file.
            config: Active MkDocs configuration.
            files: Collection of files included in the MkDocs build.

        Returns:
            str: Markdown with an HTML source link appended.
        """
        source_path = page.file.src_path
        url = "{}/blob/{}/{}/{}".format(
            self.config["repo_url"].rstrip("/"),
            self.link_ref,
            self.config["docs_dir"].strip("/"),
            source_path,
        )
        return '{}\n\n---\n\n<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>\n'.format(
            markdown,
            url,
            self.link_text,
        )
