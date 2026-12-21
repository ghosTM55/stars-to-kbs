from pathlib import Path

import pytest

from stars_to_kbs.cli import main
from stars_to_kbs.github_api import GitHubStarsClient
from stars_to_kbs.models import Repository, Snapshot


def repository(number, **values):
    name = values.pop("full_name", f"owner/repo{number}")
    defaults = dict(description=f"Tool {number}", stars=number, private=False, language="Python")
    defaults.update(values)
    return Repository(full_name=name, html_url=f"https://github.com/{name}", id=number, **defaults)


def explanation(key):
    return {
        "id": key,
        "category": "dev",
        "summary": "Parse files",
        "why": "Streaming",
        "use_case": "Large files",
    }


@pytest.fixture
def snapshot():
    return Snapshot([repository(1), repository(2)], "alice", 17, 0, "2026-12-01T12:00:00+00:00")


@pytest.fixture
def cli(tmp_path, monkeypatch, snapshot):
    monkeypatch.chdir(tmp_path)
    config = Path("config.toml")
    config.write_text('[github]\nusername="alice"\n[kbs]\npath="notes/index.md"\n')

    def fetch(self, max_repos, include_readme):
        return Snapshot(
            snapshot.repos[: max_repos or None],
            snapshot.login,
            snapshot.user_id,
            max_repos,
            snapshot.fetched_at,
        )

    monkeypatch.setattr(GitHubStarsClient, "from_env_or_gh", lambda *args: GitHubStarsClient("test"))
    monkeypatch.setattr(GitHubStarsClient, "fetch_starred", fetch)
    return lambda *args: main(["--config", str(config), *args])
