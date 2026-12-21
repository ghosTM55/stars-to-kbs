"""Command-line interface for fetching, reviewing and publishing a Stars index."""

import argparse
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path
import sys
import time

from . import __version__
from .config import Config, SUPPORTED_AGENTS, default_config_path
from .github_api import GitHubStarsClient
from .markdown import render_summary
from .models import Snapshot
from .publish import publish
from .storage import locked, read_json, write_json, write_text
from .summarize import summarize
from .validation import validate_summary


def nonnegative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


def positive(value: str) -> int:
    number = nonnegative(value)
    if not number:
        raise argparse.ArgumentTypeError("must be > 0")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stars-to-kbs", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, help=f"TOML file (default: {default_config_path()})")
    parser.set_defaults(
        max_repos=None,
        preview=False,
        input=None,
        batch_summaries=None,
        summary=None,
        output=None,
        agent=None,
        time_budget=None,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Create a local configuration")
    init.add_argument("--force", action="store_true", help="Replace existing configuration")
    run = commands.add_parser("run", help="Fetch, organize, validate and publish your index")
    fetch = commands.add_parser("fetch", help="Save an authenticated Stars snapshot")
    summarize_cmd = commands.add_parser("summarize", help="Build reusable structured entries from a snapshot")
    merge = commands.add_parser("merge", help="Render the entries as a single Markdown index")
    validate = commands.add_parser("validate", help="Check coverage, facts and snapshot consistency")
    write = commands.add_parser("write-note", help="Validate and publish the rendered index")

    for cmd in (fetch, run):
        cmd.add_argument(
            "--max-repos", type=nonnegative, help="Limit to N repositories (preview only), 0 for all"
        )
        readme = cmd.add_mutually_exclusive_group()
        readme.add_argument("--with-readme", action="store_true", default=None, help="Enrich sparse metadata")
        readme.add_argument(
            "--no-readme", dest="with_readme", action="store_false", help="Skip README excerpts"
        )
    for cmd in (summarize_cmd, merge, validate, write):
        cmd.add_argument("--input", type=Path, help="Snapshot JSON")
    for cmd in (summarize_cmd, run, merge, write):
        cmd.add_argument("--agent", choices=sorted(SUPPORTED_AGENTS), help="Local CLI or none")
    for cmd in (summarize_cmd, run):
        cmd.add_argument("--batch-size", type=positive, help="Maximum number per agent call")
        cmd.add_argument(
            "--max-retries", type=int, choices=range(6), help="Retries per failed AI batch (0 disables)"
        )
        cmd.add_argument(
            "--time-budget",
            type=positive,
            help="Total time budget for starting and running AI calls, seconds",
        )
        reuse = cmd.add_mutually_exclusive_group()
        reuse.add_argument("--refresh", action="store_true", help="Regenerate even matching summaries")
        reuse.add_argument("--resume", action="store_true", help="Reuse validated summaries (default)")
    merge.add_argument("--resume", action="store_true", help=argparse.SUPPRESS)
    for cmd in (merge, validate, write):
        cmd.add_argument("--batch-summaries", type=Path, help="Structured JSON from summarize")
    merge.add_argument("--output", type=Path, help="Output Markdown path")
    for cmd in (validate, write):
        cmd.add_argument("--summary", type=Path, help="Markdown from merge")
    for cmd in (run, write):
        cmd.add_argument("--preview", action="store_true", help="Write a preview outside the knowledge base")
        cmd.add_argument(
            "--force", action="store_true", help="Allow replacing an edited or conflicting note after backup"
        )
    return parser


def execute(args: argparse.Namespace, config: Config) -> int:
    stage = args.command
    github = config.github
    limit = args.max_repos
    if limit is None:
        limit = github.max_repos
    cache, work = config.output.cache_dir, config.output.work_dir
    preview = args.preview
    if stage == "run" and (preview or limit):
        preview = True
        cache, work = cache / "preview", work / "preview"
        config.output.cache_dir = cache

    source = args.input or cache / "starred.json"
    records = args.batch_summaries or work / "batch-summaries.json"
    summary = args.summary or args.output or work / "combined-summary.md"
    if len({p.resolve() for p in (source, records, summary, config.kbs.note_path)}) != 4:
        raise ValueError("Use distinct paths for the snapshot, summaries, Markdown and KBS note")

    budget = args.time_budget
    deadline = time.monotonic() + budget if budget else None
    if stage in {"run", "fetch"}:
        readme = args.with_readme if args.with_readme is not None else github.include_readme
        client = GitHubStarsClient.from_env_or_gh(github.token_env, github.username)
        snapshot = client.fetch_starred(limit, readme)
        write_json(source, asdict(snapshot))
        print(f"Fetched {len(snapshot.repos)} repositories for {snapshot.login} -> {source}")
        if stage == "fetch":
            return 0
    else:
        snapshot = Snapshot.load(source)
        if snapshot.user_id and github.username and snapshot.login.casefold() != github.username.casefold():
            raise ValueError("Snapshot is for another account. Check your config and run fetch again")

    if stage in {"run", "summarize"}:
        if args.batch_size:
            config.agent.batch_size = args.batch_size
        if args.max_retries is not None:
            config.agent.max_retries = args.max_retries
        batch = summarize(snapshot, config, args.agent or config.agent.provider, args.refresh, deadline)
        write_json(records, batch)
        print(f"Summaries -> {records}")
        if stage == "summarize":
            return 0
    else:
        batch = read_json(records)
    provider = batch["provider"]
    if provider not in SUPPORTED_AGENTS or args.agent not in (None, provider):
        raise ValueError("Agent differs from recorded summaries. Run summarize with the intended agent")
    body = render_summary(snapshot, batch)
    if stage in {"run", "merge"}:
        write_text(summary, body)
        print(f"Markdown -> {summary}")
        if stage == "merge":
            return 0
    actual = body if stage == "run" else summary.read_text(encoding="utf-8")
    result = validate_summary(snapshot.repos, actual)
    if result.passed and actual != body:
        result.invalid.append("Markdown differs from current summaries. Run merge again")
    if not result.passed:
        print(result.report(), file=sys.stderr)
        return 1
    print(result.report())
    if stage != "validate":
        publish(config, snapshot, provider, body, preview, args.force)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            target = (args.config or default_config_path()).expanduser()
            if target.exists() and not args.force:
                print(f"Config already exists: {target}")
                return 0
            template = files("stars_to_kbs").joinpath("templates/config.example.toml")
            write_text(target, template.read_text(encoding="utf-8"))
            print(f"Created {target}. Check kbs.path before publishing.")
            return 0
        config = Config.load(args.config)
        with locked(config.output.work_dir):
            return execute(args, config)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        print(f"{args.command} failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
