"""MkDocs plugin that adds a version dropdown to each rendered page.

Sites published by ``tts-docs-publish`` live in one folder per branch or tag under
the gh-pages root, next to a ``manifest.json`` that lists those folders. This plugin
injects a small script and style into every page. The script reads the manifest and
lets readers jump to the same page under another published ref. If that page doesn't
exist there, the reader lands on that ref's index.
"""

import html
import json

from mkdocs.config import config_options
from mkdocs.plugins import BasePlugin


PAGE_URL_META = "tts-page-url"

STYLE = """<style>
.tts-version-selector { margin: 0.75em 0.809em; }
.tts-version-selector label { display: block; font-size: 80%; color: #d9d9d9; margin-bottom: 0.25em; }
.tts-version-selector select { width: 100%; }
</style>
"""

SCRIPT = """<script>
(function () {
  var meta = document.querySelector('meta[name="%(meta)s"]');
  var mount = document.querySelector('.wy-side-nav-search');
  if (!meta || !mount || typeof fetch !== 'function') return;
  var pageUrl = meta.getAttribute('content');
  var path = window.location.pathname;
  if (pageUrl && path.slice(-pageUrl.length) !== pageUrl) return;
  var refBase = pageUrl ? path.slice(0, path.length - pageUrl.length) : path;
  var parts = refBase.replace(/\\/$/, '').split('/');
  var currentFolder = parts.pop();
  var rootUrl = parts.join('/') + '/';

  function semverKey(ref) {
    var m = /^v(\\d+)\\.(\\d+)\\.(\\d+)$/.exec(ref);
    return m ? [+m[1], +m[2], +m[3]] : null;
  }
  function compareRefs(a, b) {
    if (a.type !== b.type) return a.type === 'branch' ? -1 : 1;
    if (a.type === 'branch') return a.ref.localeCompare(b.ref);
    var ka = semverKey(a.ref), kb = semverKey(b.ref);
    if (ka && kb) {
      for (var i = 0; i < 3; i++) if (ka[i] !== kb[i]) return kb[i] - ka[i];
      return 0;
    }
    if (ka) return -1;
    if (kb) return 1;
    return a.ref.localeCompare(b.ref);
  }

  fetch(rootUrl + 'manifest.json').then(function (response) {
    if (!response.ok) throw new Error('no manifest');
    return response.json();
  }).then(function (manifest) {
    var folders = Object.keys(manifest).sort(function (a, b) {
      return compareRefs(manifest[a], manifest[b]);
    });
    if (folders.indexOf(currentFolder) === -1) return;

    var wrapper = document.createElement('div');
    wrapper.className = 'tts-version-selector';
    var label = document.createElement('label');
    label.textContent = %(label)s;
    var select = document.createElement('select');
    select.setAttribute('aria-label', %(label)s);
    folders.forEach(function (folder) {
      var option = document.createElement('option');
      option.value = folder;
      option.textContent = manifest[folder].ref;
      option.selected = folder === currentFolder;
      select.appendChild(option);
    });
    select.addEventListener('change', function () {
      var folder = select.value;
      var indexUrl = rootUrl + folder + '/';
      var target = indexUrl + pageUrl;
      fetch(target, { method: 'HEAD' }).then(function (response) {
        window.location.href = response.ok ? target : indexUrl;
      }, function () {
        window.location.href = indexUrl;
      });
    });
    wrapper.appendChild(label);
    wrapper.appendChild(select);
    mount.appendChild(wrapper);
  }).catch(function () {});
})();
</script>
"""


class VersionSelectorPlugin(BasePlugin):
    """Inject a version dropdown into every page for sites published with tts-docs-publish.

    The dropdown reads ``manifest.json`` from the site root, one level above the page's
    own ref folder. Outside a published site, the manifest is missing and the dropdown
    doesn't appear. Enable it in ``mkdocs.yml``::

        plugins:
          - search
          - tts-version-selector:
              label: Version
    """

    config_scheme = (("label", config_options.Type(str, default="Version")),)

    def on_post_page(self, output, page, config):
        """Add the page's URL and the dropdown script to the rendered HTML.

        Args:
            output: Rendered HTML for the page.
            page: MkDocs page being rendered. Its ``url`` is relative to the site root.
            config: Active MkDocs configuration.

        Returns:
            str: HTML with the page URL in the head and the dropdown script and style before ``</body>``.
        """
        meta = '<meta name="{}" content="{}">'.format(PAGE_URL_META, html.escape(page.url, quote=True))
        label = json.dumps(self.config["label"]).replace("<", "\\u003c")
        script = SCRIPT % {"meta": PAGE_URL_META, "label": label}
        output = output.replace("</head>", meta + "</head>", 1)
        return output.replace("</body>", STYLE + script + "</body>", 1)
