import io
import json
from typing import Any

import pytest
import yaml

from hooks import projects
from hooks.projects import (
    PROJECTS_FILE,
    Project,
    build_projects,
    fetch_repos,
    split_pinned,
)


def repo(name: str, **fields: Any) -> dict[str, Any]:
    return {
        "name": name,
        "html_url": f"https://github.com/someone/{name}",
        "description": f"{name} from GitHub",
        "stargazers_count": 0,
        "pushed_at": "2025-01-01T00:00:00Z",
        "archived": False,
    } | fields


def test_github_data_fills_in_what_the_entry_leaves_out() -> None:
    repos = {"tool": repo("tool", stargazers_count=7, archived=True)}

    [project] = build_projects([{"repo": "tool"}], repos)

    assert project == Project(
        title="tool",
        url="https://github.com/someone/tool",
        description="tool from GitHub",
        repo="tool",
        repo_url="https://github.com/someone/tool",
        stars=7,
        updated="2025-01-01T00:00:00Z",
        archived=True,
    )


def test_entry_overrides_title_url_and_description() -> None:
    entry = {
        "repo": "tool",
        "title": "Tool",
        "url": "https://example.com/tool/",
        "description": "Mine.",
    }

    [project] = build_projects([entry], {"tool": repo("tool")})

    assert (project.title, project.url, project.description) == (
        "Tool",
        "https://example.com/tool/",
        "Mine.",
    )
    assert project.repo_url == "https://github.com/someone/tool"
    assert project.domain == "example.com"


def test_repo_names_match_case_insensitively() -> None:
    [project] = build_projects(
        [{"repo": "LeTour"}], {"letour": repo("LeTour", stargazers_count=115)}
    )

    assert project.stars == 115


def test_sorted_by_last_push_newest_first_undated_last() -> None:
    entries = [
        {"repo": "old"},
        {"title": "No repo", "url": "https://example.com", "description": "Static."},
        {"repo": "new"},
    ]
    repos = {
        "old": repo("old", pushed_at="2023-05-01T00:00:00Z"),
        "new": repo("new", pushed_at="2026-05-01T00:00:00Z"),
    }

    assert [p.title for p in build_projects(entries, repos)] == [
        "new",
        "old",
        "No repo",
    ]


def test_without_github_data_entries_keep_their_own_fields() -> None:
    [project] = build_projects([{"repo": "tool", "description": "Mine."}], None)

    assert project.repo_url == "https://github.com/tool"
    assert project.description == "Mine."
    assert project.stars is None and project.updated is None


def test_unknown_repo_is_an_error() -> None:
    with pytest.raises(ValueError, match="'typo'"):
        build_projects([{"repo": "typo"}], {"tool": repo("tool")})


def test_entry_without_repo_needs_title_url_and_description() -> None:
    with pytest.raises(ValueError, match="description, url"):
        build_projects([{"title": "Lonely"}], None)


def test_domain_drops_www() -> None:
    assert (
        Project(title="t", url="https://www.example.com/x", description="").domain
        == "example.com"
    )


def test_projects_file_is_valid() -> None:
    data = yaml.safe_load(PROJECTS_FILE.read_text())

    assert isinstance(data["user"], str)
    all_projects = build_projects(data["projects"], None)
    assert len(all_projects) == len(data["projects"])
    pinned, rest = split_pinned(data["pinned"], all_projects)
    assert len(pinned) == len(data["pinned"])
    assert len(pinned) + len(rest) == len(all_projects)


def test_pinned_keep_the_given_order_and_leave_the_rest_sorted() -> None:
    all_projects = build_projects(
        [{"repo": "a"}, {"repo": "B"}, {"repo": "c"}, {"repo": "d"}],
        {
            "a": repo("a", pushed_at="2026-04-01T00:00:00Z"),
            "b": repo("b", pushed_at="2026-03-01T00:00:00Z"),
            "c": repo("c", pushed_at="2026-02-01T00:00:00Z"),
            "d": repo("d", pushed_at="2026-01-01T00:00:00Z"),
        },
    )

    pinned, rest = split_pinned(["c", "b"], all_projects)

    assert [p.repo for p in pinned] == ["c", "B"]  # names match case-insensitively
    assert [p.repo for p in rest] == ["a", "d"]


def test_pinned_repo_must_be_a_project() -> None:
    all_projects = build_projects([{"repo": "a"}], {"a": repo("a")})

    with pytest.raises(ValueError, match="missing"):
        split_pinned(["a", "missing"], all_projects)


def test_fetch_repos_pages_through_results_and_skips_forks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = {
        1: [repo(f"r{i}") for i in range(99)] + [repo("fork", fork=True)],
        2: [repo("last")],
    }
    requested: list[str] = []

    def fake_urlopen(request: Any, timeout: float) -> io.BytesIO:
        requested.append(request.full_url)
        page = int(request.full_url.rsplit("page=", 1)[1])
        batch = [{"fork": False} | r for r in pages[page]]
        return io.BytesIO(json.dumps(batch).encode())

    monkeypatch.setattr(projects.urllib.request, "urlopen", fake_urlopen)

    repos = fetch_repos("someone")

    assert len(requested) == 2
    assert "fork" not in repos and "last" in repos and len(repos) == 100
    assert set(repos["last"]) == set(projects.REPO_FIELDS)
