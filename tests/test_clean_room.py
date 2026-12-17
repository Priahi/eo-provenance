"""The package stays free of client names and em dashes."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Split so this file does not itself contain the banned strings.
BANNED = (
    "al" "pyne",
    "sp" "arc",
    "terra" "scope",
    "defense" "scope",
    "trace" "os",
    "at" "las",
    "cas" "cade",
    "vi" "per",
    "plan" "et",
    "sky" "watch",
)
EM_DASH = "\u2014"
TEXT_SUFFIXES = {".py", ".md", ".yml", ".yaml", ".json", ".toml", ".txt"}
SKIP = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "venv",
}


def test_repository_has_no_internal_branding() -> None:
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(token) for token in BANNED) + r")\b")
    offenders: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in SKIP or part.endswith(".egg-info") for part in path.parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name != "LICENSE":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in pattern.finditer(text.casefold()):
            offenders.append(f"{path.relative_to(ROOT)}: {match.group(0)}")
        if EM_DASH in text:
            offenders.append(f"{path.relative_to(ROOT)}: em dash")
    assert offenders == []
