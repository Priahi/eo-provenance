"""STAC manifest builder and GeoParquet schema."""

import hashlib
import json
from pathlib import Path

import pytest
import shapely

from eoprov.manifest import ManifestError, build_manifest, read_manifest


def test_fixture_item_collection_builds_geoparquet(fixtures: Path, tmp_path: Path) -> None:
    out = tmp_path / "manifest.parquet"
    result = build_manifest(fixtures / "items.json", fixtures / "tiles", out)

    assert result.tile_count == 3
    assert result.tile_ids == ("scene-a", "scene-b/chip-0", "scene-b__chip-1")
    assert result.unreferenced_items == ("scene-c",)

    manifest = read_manifest(out)
    assert manifest.provenance["schema_version"] == 1
    assert manifest.geo["version"] == "1.1.0"
    assert manifest.geo["primary_column"] == "geometry"
    geometry = manifest.geo["columns"]["geometry"]
    assert geometry["encoding"] == "WKB"
    assert geometry["crs"]["id"] == {"authority": "OGC", "code": "CRS84"}
    assert geometry["bbox"] == [0.0, 0.0, 2.5, 3.5]

    rows = {row["tile_id"]: row for row in manifest.rows}
    scene_a = rows["scene-a"]
    assert scene_a["source_item"] == "scene-a"
    assert scene_a["source_collection"] == "demo-hls"
    assert scene_a["licence_spdx"] == "Apache-2.0"
    assert scene_a["licence_url"] is None
    assert json.loads(scene_a["processing_steps"]) == [{"name": "processing:level", "detail": "L2A"}]
    assert scene_a["hash_algorithm"] == "sha256"
    expected = hashlib.sha256(b"tile-scene-a").hexdigest()
    assert scene_a["content_hash"] == expected
    assert scene_a["tile_path"] == "scene-a.tif"
    assert [scene_a["xmin"], scene_a["ymin"], scene_a["xmax"], scene_a["ymax"]] == [0.0, 0.0, 1.0, 1.0]
    assert shapely.from_wkb(scene_a["geometry"]).geom_type == "Polygon"

    chip = rows["scene-b/chip-0"]
    other = rows["scene-b__chip-1"]
    assert chip["source_item"] == other["source_item"] == "scene-b"
    assert chip["licence_spdx"] is None
    assert chip["licence_url"] == "https://creativecommons.org/licenses/by/4.0/"
    assert json.loads(chip["processing_steps"]) == [
        {"name": "chip"},
        {"name": "scale", "detail": "reflectance"},
    ]
    assert chip["content_hash"] == hashlib.sha256(b"tile-scene-b-0").hexdigest()
    assert other["content_hash"] == hashlib.sha256(b"tile-scene-b-1").hexdigest()
    assert chip["content_hash"] != other["content_hash"]
    assert [chip["xmin"], chip["ymin"], chip["xmax"], chip["ymax"]] == [2.0, 3.0, 2.5, 3.5]


def test_directory_match_beats_file_stem(manifest_builder) -> None:
    items, tiles, out = manifest_builder(
        [
            {"id": "scene-a", "license": "MIT", "filename": "scene-b/scene-a.tif"},
            {"id": "scene-b", "license": "MIT", "filename": "scene-b/chip.tif"},
        ]
    )
    result = build_manifest(items, tiles, out)
    manifest = read_manifest(out)
    sources = {row["tile_id"]: row["source_item"] for row in manifest.rows}
    assert sources["scene-b/scene-a"] == "scene-b"
    assert result.tile_count == 2


def test_longest_prefix_wins(manifest_builder) -> None:
    items, tiles, out = manifest_builder(
        [
            {"id": "ab", "license": "MIT", "filename": "ab__1.tif"},
            {"id": "ab-cd", "license": "CC-BY-4.0", "filename": "ab-cd__0.tif"},
        ]
    )
    build_manifest(items, tiles, out)
    sources = {row["tile_id"]: row["source_item"] for row in read_manifest(out).rows}
    assert sources == {"ab__1": "ab", "ab-cd__0": "ab-cd"}


def test_single_feature_list_and_collection_fallback(tmp_path: Path) -> None:
    geometry = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
    }
    feature = {
        "type": "Feature",
        "id": "only",
        "geometry": geometry,
        "properties": {},
        "links": [],
    }
    single = tmp_path / "single.json"
    single.write_text(json.dumps(feature), encoding="utf-8")
    tiles = tmp_path / "tiles"
    tiles.mkdir()
    (tiles / "only.tif").write_bytes(b"one")
    build_manifest(single, tiles, tmp_path / "single.parquet")

    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([feature]), encoding="utf-8")
    build_manifest(listed, tiles, tmp_path / "list.parquet")

    collection = {
        "type": "FeatureCollection",
        "license": "mit",
        "features": [feature],
    }
    (tmp_path / "collection.json").write_text(json.dumps(collection), encoding="utf-8")
    build_manifest(tmp_path / "collection.json", tiles, tmp_path / "collection.parquet")
    row = read_manifest(tmp_path / "collection.parquet").rows[0]
    assert row["licence_spdx"] == "MIT"


def test_unmatched_tile_does_not_write(manifest_builder, tmp_path: Path) -> None:
    items, tiles, out = manifest_builder([{"id": "scene-a", "license": "MIT"}])
    (tiles / "orphan.tif").write_bytes(b"nope")
    with pytest.raises(ManifestError, match="orphan.tif"):
        build_manifest(items, tiles, out)
    assert not out.exists()


def test_rejects_broken_stac(tmp_path: Path) -> None:
    tiles = tmp_path / "tiles"
    tiles.mkdir()
    (tiles / "a.tif").write_bytes(b"a")
    broken = tmp_path / "items.json"
    broken.write_text(json.dumps({"type": "Catalog"}), encoding="utf-8")
    with pytest.raises(ManifestError, match="Feature"):
        build_manifest(broken, tiles, tmp_path / "out.parquet")

    duplicate = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "a",
                "geometry": {"type": "Point", "coordinates": [0, 0]},
                "properties": {"license": "MIT"},
            },
            {
                "type": "Feature",
                "id": "a",
                "geometry": {"type": "Point", "coordinates": [1, 1]},
                "properties": {"license": "MIT"},
            },
        ],
    }
    broken.write_text(json.dumps(duplicate), encoding="utf-8")
    with pytest.raises(ManifestError, match="duplicate STAC item id"):
        build_manifest(broken, tiles, tmp_path / "out.parquet")


def test_item_without_geometry_fails(manifest_builder) -> None:
    items, tiles, out = manifest_builder([{"id": "scene-a", "license": "MIT", "geometry": None}])
    with pytest.raises(ManifestError, match="no geometry"):
        build_manifest(items, tiles, out)


def test_hidden_paths_are_ignored(manifest_builder) -> None:
    items, tiles, out = manifest_builder([{"id": "scene-a", "license": "MIT", "content": b"visible"}])
    hidden = tiles / ".cache"
    hidden.mkdir()
    (hidden / "scene-a.tif").write_bytes(b"hidden")
    (tiles / ".secret.tif").write_bytes(b"secret")
    result = build_manifest(items, tiles, out)
    assert result.tile_count == 1
    assert result.tile_ids == ("scene-a",)


def test_symlink_outside_tiles_is_rejected(manifest_builder, tmp_path: Path) -> None:
    items, tiles, out = manifest_builder([{"id": "scene-a", "license": "MIT", "filename": "keep.tif"}])
    outside = tmp_path / "secret.bin"
    outside.write_bytes(b"secret")
    (tiles / "scene-a.tif").symlink_to(outside)
    with pytest.raises(ManifestError, match="escapes"):
        build_manifest(items, tiles, out)
