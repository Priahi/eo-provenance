"""Policy roll-up, schema failures, and hash checks."""

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from eoprov.checker import check_manifest
from eoprov.licences import CustomPolicy, LicenceClass
from eoprov.manifest import build_manifest, read_manifest

POLICIES = [
    ("commercial", "Apache-2.0", None, 0, None, None),
    ("commercial", "MIT", None, 0, None, None),
    ("commercial", "CC0-1.0", None, 0, None, None),
    ("commercial", "CDLA-Permissive-2.0", None, 0, None, None),
    ("commercial", "CC-BY-4.0", None, 0, "ATTRIBUTION_REQUIRED", "warning"),
    ("commercial", "ODC-By-1.0", None, 0, "ATTRIBUTION_REQUIRED", "warning"),
    ("commercial", "CC-BY-SA-4.0", None, 1, "SHARE_ALIKE", "error"),
    ("commercial", "GPL-3.0-only", None, 1, "SHARE_ALIKE", "error"),
    ("commercial", "ODbL-1.0", None, 1, "SHARE_ALIKE", "error"),
    ("commercial", "CC-BY-NC-4.0", None, 1, "NONCOMMERCIAL", "error"),
    ("commercial", "CC-BY-NC-SA-4.0", None, 1, "NONCOMMERCIAL", "error"),
    ("commercial", "CC-BY-ND-4.0", None, 1, "NO_DERIVATIVES", "error"),
    ("commercial", "CC-BY-NC-ND-4.0", None, 1, "NO_DERIVATIVES", "error"),
    ("commercial", "proprietary", None, 1, "PROPRIETARY", "error"),
    ("commercial", "various", None, 1, "UNCLEAR", "error"),
    ("commercial", "CC-BY-NC", None, 1, "UNCLEAR", "error"),
    ("commercial", None, "https://example.com/terms", 1, "UNCLEAR", "error"),
    ("commercial", None, None, 1, "MISSING_LICENCE", "error"),
    ("research-noncommercial", "Apache-2.0", None, 0, None, None),
    ("research-noncommercial", "CC-BY-4.0", None, 0, None, None),
    ("research-noncommercial", "CC-BY-SA-4.0", None, 0, None, None),
    ("research-noncommercial", "GPL-3.0", None, 0, None, None),
    ("research-noncommercial", "CC-BY-NC-4.0", None, 0, None, None),
    ("research-noncommercial", "CC-BY-NC-SA-4.0", None, 0, None, None),
    ("research-noncommercial", "CC-BY-ND-4.0", None, 1, "NO_DERIVATIVES", "error"),
    ("research-noncommercial", "CC-BY-NC-ND-4.0", None, 1, "NO_DERIVATIVES", "error"),
    ("research-noncommercial", "proprietary", None, 1, "PROPRIETARY", "error"),
    ("research-noncommercial", "various", None, 1, "UNCLEAR", "error"),
    ("research-noncommercial", None, None, 1, "MISSING_LICENCE", "error"),
    ("permissive-only", "Apache-2.0", None, 0, None, None),
    ("permissive-only", "MIT", None, 0, None, None),
    ("permissive-only", "BSD-3-Clause", None, 0, None, None),
    ("permissive-only", "ISC", None, 0, None, None),
    ("permissive-only", "CC0-1.0", None, 0, None, None),
    ("permissive-only", "Unlicense", None, 0, None, None),
    ("permissive-only", "CDLA-Permissive-2.0", None, 0, None, None),
    ("permissive-only", "CC-BY-4.0", None, 1, "ATTRIBUTION_REQUIRED", "error"),
    ("permissive-only", "ODC-By-1.0", None, 1, "ATTRIBUTION_REQUIRED", "error"),
    ("permissive-only", "CC-BY-SA-4.0", None, 1, "SHARE_ALIKE", "error"),
    ("permissive-only", "GPL-3.0-only", None, 1, "SHARE_ALIKE", "error"),
    ("permissive-only", "CC-BY-NC-4.0", None, 1, "NONCOMMERCIAL", "error"),
    ("permissive-only", "proprietary", None, 1, "PROPRIETARY", "error"),
    ("permissive-only", None, "https://example.com/terms", 1, "UNCLEAR", "error"),
]


@pytest.mark.parametrize(("policy", "licence", "link", "exit_code", "code", "severity"), POLICIES)
def test_policy_matrix(manifest_builder, policy, licence, link, exit_code, code, severity) -> None:
    items, tiles, out = manifest_builder(
        [{"id": "tile", "license": licence, "link": link, "content": b"bytes"}]
    )
    build_manifest(items, tiles, out)
    report = check_manifest(out, policy, tiles_dir=tiles)
    assert report.exit_code == exit_code
    assert report.ok is (exit_code == 0)
    assert report.policy == policy
    if code is None:
        assert report.flags == ()
        assert report.hash_checks["files_checked"] == 1
        return
    flags = [flag for flag in report.flags if flag.code == code]
    assert len(flags) == 1
    assert flags[0].severity == severity
    assert flags[0].tile_ids == ("tile",)


def test_mixed_classes_warn_when_every_tile_passes(manifest_builder) -> None:
    items, tiles, out = manifest_builder(
        [
            {"id": "permissive", "license": "Apache-2.0"},
            {"id": "attribution", "license": "CC-BY-4.0"},
        ]
    )
    build_manifest(items, tiles, out)
    report = check_manifest(out, "commercial")
    assert report.exit_code == 0
    assert report.summary["by_class"] == {"attribution": 1, "permissive": 1}
    mixed = next(flag for flag in report.flags if flag.code == "MIXED")
    assert mixed.severity == "warning"
    warning = next(flag for flag in report.flags if flag.code == "ATTRIBUTION_REQUIRED")
    assert warning.severity == "warning"


def test_same_class_different_licences_are_not_mixed(manifest_builder) -> None:
    items, tiles, out = manifest_builder(
        [
            {"id": "apache", "license": "Apache-2.0"},
            {"id": "mit", "license": "MIT"},
        ]
    )
    build_manifest(items, tiles, out)
    report = check_manifest(out, "permissive-only")
    assert report.exit_code == 0
    assert report.flags == ()
    assert report.summary["by_licence"] == {"Apache-2.0": 1, "MIT": 1}


def test_mixed_failure_is_an_error(manifest_builder) -> None:
    items, tiles, out = manifest_builder(
        [
            {"id": "ok", "license": "Apache-2.0"},
            {"id": "nc", "license": "CC-BY-NC-4.0"},
        ]
    )
    build_manifest(items, tiles, out)
    report = check_manifest(out, "commercial")
    assert report.exit_code == 1
    codes = {flag.code: flag.severity for flag in report.flags}
    assert codes["NONCOMMERCIAL"] == "error"
    assert codes["MIXED"] == "error"
    noncommercial = next(flag for flag in report.flags if flag.code == "NONCOMMERCIAL")
    assert noncommercial.tile_ids == ("nc",)
    assert noncommercial.licences == ("CC-BY-NC-4.0",)


def test_hash_mismatch_and_missing_file(manifest_builder) -> None:
    items, tiles, out = manifest_builder([{"id": "tile", "license": "MIT", "content": b"original"}])
    build_manifest(items, tiles, out)
    (tiles / "tile.tif").write_bytes(b"tampered")
    mismatch = check_manifest(out, "commercial", tiles_dir=tiles)
    assert mismatch.exit_code == 2
    assert any(flag.code == "HASH_MISMATCH" for flag in mismatch.flags)
    assert mismatch.hash_checks["mismatches"][0]["tile_id"] == "tile"
    assert mismatch.hash_checks["mismatches"][0]["expected"] != mismatch.hash_checks["mismatches"][0]["actual"]

    (tiles / "tile.tif").unlink()
    missing = check_manifest(out, "commercial", tiles_dir=tiles)
    assert missing.exit_code == 2
    assert any(flag.code == "HASH_FILE_MISSING" for flag in missing.flags)


def test_invalid_hash_and_unsafe_path(manifest_builder) -> None:
    items, tiles, out = manifest_builder([{"id": "tile", "license": "MIT", "content": b"original"}])
    build_manifest(items, tiles, out)
    original = read_manifest(out).rows[0]["content_hash"]
    _rewrite(out, lambda rows: rows[0].__setitem__("content_hash", original.upper()))
    invalid = check_manifest(out, "commercial", tiles_dir=tiles)
    assert invalid.exit_code == 2
    assert any(flag.code == "HASH_INVALID" for flag in invalid.flags)

    def corrupt_path(rows) -> None:
        rows[0]["content_hash"] = original
        rows[0]["tile_path"] = "../secret.tif"

    _rewrite(out, corrupt_path)
    unsafe = check_manifest(out, "commercial", tiles_dir=tiles)
    assert unsafe.exit_code == 2
    assert any(flag.code == "TILE_PATH_UNSAFE" for flag in unsafe.flags)
    assert unsafe.hash_checks["files_checked"] == 0


def test_integrity_failure_outranks_policy_failure(manifest_builder) -> None:
    items, tiles, out = manifest_builder(
        [{"id": "tile", "license": "CC-BY-NC-4.0", "content": b"original"}]
    )
    build_manifest(items, tiles, out)
    (tiles / "tile.tif").write_bytes(b"tampered")
    report = check_manifest(out, "commercial", tiles_dir=tiles)
    assert report.exit_code == 2
    codes = {flag.code for flag in report.flags}
    assert "HASH_MISMATCH" in codes
    assert "NONCOMMERCIAL" in codes


def test_schema_failures(manifest_builder, tmp_path) -> None:
    items, tiles, out = manifest_builder([{"id": "tile", "license": "MIT"}, {"id": "other", "license": "MIT"}])
    build_manifest(items, tiles, out)

    duplicate = tmp_path / "duplicate.parquet"
    _rewrite(out, lambda rows: rows[1].__setitem__("tile_id", rows[0]["tile_id"]), destination=duplicate)
    report = check_manifest(duplicate, "commercial")
    assert report.exit_code == 2
    assert report.flags[0].code == "SCHEMA"
    assert "duplicate tile id" in report.flags[0].message

    empty = tmp_path / "empty.parquet"
    table = pq.read_table(out)
    pq.write_table(table.slice(0, 0), empty, compression="none")
    empty_report = check_manifest(empty, "research-noncommercial")
    assert empty_report.exit_code == 1
    assert empty_report.flags[0].code == "EMPTY_MANIFEST"

    broken = tmp_path / "broken.parquet"
    pq.write_table(pa.table({"tile_id": ["only"]}), broken)
    broken_report = check_manifest(broken, "permissive-only")
    assert broken_report.exit_code == 2
    assert "missing columns" in broken_report.flags[0].message

    missing = check_manifest(tmp_path / "no-such.parquet", "commercial")
    assert missing.exit_code == 2
    assert missing.flags[0].code == "SCHEMA"

    absent_tiles = check_manifest(out, "commercial", tiles_dir=tmp_path / "missing-tiles")
    assert absent_tiles.exit_code == 2
    assert any(flag.code == "TILES_DIR_MISSING" for flag in absent_tiles.flags)


def test_without_tiles_dir_does_not_read_files(manifest_builder) -> None:
    items, tiles, out = manifest_builder([{"id": "tile", "license": "MIT", "content": b"original"}])
    build_manifest(items, tiles, out)
    (tiles / "tile.tif").write_bytes(b"tampered")
    report = check_manifest(out, "commercial")
    assert report.exit_code == 0
    assert report.hash_checks["files_checked"] == 0
    manifest = read_manifest(out)
    assert manifest.rows[0]["content_hash"]


def test_custom_policy_can_deny_permissive(manifest_builder) -> None:
    items, tiles, out = manifest_builder([{"id": "tile", "license": "MIT", "content": b"bytes"}])
    build_manifest(items, tiles, out)
    policy = CustomPolicy.build(
        "deny-permissive",
        deny=set(LicenceClass),
    )
    report = check_manifest(out, policy, tiles_dir=tiles)
    assert report.policy == "deny-permissive"
    assert report.exit_code == 1
    flag = next(item for item in report.flags if item.code == "PERMISSIVE")
    assert flag.severity == "error"
    assert flag.tile_ids == ("tile",)


def test_backslash_tile_path_is_unsafe(manifest_builder) -> None:
    items, tiles, out = manifest_builder([{"id": "tile", "license": "MIT", "content": b"original"}])
    build_manifest(items, tiles, out)
    original = read_manifest(out).rows[0]["content_hash"]

    def corrupt_path(rows) -> None:
        rows[0]["content_hash"] = original
        rows[0]["tile_path"] = "scene\\tile.tif"

    _rewrite(out, corrupt_path)
    report = check_manifest(out, "commercial", tiles_dir=tiles)
    assert report.exit_code == 2
    assert any(flag.code == "TILE_PATH_UNSAFE" for flag in report.flags)
    assert report.hash_checks["files_checked"] == 0


def test_unknown_policy(tmp_path) -> None:
    with pytest.raises(ValueError, match="unknown policy"):
        check_manifest(tmp_path / "missing.parquet", "ship-it")


def _rewrite(path, mutate, destination=None) -> None:
    table = pq.read_table(path)
    rows = table.to_pylist()
    mutate(rows)
    rewritten = pa.Table.from_pylist(rows, schema=table.schema)
    pq.write_table(rewritten, destination or path, compression="none")
