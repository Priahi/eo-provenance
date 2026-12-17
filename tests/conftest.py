"""Shared builders for manifest tests."""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPO = FIXTURES.parents[1]


def _polygon(index: int) -> dict:
    origin = float(index)
    return {
        "type": "Polygon",
        "coordinates": [
            [[origin, 0.0], [origin + 1.0, 0.0], [origin + 1.0, 1.0], [origin, 1.0], [origin, 0.0]]
        ],
    }


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


@pytest.fixture
def repo() -> Path:
    return REPO


@pytest.fixture
def manifest_builder(tmp_path: Path):
    def build(entries: list[dict], *, collection_licence: str | None = None) -> tuple[Path, Path, Path]:
        features = []
        tiles = tmp_path / "tiles"
        tiles.mkdir()
        for index, entry in enumerate(entries):
            properties: dict = {"datetime": "2024-01-01T00:00:00Z"}
            if entry.get("license") is not None:
                properties["license"] = entry["license"]
            if entry.get("level") is not None:
                properties["processing:level"] = entry["level"]
            if entry.get("steps") is not None:
                properties["eoprov:steps"] = entry["steps"]
            links = []
            if entry.get("link"):
                links.append({"rel": "license", "href": entry["link"]})
            feature = {
                "type": "Feature",
                "stac_version": "1.0.0",
                "id": entry["id"],
                "geometry": entry.get("geometry", _polygon(index)),
                "properties": properties,
                "links": links,
            }
            if entry.get("collection"):
                feature["collection"] = entry["collection"]
            features.append(feature)
            relative = entry.get("filename", f"{entry['id']}.tif")
            target = tiles / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            content = entry.get("content", f"tile-{entry['id']}-{index}".encode())
            target.write_bytes(content)
        body: dict = {"type": "FeatureCollection", "features": features}
        if collection_licence is not None:
            body["license"] = collection_licence
        items = tmp_path / f"items-{len(list(tmp_path.glob('items-*.json')))}.json"
        items.write_text(json.dumps(body), encoding="utf-8")
        out = tmp_path / f"manifest-{items.stem}.parquet"
        return items, tiles, out

    return build
