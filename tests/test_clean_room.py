"""The package stays free of client and internal project branding."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Split so this file does not itself contain the banned strings.
BANNED = (
    "al" "pyne",
    "sp" "arc",
    "terra" "scope",
    "defense" "scope",
    "trace" "os",
    "atlas" " t1",
)
TEXT_SUFFIXES = {".py", ".md", ".yml", ".yaml", ".json", ".toml", ".txt"}


def test_repository_has_no_internal_branding() -> None:
    offenders: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name != "LICENSE":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").casefold()
        for token in BANNED:
            if token in text:
                offenders.append(f"{path.relative_to(ROOT)}: {token}")
    assert offenders == []
