"""Run local AI CLI tools for summarization."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess

from .markdown import render_fallback_summary
from .models import Repository

SUPPORTED_AGENTS = {"codex", "claude", "hermes", "none"}
DEFAULT_TIMEOUT_SECONDS = 900
CATALOG_HEADING_RE = re.compile(r"^##\s+分类目录\s*$", re.MULTILINE)


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(content)
    tmp.replace(path)


def _extract_stream_json_text(text: str) -> str | None:
    """Extract final response text from Hermes `--format stream-json` JSONL output."""
    result_text: str | None = None
    delta_parts: list[str] = []
    saw_event = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        event_type = payload.get("type")
        if event_type in {"system", "text", "tool_use", "tool_result", "result"}:
            saw_event = True
        if event_type == "text" and isinstance(payload.get("text"), str):
            delta_parts.append(payload["text"])
        elif event_type == "result" and isinstance(payload.get("text"), str):
            result_text = payload["text"]
    if not saw_event:
        return None
    if result_text:
        return result_text
    if delta_parts:
        return "".join(delta_parts)
    return ""


class AgentRunner:
    def __init__(self, provider: str, work_dir: str | Path, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS):
        self.provider = provider.lower()
        self.work_dir = Path(work_dir)
        self.timeout_seconds = timeout_seconds
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def build_command(self, prompt_path: Path, output_path: Path) -> list[str]:
        """Build an argv-safe command for the configured local AI CLI."""
        if self.provider == "codex":
            return ["codex", "exec", "--skip-git-repo-check", "-o", str(output_path), "-"]
        if self.provider == "claude":
            return ["claude", "-p"]
        if self.provider == "hermes":
            prompt_ref = str(prompt_path).replace('"', '\\"')
            query = f'请严格执行 @file:"{prompt_ref}" 中的任务。只输出最终 Markdown。'
            return ["hermes", "chat", "-Q", "--format", "stream-json", "-q", query]
        if self.provider == "none":
            return []
        raise ValueError(f"Unsupported agent provider: {self.provider}. Supported: {', '.join(sorted(SUPPORTED_AGENTS))}")

    def clean_output(self, text: str) -> str:
        """Remove CLI bookkeeping lines, stream-json envelopes, and leaked tool-diff preambles."""
        extracted = _extract_stream_json_text(text)
        body = extracted if extracted is not None else text
        lines = [line for line in body.splitlines() if not line.startswith("session_id:")]
        cleaned = "\n".join(lines).strip()
        match = CATALOG_HEADING_RE.search(cleaned)
        if match and match.start() > 0:
            cleaned = cleaned[match.start():].strip()
        return cleaned

    def manifest_path(self, batch_name: str) -> Path:
        return self.work_dir / f"{batch_name}.manifest.json"

    def cache_manifest(self, prompt: str, repos: list[Repository]) -> dict[str, object]:
        return {
            "version": 1,
            "provider": self.provider,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "repo_full_names": [repo.full_name for repo in repos],
        }

    def cache_matches(self, batch_name: str, prompt: str, repos: list[Repository]) -> bool:
        path = self.manifest_path(batch_name)
        if not path.exists():
            return False
        try:
            existing = json.loads(path.read_text())
        except json.JSONDecodeError:
            return False
        return existing == self.cache_manifest(prompt, repos)

    def write_manifest(self, batch_name: str, prompt: str, repos: list[Repository]) -> None:
        _atomic_write_text(
            self.manifest_path(batch_name),
            json.dumps(self.cache_manifest(prompt, repos), ensure_ascii=False, indent=2) + "\n",
        )

    def summarize(self, prompt: str, batch_name: str, repos: list[Repository], *, use_cache: bool = False) -> str:
        """Run one agent prompt, optionally reusing a matching cached output file."""
        if self.provider == "none":
            return render_fallback_summary(repos)

        prompt_path = self.work_dir / f"{batch_name}.prompt.md"
        output_path = self.work_dir / f"{batch_name}.summary.md"

        if use_cache and output_path.exists() and self.cache_matches(batch_name, prompt, repos):
            cached = output_path.read_text()
            if cached.strip():
                return self.clean_output(cached)

        # Invalidate stale cache before invoking the CLI so an old summary file can never
        # shadow fresh stdout output (e.g. Hermes/Claude write to stdout, not output_path).
        output_path.unlink(missing_ok=True)
        self.manifest_path(batch_name).unlink(missing_ok=True)

        _atomic_write_text(prompt_path, prompt)

        cmd = self.build_command(prompt_path, output_path)
        stdin = prompt if self.provider in {"codex", "claude"} else None
        try:
            result = subprocess.run(
                cmd,
                input=stdin,
                text=True,
                capture_output=True,
                check=False,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"{self.provider} timed out for {batch_name} after {self.timeout_seconds} seconds"
            ) from exc
        if result.returncode != 0:
            stderr = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(f"{self.provider} failed for {batch_name}: {stderr[-2000:]}")

        output_text = output_path.read_text() if output_path.exists() else ""
        if output_text.strip():
            cleaned = self.clean_output(output_text)
        else:
            cleaned = self.clean_output(result.stdout or "")

        if not cleaned:
            raise RuntimeError(f"{self.provider} returned empty output for {batch_name}")

        _atomic_write_text(output_path, cleaned)
        self.write_manifest(batch_name, prompt, repos)
        return cleaned
