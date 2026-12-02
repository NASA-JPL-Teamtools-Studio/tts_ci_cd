"""MkDocs plugin for adding source repository links to rendered pages."""

from mkdocs.config import config_options
from mkdocs.plugins import BasePlugin


class GitHubLinksPlugin(BasePlugin):
    """Append a configurable GitHub source link to each rendered MkDocs page."""

    config_scheme = (
        ("repo_url", config_options.Type(str, required=True)),
        ("branch", config_options.Type(str, default="main")),
        ("docs_dir", config_options.Type(str, default="docs")),
        ("link_text", config_options.Type(str, default="Edit/Comment on GitHub")),
    )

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
            self.config["branch"],
            self.config["docs_dir"].strip("/"),
            source_path,
        )
        return '{}\n\n---\n\n<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>\n'.format(
            markdown,
            url,
            self.config["link_text"],
        )
