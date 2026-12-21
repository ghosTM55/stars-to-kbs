import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from conftest import explanation

NOTE = Path("notes/index.md")
ARGS = ("run", "--agent", "hermes", "--resume")


@pytest.fixture
def clock(monkeypatch):
    state = SimpleNamespace(now=0, waits=[])

    def sleep(seconds):
        state.waits.append(seconds)
        state.now += seconds

    timer = SimpleNamespace(monotonic=lambda: state.now, sleep=sleep)
    monkeypatch.setattr("stars_to_kbs.cli.time", timer)
    monkeypatch.setattr("stars_to_kbs.summarize.time", timer)
    return state


@pytest.fixture
def hermes(monkeypatch, clock):
    state = SimpleNamespace(responses=[], calls=[], timeouts=[])

    def run(cmd, **options):
        assert cmd[0] == "hermes"
        prompt = Path(cmd[-1].split('"')[1]).read_text()
        ids = [r["id"] for r in json.loads(prompt.split("Repositories:\n")[1])]
        state.calls.append(ids)
        state.timeouts.append(options["timeout"])
        response = state.responses.pop(0)
        if isinstance(response, Exception):
            if isinstance(response, subprocess.TimeoutExpired):
                clock.now += options["timeout"]
            raise response
        if isinstance(response, int):
            return subprocess.CompletedProcess(
                cmd, response, "", "sensitive diagnostics"
            )
        if response is None:
            response = json.dumps([explanation(key) for key in ids])
        event = {"type": "result", "exit_code": 0, "text": response}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(event))

    monkeypatch.setattr(subprocess, "run", run)
    return state


def test_retry_only_failed_batch_and_reuse_cache(cli, hermes, clock, capsys):
    hermes.responses = [None, "[]", 1, None]
    assert cli(*ARGS, "--batch-size", "1") == 0
    assert hermes.calls == [["1"], ["2"], ["2"], ["2"]]
    assert clock.waits == [15, 30]
    assert NOTE.read_text().count("#### ") == 2
    errors = capsys.readouterr().err
    assert "Batch 2, attempt 1" in errors and "Retrying in 30s" in errors
    assert "sensitive" not in errors
    assert cli(*ARGS) == 0
    assert len(hermes.calls) == 4


def test_exhausted_retries_preserve_note_and_previous_batches(
    cli, hermes, clock, capsys
):
    assert cli("run") == 0
    original = NOTE.read_bytes()
    hermes.responses = [None, "[", "[]", json.dumps([explanation("1")])]
    assert cli(*ARGS, "--batch-size", "1") == 1
    assert "Batch 2, attempt 3" in capsys.readouterr().err
    assert clock.waits == [15, 30]
    assert NOTE.read_bytes() == original
    assert len(list(Path(".cache/entries").glob("*.json"))) == 1
    hermes.responses = [None]
    assert cli(*ARGS) == 0
    assert hermes.calls == [["1"], ["2"], ["2"], ["2"], ["2"]]


@pytest.mark.parametrize("error", [FileNotFoundError(), 2, -15])
def test_permanent_cli_failure_does_not_retry(cli, hermes, clock, error):
    hermes.responses = [error]
    assert cli(*ARGS) == 1
    assert len(hermes.calls) == 1 and not clock.waits and not NOTE.exists()


def test_retry_budget_includes_timeout_and_wait(cli, hermes, clock):
    hermes.responses = [subprocess.TimeoutExpired("hermes", 900), None]
    assert cli(*ARGS, "--time-budget", "925") == 0
    assert hermes.timeouts == [900, 10]
    assert clock.waits == [15]


def test_insufficient_time_stops_before_backoff(cli, hermes, clock):
    hermes.responses = ["[]"]
    assert cli(*ARGS, "--time-budget", "15") == 1
    assert not clock.waits and not NOTE.exists()


def test_summarize_uses_config_and_respects_cli_override(cli, hermes, clock):
    Path("config.toml").write_text("[agent]\nmax_retries = 0\n")
    assert cli("fetch") == 0
    hermes.responses = ["[]", "[]", None]
    assert cli("summarize", "--agent", "hermes") == 1
    assert not clock.waits
    assert cli("summarize", "--agent", "hermes", "--max-retries", "1") == 0
    assert clock.waits == [15]
