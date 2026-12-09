"""Data for the projects page: projects.yml, enriched with GitHub stats.

Every page whose front matter says `template: projects.html` gets a
`projects` list in its template context. Descriptions, stars and the date
of the last push come from one paginated call to the GitHub API, cached for
an hour in .cache/ so `mkdocs serve` does not hit the rate limit. Set
GITHUB_TOKEN to authenticate (the deploy workflow does).
"""

import json
import logging
import os
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

import yaml
from mkdocs.config.defaults import MkDocsConfig
from mkdocs.exceptions import PluginError
from mkdocs.structure.nav import Navigation
from mkdocs.structure.pages import Page
from mkdocs.utils.templates import TemplateContext

ROOT = Path(__file__).resolve().parent.parent
PROJECTS_FILE = ROOT / "projects.yml"
CACHE_DIR = ROOT / ".cache"
CACHE_SECONDS = 3600
TEMPLATE = "projects.html"
REPO_FIELDS = (
    "name",
    "html_url",
    "description",
    "stargazers_count",
    "pushed_at",
    "archived",
)

log = logging.getLogger("mkdocs.hooks.projects")

Repo = dict[str, Any]


@dataclass(frozen=True)
class Project:
    title: str
    url: str
    description: str
    repo: str | None = None
    repo_url: str | None = None
    stars: int | None = None
    updated: str | None = None  # ISO 8601 time of the last push
    archived: bool = False

    @property
    def domain(self) -> str:
        host = urlsplit(self.url).hostname or ""
        return host.removeprefix("www.")


def build_projects(
    entries: list[dict[str, Any]], repos: dict[str, Repo] | None
) -> list[Project]:
    """Merge projects.yml entries with GitHub repo data, most recently updated first.

    `repos` maps lower-case repo names to GitHub API repo objects; None means
    the stats are unavailable, and entries keep only what projects.yml says.
    """
    projects: list[Project] = []
    for entry in entries:
        name = entry.get("repo")
        if name is None:
            missing = {"title", "url", "description"} - entry.keys()
            if missing:
                raise ValueError(
                    f"Project without repo needs {', '.join(sorted(missing))}: {entry}"
                )
            projects.append(
                Project(
                    title=entry["title"],
                    url=entry["url"],
                    description=entry["description"],
                )
            )
            continue

        repo: Repo = {}
        if repos is not None:
            if name.lower() not in repos:
                raise ValueError(f"No public, non-fork repo named {name!r} on GitHub")
            repo = repos[name.lower()]
        repo_url = repo.get("html_url") or f"https://github.com/{name}"
        projects.append(
            Project(
                title=entry.get("title") or name,
                url=entry.get("url") or repo_url,
                description=entry.get("description") or repo.get("description") or "",
                repo=name,
                repo_url=repo_url,
                stars=repo.get("stargazers_count"),
                updated=repo.get("pushed_at"),
                archived=bool(repo.get("archived")),
            )
        )
    # ISO 8601 strings sort chronologically; projects without a date go last.
    return sorted(projects, key=lambda p: p.updated or "", reverse=True)


def split_pinned(
    names: list[str], projects: list[Project]
) -> tuple[list[Project], list[Project]]:
    """The projects of the repos in `names` (in that order), and the rest."""
    by_repo = {p.repo.lower(): p for p in projects if p.repo}
    unknown = [name for name in names if name.lower() not in by_repo]
    if unknown:
        raise ValueError(f"pinned repos not under projects: {', '.join(unknown)}")
    pinned = [by_repo[name.lower()] for name in names]
    return pinned, [p for p in projects if p not in pinned]


def fetch_repos(user: str) -> dict[str, Repo]:
    """All public, non-fork repos of `user`, keyed by lower-case name."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "personal-website-build",
    }
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"

    repos: dict[str, Repo] = {}
    page = 1
    while True:
        url = f"https://api.github.com/users/{user}/repos?type=owner&per_page=100&page={page}"
        with urllib.request.urlopen(
            urllib.request.Request(url, headers=headers), timeout=30
        ) as response:
            batch: list[Repo] = json.load(response)
        repos.update(
            {
                repo["name"].lower(): {key: repo[key] for key in REPO_FIELDS}
                for repo in batch
                if not repo["fork"]
            }
        )
        if len(batch) < 100:
            return repos
        page += 1


def cached_repos(user: str) -> dict[str, Repo] | None:
    """fetch_repos with an hour-long disk cache; a stale cache beats no data."""
    cache = CACHE_DIR / f"github-repos-{user}.json"
    if cache.exists() and time.time() - cache.stat().st_mtime < CACHE_SECONDS:
        return json.loads(cache.read_text())
    try:
        repos = fetch_repos(user)
    except OSError as error:  # URLError and HTTPError included
        if os.environ.get("CI"):
            raise PluginError(
                f"Could not fetch GitHub repos for the projects page: {error}"
            ) from error
        if cache.exists():
            log.warning("GitHub API unavailable (%s), using cached repo data", error)
            return json.loads(cache.read_text())
        log.warning("GitHub API unavailable (%s), projects page has no stats", error)
        return None
    CACHE_DIR.mkdir(exist_ok=True)
    cache.write_text(json.dumps(repos))
    return repos


def load_projects() -> tuple[list[Project], list[Project]]:
    """The pinned projects (in projects.yml order), then the rest (newest first)."""
    data = yaml.safe_load(PROJECTS_FILE.read_text())
    try:
        projects = build_projects(data["projects"], cached_repos(data["user"]))
        return split_pinned(data.get("pinned") or [], projects)
    except ValueError as error:
        raise PluginError(f"{PROJECTS_FILE.name}: {error}") from error


def on_page_context(
    context: TemplateContext, page: Page, config: MkDocsConfig, nav: Navigation
) -> TemplateContext:
    if page.meta.get("template") == TEMPLATE:
        # TemplateContext only declares MkDocs' own keys; templates accept any.
        extra = cast(dict[str, Any], context)
        extra["pinned"], extra["projects"] = load_projects()
    return context
