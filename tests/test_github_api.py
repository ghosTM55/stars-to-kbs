from email.message import Message
from urllib.error import HTTPError

from stars_to_kbs.github_api import GitHubStarsClient


def test_has_next_page_parses_link_header():
    link = '<https://api.github.com/user/starred?page=2>; rel="next", <https://api.github.com/user/starred?page=5>; rel="last"'
    assert GitHubStarsClient._has_next_page(link)
    assert not GitHubStarsClient._has_next_page('<https://api.github.com/user/starred?page=5>; rel="last"')


def test_get_json_rate_limit_error(monkeypatch):
    headers = Message()
    headers["X-RateLimit-Remaining"] = "0"
    headers["X-RateLimit-Reset"] = "123"

    def raise_http_error(*_args, **_kwargs):
        raise HTTPError("https://api.github.com/user/starred", 403, "rate limit", headers, None)

    monkeypatch.setattr("stars_to_kbs.github_api.urlopen", raise_http_error)
    client = GitHubStarsClient(token="token")
    try:
        client._get_json("https://api.github.com/user/starred")
    except RuntimeError as exc:
        assert "rate limit" in str(exc).lower()
    else:
        raise AssertionError("expected RuntimeError")


def test_full_fetch_verifies_identity_pagination_and_unknown_visibility(monkeypatch):
    import json
    from io import BytesIO

    def request(req, timeout):
        if req.full_url.endswith("/user"):
            data = {"login": "Alice", "id": 42}
        else:
            page = int(req.full_url.split("page=")[-1])
            data = [
                {"repo": {"id": i, "full_name": f"org/tool{i}", "stargazers_count": 99}}
                for i in range((page - 1) * 100 + 1, min(204, page * 100) + 1)
            ]
        response = BytesIO(json.dumps(data).encode())
        response.headers = {"link": '<next>; rel="next"'} if len(data) == 100 else {}
        return response

    monkeypatch.setattr("stars_to_kbs.github_api.urlopen", request)
    snapshot = GitHubStarsClient("test", "alice").fetch_starred()
    assert snapshot.user_id == 42 and snapshot.login == "Alice"
    assert len(snapshot.repos) == 204 and snapshot.repos[-1].private


def test_wrong_account_stops_before_fetch(monkeypatch):
    import pytest

    client = GitHubStarsClient("test", "bob")

    def get(url):
        assert url.endswith("/user")
        return {"login": "alice", "id": 1}, {}

    monkeypatch.setattr(client, "_get_json", get)
    with pytest.raises(ValueError, match="expected bob"):
        client.fetch_starred()


def test_transient_error_and_readme_limit(monkeypatch):
    from io import BytesIO

    calls = []

    def request(req, timeout):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise HTTPError(req.full_url, 503, "retry", Message(), None)
        response = BytesIO(b"x" * 6000)
        response.headers = {}
        return response

    monkeypatch.setattr("stars_to_kbs.github_api.urlopen", request)
    monkeypatch.setattr("stars_to_kbs.github_api.time.sleep", lambda seconds: None)
    client = GitHubStarsClient("test")

    def get(url, *args):
        if url.endswith("/user"):
            return {"id": 77, "login": "alice"}, {}
        return [
            dict(
                id=i,
                full_name=f"org/t{i}",
                description="tool",
                private=False,
                topics=["topic"] if i == 1 else [],
                stargazers_count=i,
            )
            for i in (1, 2)
        ], {}

    monkeypatch.setattr(client, "_get_json", get)
    snapshot = client.fetch_starred(include_readme=True)
    assert len(calls) == 2 and all(url.endswith("org/t2/readme") for url in calls)
    assert not snapshot.repos[0].readme_excerpt and len(snapshot.repos[1].readme_excerpt) == 1200
