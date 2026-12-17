"""Weights-register schema, lookup, and the seeded public entries."""

from datetime import date
from pathlib import Path

import pytest
import yaml

from eoprov.register import RegisterError, load_register, lookup_weights

SEEDED = {
    "prithvi-eo-2.0": ("Apache-2.0", "yes"),
    "prithvi-eo-2.0-300m-tl": ("Apache-2.0", "yes"),
    "prithvi-eo-2.0-600m-tl": ("Apache-2.0", "yes"),
    "prithvi-eo-1.0-100m": ("Apache-2.0", "yes"),
    "prithvi-wxc-1.0-2300m": ("CDLA-Permissive-2.0", "yes"),
    "prithvi-wxc-1.0-2300m-rollout": ("Apache-2.0", "yes"),
    "terramind-1.0-large": ("Apache-2.0", "yes"),
    "clay-v1.5": ("Apache-2.0", "yes"),
    "dofa": ("CC-BY-4.0", "yes"),
    "copernicus-fm": ("CC-BY-4.0", "yes"),
    "olmoearth-v1-base": ("OlmoEarth-Artifact-License", "unclear"),
    "satmae": ("CC-BY-4.0", "unclear"),
    "satclip-vit16-l40": ("MIT", "yes"),
    "satlaspretrain": ("ODC-By-1.0", "yes"),
    "anysat": ("MIT", "yes"),
    "spectralgpt": ("unclear", "unclear"),
    "panopticon": ("CC-BY-4.0", "yes"),
    "croma": ("unclear", "unclear"),
    "remoteclip": ("unclear", "unclear"),
    "scale-mae": ("unclear", "unclear"),
    "alphaearth-foundations": ("unclear", "unclear"),
}


def test_seed_register_matches_verified_reads() -> None:
    entries = load_register()
    found = {entry.id: entry for entry in entries}
    assert set(found) == set(SEEDED)
    today = date.today()
    for entry_id, (licence, commercial) in SEEDED.items():
        entry = found[entry_id]
        assert entry.licence == licence
        assert entry.commercial_use == commercial
        assert entry.verification == "verified"
        assert entry.date_read == "2026-12-17"
        assert date.fromisoformat(entry.date_read) <= today
        assert entry.source_url.startswith("https://")
        assert "example.com" not in entry.source_url
        if commercial != "yes":
            assert len(entry.notes.strip()) >= 40
        if licence == "unclear":
            assert commercial == "unclear"


def test_lookup_id_and_alias() -> None:
    entry = lookup_weights("Prithvi-EO-2.0")
    assert entry is not None
    assert entry.id == "prithvi-eo-2.0"
    assert entry.commercial_use == "yes"
    alias = lookup_weights("prithvi-100m")
    assert alias is not None
    assert alias.id == "prithvi-eo-1.0-100m"
    assert lookup_weights("not-a-model") is None
    assert lookup_weights("  ") is None


def test_unquoted_yaml_yes_and_date(tmp_path: Path) -> None:
    text = """
schema_version: 1
id: demo
name: Demo
provider: Example
source_url: https://example.com/demo
date_read: 2026-12-17
licence: Apache-2.0
commercial_use: yes
verification: verified
"""
    (tmp_path / "demo.yaml").write_text(text, encoding="utf-8")
    entry = load_register(tmp_path)[0]
    assert entry.commercial_use == "yes"
    assert entry.date_read == "2026-12-17"


def test_rejects_invalid_entries(tmp_path: Path) -> None:
    cases = [
        ("demo.yaml", _entry(comment="nope"), "Additional properties"),
        ("demo.yaml", _entry(licence="unclear", commercial_use="yes", notes="because"), "commercial_use unclear"),
        ("demo.yaml", _entry(commercial_use="no"), "notes are required"),
        ("other.yaml", _entry(), "file name must match id"),
        ("demo.yaml", _entry(source_url="ftp://example.com/demo"), "source_url"),
        ("demo.yaml", _entry(date_read="2026-13-40"), "date_read"),
    ]
    for name, payload, match in cases:
        directory = tmp_path / match.replace(" ", "-")
        directory.mkdir()
        _write(directory / name, payload)
        with pytest.raises(RegisterError, match=match):
            load_register(directory)


def test_duplicate_alias_is_rejected(tmp_path: Path) -> None:
    _write(tmp_path / "one.yaml", _entry(id="one", aliases=["shared"]))
    _write(tmp_path / "two.yaml", _entry(id="two", aliases=["shared"], source_url="https://example.com/two"))
    with pytest.raises(RegisterError, match="collides"):
        load_register(tmp_path)


def _entry(**overrides) -> dict:
    payload = {
        "schema_version": 1,
        "id": "demo",
        "name": "Demo",
        "provider": "Example",
        "source_url": "https://example.com/demo",
        "date_read": "2026-12-17",
        "licence": "Apache-2.0",
        "commercial_use": "yes",
        "verification": "verified",
    }
    payload.update(overrides)
    return payload


def _write(path: Path, payload: dict) -> None:
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
