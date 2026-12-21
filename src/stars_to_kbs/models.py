"""The fetch snapshot and the five fields an agent may supply."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
import re

from .storage import digest, read_json


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class Repository:
    full_name: str
    html_url: str
    description: str = ""
    language: str = ""
    topics: list[str] = field(default_factory=list)
    stars: int = 0
    archived: bool = False
    readme_excerpt: str = ""
    id: int | None = None
    private: bool = True  # missing visibility must never opt a repository into AI

    def __post_init__(self):
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", self.full_name):
            raise ValueError("Invalid repository name")
        if self.html_url != f"https://github.com/{self.full_name}":
            raise ValueError(f"Unexpected repository URL for {self.full_name}")
        if type(self.stars) is not int or self.stars < 0:
            raise ValueError("Invalid star count")
        if not all(isinstance(v, str) for v in (self.language, self.description, self.readme_excerpt)):
            raise ValueError("Invalid repository metadata")
        if not isinstance(self.topics, list) or not all(isinstance(t, str) for t in self.topics):
            raise ValueError("Invalid repository topics")
        if self.id is not None and (type(self.id) is not int or self.id <= 0):
            raise ValueError("Invalid repository ID")

    @property
    def key(self) -> str:
        return str(self.id or self.full_name)

    @classmethod
    def from_github_star(cls, item: dict) -> Repository:
        repo = item.get("repo", item)
        return cls(
            full_name=repo["full_name"],
            html_url=repo.get("html_url") or f"https://github.com/{repo['full_name']}",
            id=repo.get("id"),
            private=repo.get("private") is not False or repo.get("visibility", "public") != "public",
            description=repo.get("description") or "",
            language=repo.get("language") or "",
            topics=repo.get("topics") or [],
            stars=repo["stargazers_count"],
            archived=bool(repo.get("archived")),
        )

    @classmethod
    def from_dict(cls, data: dict) -> Repository:
        return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in data})


@dataclass(frozen=True)
class Snapshot:
    repos: list[Repository]
    login: str
    user_id: int
    limit: int
    fetched_at: str

    def __post_init__(self):
        if not re.fullmatch(r"[\w.-]+", self.login) or type(self.user_id) is not int or self.user_id < 0:
            raise ValueError("Invalid snapshot identity")
        if type(self.limit) is not int or self.limit < 0 or not self.fetched_at:
            raise ValueError("Invalid snapshot scope")
        if self.user_id and datetime.fromisoformat(self.fetched_at).utcoffset() is None:
            raise ValueError("Snapshot timestamp needs a timezone")
        if self.user_id and any(not repo.id for repo in self.repos):
            raise ValueError("Missing GitHub repository ID")
        for keys in ([r.key for r in self.repos], [r.full_name.lower() for r in self.repos]):
            if len(set(keys)) != len(keys):
                raise ValueError("Duplicate repository in snapshot, fetch again")

    @property
    def fingerprint(self) -> str:
        return digest(asdict(self))

    @classmethod
    def load(cls, path: Path) -> Snapshot:
        data = read_json(path)
        if isinstance(data, list):
            # v1 caches have no verified account, visibility or fetch scope.
            return cls([Repository.from_dict(d) for d in data], "unknown", 0, 0, "unknown")
        return cls(
            [Repository.from_dict(d) for d in data["repos"]],
            data["login"],
            data["user_id"],
            data["limit"],
            data["fetched_at"],
        )


@dataclass(frozen=True)
class Entry:
    id: str
    category: str
    summary: str
    why: str
    use_case: str
