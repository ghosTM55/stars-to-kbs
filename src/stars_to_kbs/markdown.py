"""Render a predictable index. External text never supplies Markdown structure."""

from collections import defaultdict
from html import escape
import json
import re

from .models import Snapshot
from .storage import digest
from .summarize import CATEGORIES, checked_entries, eligible


def plain(value: str) -> str:
    text = " ".join(value.split())
    return re.sub(r"([\\`*_\[\]~|])", r"\\\1", escape(text, quote=False))


def render_summary(snapshot: Snapshot, batch: dict) -> str:
    if batch["snapshot"] != snapshot.fingerprint:
        raise ValueError("Summaries belong to a different snapshot. Run summarize again")
    if not isinstance(batch["language"], str) or type(batch["include_private"]) is not bool:
        raise ValueError("Invalid summary settings. Run summarize again")
    provider = batch["provider"]
    zh = batch["language"].lower().startswith("zh")
    expected = eligible(snapshot, provider, batch["include_private"])
    entries = checked_entries(batch["entries"], {r.key for r in expected})
    by_id = {e.id: e for e in entries}
    groups = defaultdict(list)
    for repo in snapshot.repos:
        entry = by_id.get(repo.key)
        if entry:
            category = CATEGORIES[entry.category][0 if zh else 1]
        elif provider == "none":
            category = repo.language or next(iter(repo.topics), "") or ("未分类" if zh else "Other")
        else:
            category = "仅本地整理" if zh else "Local entries"
        groups[plain(category)].append(repo)

    lines = ["## 分类目录" if zh else "## Categories", ""]
    if not groups:
        return "\n".join(lines + ["暂无仓库。" if zh else "No repositories.", ""])
    if len(entries) < len(snapshot.repos):
        lines += [
            "> 未经 AI 处理的条目仅展示仓库简介。"
            if zh
            else "> Local entries use repository descriptions only.",
            "",
        ]
    order = sorted(groups, key=lambda name: (-len(groups[name]), name.casefold()))
    for i, name in enumerate(order, 1):
        lines.append(f"- [{name} ({len(groups[name])})](#category-{i})")
    labels = ("一句话总结", "为什么值得关注", "适合用途") if zh else ("Summary", "Why it matters", "Use case")
    sep = "：" if zh else ": "
    for i, name in enumerate(order, 1):
        lines += ["", f'<a id="category-{i}"></a>', "", f"### {name}", ""]
        for repo in sorted(groups[name], key=lambda r: (-r.stars, r.full_name.casefold())):
            lines += [
                f"#### {repo.full_name}",
                f"- GitHub{sep}{repo.html_url}",
                f"- Stars{sep}{repo.stars:,}",
            ]
            if repo.archived:
                lines.append("- 已归档" if zh else "- Archived")
            if entry := by_id.get(repo.key):
                for label, value in zip(labels, (entry.summary, entry.why, entry.use_case)):
                    lines.append(f"- {label}{sep}{plain(value)}")
            else:
                desc = repo.description.strip() or ("信息不足" if zh else "Insufficient information")
                lines.append(f"- {'简介' if zh else 'Description'}{sep}{plain(desc)}")
            lines.append("")
    return "\n".join(lines)


def render_note(snapshot: Snapshot, provider: str, body: str, preview: bool) -> str:
    title = "GitHub Stars Index" + (" (Preview)" if preview else "")
    text = f"""---
title: {title}
type: github-stars-index
source: github-stars
github_user: {json.dumps(snapshot.login)}
github_id: {snapshot.user_id}
fetched_at: {snapshot.fetched_at}
agent: {provider}
total_repos: {len(snapshot.repos)}
preview: {str(preview).lower()}
---

# {title}

{body}"""
    return text.replace("\n---\n", f"\nindex_checksum: {digest(text)}\n---\n", 1)
