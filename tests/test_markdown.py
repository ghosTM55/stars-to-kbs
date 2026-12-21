from dataclasses import replace

from conftest import explanation, repository
from stars_to_kbs.markdown import render_summary, render_note
from stars_to_kbs.validation import validate_summary


def batch(snapshot, language="zh-CN", provider="none"):
    return dict(
        snapshot=snapshot.fingerprint,
        provider=provider,
        language=language,
        include_private=False,
        entries=[] if provider == "none" else [explanation(r.key) for r in snapshot.repos],
    )


def test_fallback_sorted_bilingual_and_safe(snapshot):
    snapshot.repos.append(
        repository(3, archived=True, description="hello\n#### fake/name\n![x](image) <img>")
    )
    body = render_summary(snapshot, batch(snapshot))
    assert body.index("#### owner/repo3") < body.index("#### owner/repo1")
    assert "[Python (3)](#category-1)" in body and "已归档" in body
    assert "![x]" not in body and "<img>" not in body and "待人工确认" not in body
    assert validate_summary(snapshot.repos, body).passed
    english = render_summary(snapshot, batch(snapshot, "en"))
    assert "分类" not in english and "Description:" in english and "Archived" in english
    assert validate_summary(snapshot.repos, english).passed


def test_ai_facts_and_frontmatter(snapshot):
    body = render_summary(snapshot, batch(snapshot, provider="codex"))
    assert "### 开发工具" in body and "为什么值得关注：Streaming" in body
    assert "- Stars：2" in body and "https://github.com/owner/repo2" in body
    note = render_note(snapshot, "codex", body, False)
    assert note.startswith("---\ntitle: GitHub Stars Index\n")
    assert 'github_user: "alice"' in note and "github_id: 17" in note and "total_repos: 2" in note
    assert "index_checksum:" in note
    assert validate_summary(snapshot.repos, body).passed


def test_empty_snapshot(snapshot):
    empty = replace(snapshot, repos=[])
    body = render_summary(empty, batch(empty))
    assert "暂无仓库" in body and validate_summary([], body).passed
