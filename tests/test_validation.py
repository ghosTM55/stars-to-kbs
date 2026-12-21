import pytest

from stars_to_kbs.validation import validate_summary
from stars_to_kbs.summarize import checked_entries
from conftest import explanation


@pytest.mark.parametrize(
    "body",
    [
        "#### owner/repo1",
        "```md\n#### owner/repo1\n```",
        "#### owner/repo1\n- GitHub: x\n- Stars: 1\n- Description: Hello",
        "#### owner/repo1\n- GitHub: https://github.com/owner/repo1\n- Stars: 10\n- Description: Hello",
        "#### owner/repo1\n- GitHub: https://github.com/owner/repo1\n- Stars: 1",
    ],
)
def test_rejects_incomplete_or_wrong_facts(snapshot, body):
    assert not validate_summary(snapshot.repos[:1], "## Categories\n\n" + body).passed


def test_reports_missing_extra_and_duplicate(snapshot):
    result = validate_summary(snapshot.repos, "#### owner/repo1\n#### owner/repo1\n#### extra/repo\n")
    assert not result.passed
    assert result.missing == ["owner/repo2"]
    assert result.duplicates == ["owner/repo1"]
    assert result.extra == ["extra/repo"]


@pytest.mark.parametrize(
    "bad",
    [
        [],
        [explanation("2")],
        [explanation("1")] * 2,
        [dict(explanation("1"), stars=42)],
        [dict(explanation("1"), summary="")],
        [dict(explanation("1"), category="invented")],
        [dict(explanation("1"), why="text\n#### other/name")],
        [dict(explanation("1"), why=None)],
    ],
)
def test_checked_entries_rejects_invalid_model_responses(bad):
    with pytest.raises(ValueError):
        checked_entries(bad, {"1"})
