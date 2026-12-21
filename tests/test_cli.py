from dataclasses import asdict, replace
import json
from pathlib import Path

import pytest

from conftest import repository, explanation
from stars_to_kbs.cli import main
from stars_to_kbs.storage import locked

NOTE = Path("notes/index.md")
PREVIEW = Path(".work/preview/GitHub Stars Index.md")
CACHE = Path(".cache/starred.json")
SUMMARY = Path(".work/combined-summary.md")


def test_init_uses_packaged_template(tmp_path):
    config = tmp_path / "config.toml"
    assert main(["--config", str(config), "init"]) == 0
    assert config.read_bytes() == Path("config.example.toml").read_bytes()
    config.write_text("keep me")
    assert main(["--config", str(config), "init"]) == 0
    assert config.read_text() == "keep me"


def test_reject_claude_flag_and_config_before_fetch(cli, capsys, calls):
    with pytest.raises(SystemExit) as exc:
        cli("run", "--agent", "claude")
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
    Path("config.toml").write_text('[agent]\nprovider = "Claude"\n')
    assert cli("run") == 1
    assert "agent.provider" in capsys.readouterr().err
    assert not calls and not CACHE.exists()


def test_preview_and_sample_leave_production_untouched(cli, snapshot):
    assert cli("run", "--agent", "none") == 0
    assert "total_repos: 2" in NOTE.read_text()
    files = {p: p.read_bytes() for p in (NOTE, CACHE, SUMMARY)}
    snapshot.repos.append(repository(3))
    assert cli("run", "--max-repos", "1", "--force") == 0
    assert "total_repos: 1" in PREVIEW.read_text()
    assert cli("run", "--preview") == 0
    assert "total_repos: 3" in PREVIEW.read_text()
    assert files == {p: p.read_bytes() for p in files}


@pytest.mark.parametrize(
    "args",
    [
        ("fetch", "--max-repos", "-1"),
        ("run", "--max-repos", "-1"),
        ("run", "--batch-size", "0"),
        ("write-note", "--skip-validate"),
    ],
)
def test_invalid_arguments(cli, args):
    with pytest.raises(SystemExit) as caught:
        cli(*args)
    assert caught.value.code == 2
    assert not CACHE.exists()


def test_limited_staged_input_only_previews(cli):
    assert cli("fetch", "--max-repos", "1") == 0
    for cmd in ("summarize", "merge", "validate", "write-note"):
        assert cli(cmd) == 0
    assert not NOTE.exists() and "preview: true" in PREVIEW.read_text()


def test_legacy_cache_local_only(cli, snapshot):
    CACHE.parent.mkdir()
    CACHE.write_text(json.dumps([asdict(repo) for repo in snapshot.repos]))
    assert cli("summarize", "--agent", "hermes") == 0
    assert cli("merge") == 0
    assert cli("write-note", "--force") == 0
    assert PREVIEW.exists() and not NOTE.exists()


def test_stages_reject_missing_stale_and_modified_content(cli, snapshot):
    assert cli("fetch") == 0
    assert cli("merge", "--batch-summaries", "absent.md") == 1
    assert cli("summarize") == 0
    assert cli("merge", "--agent", "codex") == 1
    assert cli("merge") == 0
    assert cli("validate") == 0
    SUMMARY.write_text(SUMMARY.read_text().replace("Tool 2", "Forged text"))
    assert cli("write-note") == 1
    snapshot.repos.append(repository(3))
    assert cli("fetch") == 0
    assert cli("merge") == 1
    assert not NOTE.exists()


def test_offline_write_uses_actual_provider_and_ignores_globbed_files(cli, monkeypatch):
    Path("config.toml").write_text('[agent]\nprovider="hermes"\n[kbs]\npath="notes/index.md"')
    assert cli("fetch") == 0
    Path(".work/batch-001.summary.md").write_text("stale")
    assert cli("summarize", "--agent", "none") == 0
    assert cli("merge", "--output", "custom.md") == 0
    monkeypatch.setattr("stars_to_kbs.cli.GitHubStarsClient.from_env_or_gh", lambda *args: pytest.fail())
    assert cli("write-note", "--summary", "custom.md") == 0
    assert "agent: none" in NOTE.read_text() and "stale" not in NOTE.read_text()


def test_empty_or_manually_edited_note_protected_and_backed_up(cli, snapshot):
    assert cli("run") == 0
    old = NOTE.read_text()
    snapshot.repos.clear()
    assert cli("run") == 1 and NOTE.read_text() == old
    snapshot.repos.append(repository(3))
    NOTE.write_text(old + "manual edit")
    assert cli("run") == 1 and NOTE.read_text().endswith("manual edit")
    assert cli("write-note", "--force") == 0
    (backup,) = Path(".cache/previous").glob("*.md")
    assert backup.read_text().endswith("manual edit")
    assert "owner/repo3" in NOTE.read_text()


@pytest.mark.parametrize(
    "old",
    [
        "personal notes",
        "---\ntype: github-stars-index\nsource: github-stars\ngithub_user: bob\ntotal_repos: 2\n---\n",
    ],
)
def test_unrelated_notes_are_protected(cli, old):
    NOTE.parent.mkdir()
    NOTE.write_text(old)
    assert cli("run") == 1
    assert NOTE.read_text() == old


def test_replaces_owned_v1_note_and_preserves_backup(cli):
    NOTE.parent.mkdir()
    old = "---\ntype: github-stars-index\nsource: github-stars\ngithub_user: alice\ntotal_repos: 2\n---\n"
    NOTE.write_text(old)
    assert cli("run") == 0
    assert next(Path(".cache/previous").glob("*.md")).read_text() == old


def test_parallel_run_fails_cleanly(cli):
    with locked(Path(".work")):
        assert cli("run") == 1
    assert not CACHE.exists()


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_agent(provider, prompt, timeout, token_env):
        rows = json.loads(prompt.split("Repositories:\n")[1])
        assert all("stars" not in r and "html_url" not in r for r in rows)
        seen.append([r["id"] for r in rows])
        return [explanation(r["id"]) for r in rows]

    monkeypatch.setattr("stars_to_kbs.summarize.run_agent", fake_agent)
    return seen


def test_incremental_204_repos_reorder_rename_unstar_and_refresh(cli, snapshot, calls):
    snapshot.repos[:] = [repository(i) for i in range(1, 205)]
    args = ("run", "--agent", "hermes", "--resume", "--batch-size", "50")
    assert cli(*args) == 0
    assert [len(batch) for batch in calls] == [50, 50, 50, 50, 4]
    calls.clear()
    snapshot.repos.insert(0, repository(205))
    snapshot.repos[1] = replace(snapshot.repos[1], stars=12345)
    assert cli(*args) == 0
    assert calls == [["205"]] and "Stars：12,345" in NOTE.read_text()
    calls.clear()
    snapshot.repos.pop()
    snapshot.repos[2] = repository(2, full_name="new/name")
    assert cli(*args) == 0
    assert calls == [["2"]]
    assert "new/name" in NOTE.read_text() and "owner/repo204" not in NOTE.read_text()
    assert "#### owner/repo2\n" not in NOTE.read_text()
    assert cli("run", "--agent", "hermes", "--refresh", "--batch-size", "300") == 0
    assert len(calls[-1]) == 204


def test_invalid_result_not_cached_and_valid_batches_resume(cli, monkeypatch):
    calls = []

    def fake_agent(provider, prompt, *args):
        key = json.loads(prompt.split("Repositories:\n")[1])[0]["id"]
        calls.append(key)
        return [] if len(calls) == 2 else [explanation(key)]

    monkeypatch.setattr("stars_to_kbs.summarize.run_agent", fake_agent)
    args = ("run", "--agent", "hermes", "--batch-size", "1", "--resume")
    assert cli(*args, "--max-retries", "0") == 1 and not NOTE.exists()
    assert cli(*args) == 0 and calls == ["1", "2", "2"]


def test_corrupt_cache_and_changes_invalidate_only_affected_items(cli, snapshot, calls):
    assert cli("run", "--agent", "codex") == 0
    cache = next(Path(".cache/entries").glob("*.json"))
    cache.write_text(cache.read_text().replace("Streaming", "corrupt"))
    assert cli("run", "--agent", "codex") == 0
    assert len(calls[-1]) == 1
    snapshot.repos[1] = replace(snapshot.repos[1], description="Changed")
    assert cli("run", "--agent", "codex") == 0
    assert calls[-1] == ["2"]
    assert cli("run", "--agent", "hermes") == 0
    assert calls[-1] == ["1", "2"]


def test_private_unknown_and_missing_evidence_stay_local(cli, snapshot, calls):
    snapshot.repos.extend([repository(3, private=True), repository(4, description="")])
    assert cli("run", "--agent", "codex") == 0
    assert calls == [["1", "2"]]
    assert "信息不足" in NOTE.read_text() and "Tool 3" in NOTE.read_text()
    Path("config.toml").write_text('[agent]\ninclude_private=true\n[kbs]\npath="notes/index.md"')
    assert cli("run", "--agent", "codex") == 0
    assert calls[-1] == ["3"]


def test_expired_budget_prevents_new_calls(cli, calls, monkeypatch):
    from types import SimpleNamespace

    ticks = iter([1, 12])
    monkeypatch.setattr("stars_to_kbs.cli.time", SimpleNamespace(monotonic=lambda: next(ticks)))
    monkeypatch.setattr("stars_to_kbs.summarize.time", SimpleNamespace(monotonic=lambda: next(ticks)))
    assert cli("run", "--agent", "hermes", "--time-budget", "10") == 1
    assert not calls and not NOTE.exists()


def test_scope_drop_is_detected_even_when_every_heading_is_valid(cli, snapshot):
    snapshot.repos.extend([repository(3), repository(4), repository(5)])
    assert cli("run") == 0
    del snapshot.repos[2:]
    assert cli("run") == 1
    assert "total_repos: 5" in NOTE.read_text()


def test_validate_prints_real_diff_before_publication(cli, capsys):
    assert cli("run") == 0
    SUMMARY.write_text(SUMMARY.read_text().replace("#### owner/repo1", "#### other/repo"))
    assert cli("validate") == 1
    report = capsys.readouterr().err
    assert "Missing: owner/repo1" in report and "Unexpected: other/repo" in report


def test_output_cannot_overwrite_target_or_snapshot(cli):
    assert cli("fetch") == 0
    assert cli("summarize") == 0
    original = CACHE.read_bytes()
    assert cli("merge", "--output", str(NOTE)) == 1
    assert cli("merge", "--output", str(CACHE)) == 1
    assert CACHE.read_bytes() == original and not NOTE.exists()


def test_validate_then_swap_does_not_publish_swapped_file(cli, monkeypatch):
    from stars_to_kbs.validation import validate_summary

    def swapped(*args):
        result = validate_summary(*args)
        SUMMARY.write_text("unvalidated")
        return result

    monkeypatch.setattr("stars_to_kbs.cli.validate_summary", swapped)
    assert cli("run") == 0
    assert "unvalidated" not in NOTE.read_text() and "#### owner/repo1" in NOTE.read_text()


def test_run_in_same_directory_as_work(cli):
    Path("config.toml").write_text('[kbs]\npath=".work/index.md"')
    assert cli("run") == 0
    assert Path(".work/index.md").is_file()
