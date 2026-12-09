"""Print pages to PDF after the build, for a real download link.

A page with `pdf: <name>.pdf` in its front matter is printed by headless
Chrome, through the print stylesheet, to <name>.pdf next to its
index.html; main.html links to it. Set CHROME_PATH if Chrome is not found.
Without Chrome the build only warns, except in CI (the CI environment
variable is set), where it fails rather than deploy a dead link.
"""

import functools
import logging
import os
import platform
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from mkdocs.config.defaults import MkDocsConfig
from mkdocs.exceptions import PluginError
from mkdocs.structure.files import Files
from mkdocs.structure.pages import Page

log = logging.getLogger("mkdocs.hooks.pdf")

CHROME_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "chrome",
)
CHROME_APPS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)

# Site paths (e.g. "cv/") and PDF names of the pages to print in this build.
_targets: dict[str, str] = {}


def pdf_name(meta: Mapping[str, Any]) -> str | None:
    """The PDF file name a page asks for, validated."""
    name = meta.get("pdf")
    if name is None:
        return None
    if (
        not isinstance(name, str)
        or not name.endswith(".pdf")
        or "/" in name
        or "\\" in name
    ):
        raise PluginError(f"pdf: must be a file name ending in .pdf, got {name!r}")
    return name


def find_chrome() -> str | None:
    if path := os.environ.get("CHROME_PATH"):
        return path
    for name in CHROME_NAMES:
        if path := shutil.which(name):
            return path
    return next((app for app in CHROME_APPS if Path(app).exists()), None)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass


@contextmanager
def serve(directory: Path) -> Generator[str]:
    """Serve `directory` on a free local port; yields the base URL."""
    handler = functools.partial(_QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


def print_pdf(chrome: str, url: str, output: Path) -> None:
    """Print `url` to `output` with headless Chrome, offline except for 127.0.0.1."""
    with tempfile.TemporaryDirectory() as profile:
        command = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile}",
            # No analytics or other outside requests while printing.
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            "--no-pdf-header-footer",
            f"--print-to-pdf={output}",
            url,
        ]
        if platform.system() == "Linux":
            # CI runners lack the user namespaces Chrome's sandbox needs.
            command.insert(1, "--no-sandbox")
        result = subprocess.run(
            command, check=False, capture_output=True, text=True, timeout=120
        )
    if result.returncode != 0 or not output.exists() or output.stat().st_size == 0:
        raise PluginError(
            f"Chrome could not print {url}: {result.stderr.strip()[-500:]}"
        )


def on_pre_build(config: MkDocsConfig) -> None:
    _targets.clear()


def on_page_markdown(
    markdown: str, page: Page, config: MkDocsConfig, files: Files
) -> str:
    if name := pdf_name(page.meta):
        _targets[page.url] = name
    return markdown


def on_post_build(config: MkDocsConfig) -> None:
    if not _targets:
        return
    chrome = find_chrome()
    if chrome is None:
        message = "Chrome not found (set CHROME_PATH), PDFs not built: " + ", ".join(
            _targets.values()
        )
        if os.environ.get("CI"):
            raise PluginError(message)
        log.warning(message)
        return
    site_dir = Path(config.site_dir)
    with serve(site_dir) as base_url:
        for page_url, name in _targets.items():
            output = site_dir / page_url / name
            print_pdf(chrome, base_url + page_url, output)
            log.info("Printed %s", output.relative_to(site_dir))
