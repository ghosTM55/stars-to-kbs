"""Fetch a verified, paginated GitHub Stars snapshot."""

from dataclasses import replace
import json
import os
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import __version__
from .models import Repository, Snapshot, now

GITHUB_API = "https://api.github.com"


class GitHubStarsClient:
    def __init__(self, token: str, username: str = ""):
        self.token = token
        self.username = username

    @classmethod
    def from_env_or_gh(cls, token_env: str = "GH_TOKEN", username: str = ""):
        token = os.environ.get(token_env, "")
        if not token:
            try:
                token = subprocess.check_output(
                    ["gh", "auth", "token"], text=True, stderr=subprocess.DEVNULL, timeout=15
                ).strip()
            except (OSError, subprocess.SubprocessError):
                pass
        if not token:
            raise RuntimeError(f"Set {token_env} or sign in with gh auth login")
        return cls(token, username)

    def _request(self, url: str, accept: str, limit: int = -1):
        req = Request(
            url,
            headers={
                "Accept": accept,
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": f"stars-to-kbs/{__version__}",
                "Authorization": f"Bearer {self.token}",
            },
        )
        for attempt in range(3):
            wait = 2**attempt
            try:
                with urlopen(req, timeout=45) as response:
                    return response.read(limit), {k.lower(): v for k, v in response.headers.items()}
            except HTTPError as exc:
                exc.close()
                headers = {k.lower(): v for k, v in exc.headers.items()}
                if exc.code == 404 and limit > 0:
                    return b"", {}
                rate = exc.code == 429 or (
                    exc.code == 403
                    and (headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers)
                )
                if rate:
                    delay = headers.get("retry-after", "")
                    if not delay.isdecimal() or int(delay) > 10 or attempt == 2:
                        reset = headers.get("x-ratelimit-reset", "unknown")
                        raise RuntimeError(
                            f"GitHub rate limit reached (reset epoch {reset}), retry later"
                        ) from exc
                    wait = int(delay)
                elif exc.code not in {500, 502, 503, 504} or attempt == 2:
                    raise RuntimeError(f"GitHub returned HTTP {exc.code} for {url}") from exc
            except (URLError, TimeoutError, ConnectionError) as exc:
                if attempt == 2:
                    raise RuntimeError(f"GitHub request failed for {url}, check your connection") from exc
            time.sleep(wait)

    def _get_json(self, url: str, accept: str = "application/vnd.github+json"):
        raw, headers = self._request(url, accept)
        return json.loads(raw), headers

    @staticmethod
    def _has_next_page(link_header: str) -> bool:
        return any('rel="next"' in part for part in link_header.split(","))

    def fetch_starred(self, max_repos: int = 0, include_readme: bool = False) -> Snapshot:
        user, _ = self._get_json(f"{GITHUB_API}/user")
        login = user["login"]
        if self.username and self.username.casefold() != login.casefold():
            raise ValueError(f"Signed in as {login}, expected {self.username}. Check your GitHub token")
        if not user["id"]:
            raise ValueError("GitHub did not return an account ID")

        fetched_at = now()
        repos = []
        page = 1
        while True:
            data, headers = self._get_json(
                f"{GITHUB_API}/user/starred?per_page=100&page={page}", "application/vnd.github.star+json"
            )
            has_next = self._has_next_page(headers.get("link", ""))
            if not isinstance(data, list) or (not data and (page > 1 or has_next)):
                raise ValueError("Incomplete GitHub page, retry fetch")
            for item in data:
                repos.append(Repository.from_github_star(item))
                if max_repos and len(repos) >= max_repos:
                    break
            if (max_repos and len(repos) >= max_repos) or not has_next:
                break
            page += 1

        if include_readme:
            unavailable = 0
            for i, repo in enumerate(repos):
                if repo.description and repo.topics:
                    continue
                try:
                    raw, _ = self._request(
                        f"{GITHUB_API}/repos/{repo.full_name}/readme", "application/vnd.github.raw+json", 4800
                    )
                except RuntimeError as exc:
                    print(f"README enrichment stopped. {exc}", file=sys.stderr)
                    break
                if not raw:
                    unavailable += 1
                repos[i] = replace(repo, readme_excerpt=raw.decode("utf-8", errors="replace")[:1200])
            if unavailable:
                print(f"README unavailable for {unavailable} repositories", file=sys.stderr)
        return Snapshot(repos, login, user["id"], max_repos, fetched_at)
