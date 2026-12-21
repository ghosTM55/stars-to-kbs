import json
from pathlib import Path
import subprocess

import pytest

from stars_to_kbs.agent_runner import run_agent


def test_claude_rejected_before_launch(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected CLI launch"))
    with pytest.raises(ValueError, match="Unsupported agent"):
        run_agent("claude", "prompt", 10, "GH_TOKEN")


@pytest.mark.parametrize("provider", ["codex", "hermes"])
def test_adapter_contract(provider, monkeypatch):
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "CUSTOM_TOKEN"):
        monkeypatch.setenv(key, "secret")

    def fake_run(cmd, **kwargs):
        assert cmd[0] == provider
        assert kwargs["timeout"] == 23
        assert not {"GH_TOKEN", "GITHUB_TOKEN", "CUSTOM_TOKEN"}.intersection(kwargs["env"])
        assert Path(kwargs["cwd"]) != Path.cwd()
        if provider == "hermes":
            assert "stream-json" in cmd and '@file:"' in cmd[-1]
            assert Path(cmd[-1].split('"')[1]).read_text() == "prompt"
            stdout = (
                'diagnostics\n{"type":"text","text":"partial"}\n{"type":"result","exit_code":0,"text":"[1]"}'
            )
        else:
            assert kwargs["input"] == "prompt"
            assert cmd[-1] == "-" and "read-only" in cmd and "--skip-git-repo-check" in cmd
            Path(cmd[cmd.index("-o") + 1]).write_text("```json\n[1]\n```")
            stdout = "[2]"
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert run_agent(provider, "prompt", 23, "CUSTOM_TOKEN") == [1]


@pytest.mark.parametrize(
    "event",
    [
        {"type": "text", "text": "[]"},
        {"type": "result", "text": "[]", "exit_code": 1},
        {"type": "result", "text": "", "exit_code": 0},
        {"type": "result", "text": "{}", "exit_code": 0},
    ],
)
def test_hermes_rejects_partial_error_or_invalid_response(event, monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0, json.dumps(event))
    )
    with pytest.raises((RuntimeError, ValueError)):
        run_agent("hermes", "prompt", 10, "GH_TOKEN")


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("agent", 1), None])
def test_cli_errors_do_not_expose_diagnostics(monkeypatch, error):
    def fake_run(*args, **kwargs):
        if error:
            raise error
        return subprocess.CompletedProcess([], 1, stdout="sensitive", stderr="sensitive")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(RuntimeError) as caught:
        run_agent("codex", "prompt", 1, "GH_TOKEN")
    assert "sensitive" not in str(caught.value)
