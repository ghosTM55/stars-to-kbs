"""Configuration loading for stars-to-kbs."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import TypeVar
import tomllib

DEFAULT_NOTE_NAME = "GitHub Stars Index.md"
APP_CONFIG_DIR = "stars-to-kbs"
SUPPORTED_AGENTS = {"codex", "claude", "hermes", "none"}


def default_config_path() -> Path:
    """Return the default per-user config file path under $HOME/.config."""
    return Path.home() / ".config" / APP_CONFIG_DIR / "config.toml"


def resolve_kbs_note_path(path_value: str | Path) -> Path:
    """Resolve a configured KBS path to the final Markdown note path."""
    path = Path(path_value).expanduser()
    if path.suffix.lower() == ".md":
        return path
    return path / DEFAULT_NOTE_NAME


T = TypeVar("T")


def _section(data: dict, name: str, model: type[T]) -> T:
    values = data.get(name, {})
    if not isinstance(values, dict):
        raise ValueError(f"Config section [{name}] must be a table")
    defaults = {f.name: f.default for f in fields(model)}
    unknown = values.keys() - defaults.keys()
    if unknown:
        raise ValueError(f"Unknown config key(s) in [{name}]: {', '.join(sorted(unknown))}")
    for key, value in values.items():
        is_path = isinstance(defaults[key], Path)
        expected = str if is_path else type(defaults[key])
        if type(value) is not expected:
            raise ValueError(f"{name}.{key} must be {expected.__name__}")
        if (is_path or key in {"path", "language", "token_env"}) and not value.strip():
            raise ValueError(f"{name}.{key} cannot be empty")
        if is_path:
            values[key] = Path(value).expanduser()
    return model(**values)


@dataclass(slots=True)
class GitHubConfig:
    username: str = ""
    token_env: str = "GH_TOKEN"
    include_readme: bool = False
    max_repos: int = 0


@dataclass(slots=True)
class AgentConfig:
    provider: str = "none"
    batch_size: int = 20
    language: str = "zh-CN"
    timeout_seconds: int = 900
    max_retries: int = 2
    include_private: bool = False
    cache_tag: str = ""


@dataclass(slots=True)
class KbsConfig:
    path: str = "output"

    @property
    def note_path(self) -> Path:
        return resolve_kbs_note_path(self.path)


@dataclass(slots=True)
class OutputConfig:
    cache_dir: Path = Path(".cache")
    work_dir: Path = Path(".work")


@dataclass(slots=True)
class Config:
    github: GitHubConfig
    agent: AgentConfig
    kbs: KbsConfig
    output: OutputConfig

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        config_path = Path(path).expanduser() if path is not None else default_config_path()
        data = {}
        if path is not None or config_path.exists():
            data = tomllib.loads(config_path.read_text(encoding="utf-8"))

        top_unknown = sorted(set(data) - {"github", "agent", "kbs", "output"})
        if top_unknown:
            raise ValueError(f"Unknown config section(s): {', '.join(top_unknown)}")

        config = cls(
            github=_section(data, "github", GitHubConfig),
            agent=_section(data, "agent", AgentConfig),
            kbs=_section(data, "kbs", KbsConfig),
            output=_section(data, "output", OutputConfig),
        )
        config.validate()
        return config

    def validate(self) -> None:
        if self.github.username == "YOUR_GITHUB_USERNAME":
            raise ValueError("Clear github.username or specify the authenticated account")
        if self.kbs.path.startswith("/absolute/path/to/"):
            raise ValueError("Replace the placeholder kbs.path with a real path")
        if self.github.max_repos < 0:
            raise ValueError("github.max_repos must be >= 0")
        if self.agent.batch_size <= 0:
            raise ValueError("agent.batch_size must be > 0")
        if self.agent.timeout_seconds <= 0:
            raise ValueError("agent.timeout_seconds must be > 0")
        if not 0 <= self.agent.max_retries <= 5:
            raise ValueError("agent.max_retries must be between 0 and 5")
        provider = self.agent.provider.lower()
        if provider not in SUPPORTED_AGENTS:
            raise ValueError(f"agent.provider must be one of: {', '.join(sorted(SUPPORTED_AGENTS))}")
        self.agent.provider = provider
