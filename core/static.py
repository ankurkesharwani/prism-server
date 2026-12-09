"""Serves the built React app (frontend/dist), with single-page-app fallback."""

import mimetypes
import os

# Shown instead of the web UI if `npm run build` hasn't been run yet.
NOT_BUILT_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>TagDLNA</title>
<style>body{font:16px/1.5 system-ui,sans-serif;background:#111316;color:#e7e9ec;max-width:640px;margin:60px auto;padding:0 16px}
code{background:#1a1d22;padding:2px 6px;border-radius:6px}</style></head><body>
<h1>The web UI hasn't been built yet</h1>
<p>The DLNA server is running and players can already use it. To use the web page, build the frontend once:</p>
<p><code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code></p>
<p>Then reload this page. (Looked in: <code>%s</code>)</p>
</body></html>"""


class StaticFiles:
    def __init__(self, web_root):
        self.root = os.path.realpath(web_root)

    @property
    def available(self):
        """True once the frontend has been built."""
        return os.path.isfile(os.path.join(self.root, "index.html"))

    def resolve(self, url_path):
        """(file path, content type, cache-control header) for a URL path, or None for 404.

        Unknown paths without a file extension get index.html, so the React app
        can handle them itself; a missing asset (a path with an extension) is a real 404.
        """
        relative = url_path.lstrip("/")
        if relative:
            full_path = os.path.realpath(os.path.join(self.root, *relative.split("/")))
            # realpath resolves "..", so this check stops requests escaping the web folder.
            inside_root = full_path == self.root or full_path.startswith(self.root + os.sep)
            if inside_root and os.path.isfile(full_path):
                return full_path, self._content_type(full_path), self._cache_control(relative)
            if "." in relative.rsplit("/", 1)[-1]:
                return None
        index_path = os.path.join(self.root, "index.html")
        return index_path, "text/html; charset=utf-8", "no-cache"

    @staticmethod
    def _content_type(path):
        content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in (
                "application/javascript", "application/json", "image/svg+xml"):
            content_type += "; charset=utf-8"
        return content_type

    @staticmethod
    def _cache_control(relative_path):
        # Vite puts files in assets/ with a hash of their content in the name
        # (index-f7kjXky3.js), so they never change and can be cached forever.
        # index.html must always be re-checked so new builds are picked up.
        if relative_path.startswith("assets/"):
            return "public, max-age=31536000, immutable"
        return "no-cache"
