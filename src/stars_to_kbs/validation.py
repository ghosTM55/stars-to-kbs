"""Match actual Markdown records to the source snapshot."""

from collections import Counter
from dataclasses import dataclass
import re

from .models import Repository


@dataclass
class ValidationResult:
    expected: int
    present: int
    missing: list[str]
    extra: list[str]
    duplicates: list[str]
    invalid: list[str]

    @property
    def passed(self) -> bool:
        return not (self.missing or self.extra or self.duplicates or self.invalid)

    def report(self) -> str:
        lines = [f"Expected repositories: {self.expected}", f"Repository headings: {self.present}"]
        for label, names in (
            ("Missing", self.missing),
            ("Unexpected", self.extra),
            ("Duplicate", self.duplicates),
            ("Invalid entry", self.invalid),
        ):
            if names:
                lines.append(f"{label}: " + ", ".join(names[:10]))
        lines.append("Validation: PASS" if self.passed else "Validation: FAIL")
        return "\n".join(lines)


def validate_summary(repos: list[Repository], markdown: str) -> ValidationResult:
    expected = {r.full_name: r for r in repos}
    blocks = re.split(r"^####[ \t]+", markdown, flags=re.M)[1:]
    seen = Counter()
    invalid = []
    if not markdown.startswith(("## 分类目录\n", "## Categories\n")) or re.search(
        r"^\s*(```|~~~)", markdown, re.M
    ):
        invalid.append("invalid index structure")
    for block in blocks:
        lines = block.splitlines()
        name = lines[0].strip() if lines else ""
        seen[name] += 1
        if repo := expected.get(name):
            facts = [line.replace("：", ": ", 1) for line in lines[1:3]]
            if facts != [f"- GitHub: {repo.html_url}", f"- Stars: {repo.stars:,}"]:
                invalid.append(name)
                continue
            details = lines[3:]
            if repo.archived and details and details[0] in {"- Archived", "- 已归档"}:
                details = details[1:]
            fields = []
            for line in details:
                if not line:
                    break
                parts = re.split(r"：|: ", line, maxsplit=1)
                if len(parts) != 2 or not parts[1].strip():
                    invalid.append(name)
                    break
                fields.append(parts[0])
            if fields not in (
                ["- 简介"],
                ["- Description"],
                ["- 一句话总结", "- 为什么值得关注", "- 适合用途"],
                ["- Summary", "- Why it matters", "- Use case"],
            ):
                invalid.append(name)
    return ValidationResult(
        len(repos),
        len(blocks),
        sorted(expected.keys() - seen.keys()),
        sorted(seen.keys() - expected.keys()),
        sorted(k for k, count in seen.items() if count > 1),
        invalid,
    )
