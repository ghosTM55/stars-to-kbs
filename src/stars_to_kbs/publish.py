"""Guard the only operation that changes a knowledge base."""

from contextlib import nullcontext
import re

from .config import Config
from .markdown import render_note
from .models import Snapshot
from .storage import digest, locked, write_text


def check_previous(old: str, snapshot: Snapshot) -> None:
    header, delimiter, _ = old.partition("\n---\n")
    if not delimiter or not header.startswith("---\n"):
        raise ValueError("Target is not a generated index")
    meta = dict(line.split(": ", 1) for line in header.splitlines() if ": " in line)
    if meta.get("type") != "github-stars-index" or meta.get("source") != "github-stars":
        raise ValueError("Target is not a generated index")
    if "github_id" in meta:
        if meta["github_id"] != str(snapshot.user_id):
            raise ValueError("Target belongs to another GitHub account")
        unsigned = re.sub(r"^index_checksum: [a-f0-9]{64}\n", "", old, count=1, flags=re.M)
        if digest(unsigned) != meta.get("index_checksum"):
            raise ValueError("Target has manual changes")
    elif meta.get("github_user", "").casefold() != snapshot.login.casefold():
        raise ValueError("Legacy index belongs to another account")
    if meta.get("fetched_at", "") > snapshot.fetched_at:
        raise ValueError("Target is newer than this snapshot")
    previous_count = int(meta["total_repos"])
    if previous_count and len(snapshot.repos) * 2 < previous_count:
        raise ValueError(f"Unexpected change from {previous_count} to {len(snapshot.repos)} repositories")


def publish(config: Config, snapshot: Snapshot, provider: str, body: str, preview: bool, force: bool):
    preview = preview or bool(snapshot.limit) or not snapshot.user_id
    path = config.kbs.note_path
    text = render_note(snapshot, provider, body, preview)
    if preview:
        output = config.output.work_dir / "preview" / "GitHub Stars Index.md"
        if output.resolve() == path.resolve():
            raise ValueError("Preview would replace the configured note. Change kbs.path")
        write_text(output, text)
        print(f"Preview only -> {output}")
        return

    # The command already holds the work directory lock.
    same_directory = path.parent.resolve() == config.output.work_dir.resolve()
    with nullcontext() if same_directory else locked(path.parent):
        if path.is_symlink():
            raise ValueError("Set kbs.path to the actual note instead of a symlink")
        if path.exists():
            old = path.read_text(encoding="utf-8")
            if text == old:
                print(f"Already up to date -> {path}")
                return
            if not force:
                try:
                    check_previous(old, snapshot)
                except (ValueError, KeyError) as exc:
                    raise ValueError(f"{exc}. Inspect the note and snapshot before using --force") from exc
            backup = config.output.cache_dir / "previous" / f"{digest(str(path.resolve()))}.md"
            write_text(backup, old)
            print(f"Previous version -> {backup}")
        write_text(path, text)
        print(f"Wrote index -> {path}")
