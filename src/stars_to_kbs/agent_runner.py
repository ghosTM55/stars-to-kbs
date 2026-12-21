"""Local agent adapters. Only the final response crosses the process boundary."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


class RetryableAgentError(RuntimeError):
    """The agent may recover if the same batch is sent again."""


def hermes_result(stream: str) -> str:
    for line in reversed(stream.splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            if event.get("exit_code") == 0 and isinstance(event.get("text"), str):
                return event["text"]
            break
    raise RetryableAgentError("Hermes did not return a successful final result")


def run_agent(provider: str, prompt: str, timeout: float, token_env: str) -> list:
    env = os.environ.copy()
    for name in {"GH_TOKEN", "GITHUB_TOKEN", token_env}:
        env.pop(name, None)

    with tempfile.TemporaryDirectory(prefix="stars-to-kbs-") as directory:
        output = Path(directory) / "result.json"
        if provider == "codex":
            cmd = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "-o", str(output), "-"]
        elif provider == "claude":
            cmd = ["claude", "-p", "--tools", ""]
        elif provider == "hermes":
            source = Path(directory) / "task.txt"
            source.write_text(prompt, encoding="utf-8")
            query = f'Follow the task in @file:"{source}" and return only its JSON array.'
            cmd = ["hermes", "chat", "-Q", "--ignore-rules", "--format", "stream-json", "-q", query]
        else:
            raise ValueError(f"Unsupported agent: {provider}")
        try:
            result = subprocess.run(
                cmd,
                input="" if provider == "hermes" else prompt,
                encoding="utf-8",
                capture_output=True,
                timeout=timeout,
                cwd=directory,
                env=env,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(f"{provider} not found. Install the CLI or use --agent none") from exc
        except subprocess.TimeoutExpired as exc:
            raise RetryableAgentError(f"{provider} timed out after {timeout:g}s") from exc
        if result.returncode:
            # Hermes may exit with 1 while the gateway restarts. Don't retry
            # usage errors or processes terminated by a signal.
            error = RetryableAgentError if result.returncode == 1 else RuntimeError
            raise error(
                f"{provider} exited with code {result.returncode}. Check CLI sign-in and model settings"
            )

        text = result.stdout
        if provider == "hermes":
            text = hermes_result(text)
        elif provider == "codex":
            if not output.exists():
                raise RetryableAgentError("Codex did not write a final response")
            text = output.read_text(encoding="utf-8")
        text = text.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.S | re.I)
        try:
            rows = json.loads(fenced[1] if fenced else text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{provider} returned invalid or incomplete JSON") from exc
        if not isinstance(rows, list):
            raise ValueError(f"{provider} must return a JSON array")
        return rows
