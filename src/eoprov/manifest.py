"""GeoParquet manifest schema and the STAC tile builder."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import shapely
import shapely.geometry
from shapely.errors import ShapelyError

from eoprov.hashing import sha256_file
from eoprov.licences import canonicalize_licence_token, is_url

SCHEMA_VERSION = 1
HASH_ALGORITHM = "sha256"

TILE_SUFFIXES = {
    ".bin",
    ".jp2",
    ".jpeg",
    ".jpg",
    ".nc",
    ".npy",
    ".png",
    ".tif",
    ".tiff",
    ".webp",
}

REQUIRED_COLUMNS = (
    "tile_id",
    "geometry",
    "xmin",
    "ymin",
    "xmax",
    "ymax",
    "source_item",
    "source_collection",
    "licence_spdx",
    "licence_url",
    "processing_steps",
    "content_hash",
    "hash_algorithm",
    "tile_path",
)

_CRS84: dict[str, Any] = {
    "type": "GeographicCRS",
    "name": "WGS 84 longitude-latitude",
    "datum": {
        "type": "GeodeticReferenceFrame",
        "name": "World Geodetic System 1984",
        "ellipsoid": {
            "name": "WGS 84",
            "semi_major_axis": 6378137,
            "inverse_flattening": 298.257223563,
        },
    },
    "coordinate_system": {
        "subtype": "ellipsoidal",
        "axis": [
            {
                "name": "Geodetic longitude",
                "abbreviation": "Lon",
                "direction": "east",
                "unit": "degree",
            },
            {
                "name": "Geodetic latitude",
                "abbreviation": "Lat",
                "direction": "north",
                "unit": "degree",
            },
        ],
    },
    "id": {"authority": "OGC", "code": "CRS84"},
}


class ManifestError(Exception):
    """The STAC file, the tile directory, or the manifest itself is invalid."""

    def __init__(self, messages: str | Iterable[str]) -> None:
        if isinstance(messages, str):
            self.messages = [messages]
        else:
            self.messages = list(messages)
        super().__init__("\n".join(self.messages))


@dataclass(frozen=True)
class BuildResult:
    out_path: Path
    tile_count: int
    tile_ids: tuple[str, ...]
    unreferenced_items: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": True,
            "tiles": self.tile_count,
            "tile_ids": list(self.tile_ids),
            "unreferenced_items": list(self.unreferenced_items),
            "out": str(self.out_path),
            "exit_code": 0,
        }


@dataclass(frozen=True)
class Manifest:
    rows: tuple[dict[str, Any], ...]
    geo: dict[str, Any]
    provenance: dict[str, Any]


def arrow_schema() -> pa.Schema:
    fields = [
        pa.field("tile_id", pa.string(), nullable=False),
        pa.field("geometry", pa.binary(), nullable=False),
        pa.field("xmin", pa.float64(), nullable=False),
        pa.field("ymin", pa.float64(), nullable=False),
        pa.field("xmax", pa.float64(), nullable=False),
        pa.field("ymax", pa.float64(), nullable=False),
        pa.field("source_item", pa.string(), nullable=False),
        pa.field("source_collection", pa.string(), nullable=True),
        pa.field("licence_spdx", pa.string(), nullable=True),
        pa.field("licence_url", pa.string(), nullable=True),
        pa.field("processing_steps", pa.string(), nullable=False),
        pa.field("content_hash", pa.string(), nullable=False),
        pa.field("hash_algorithm", pa.string(), nullable=False),
        pa.field("tile_path", pa.string(), nullable=False),
    ]
    return pa.schema(fields)


def build_manifest(items_path: Path | str, tiles_dir: Path | str, out_path: Path | str) -> BuildResult:
    """Build a GeoParquet manifest from a STAC item file and a directory of tiles.

    Tile files are matched to items in this order: the nearest parent directory
    whose name is an item id; the file stem; the longest item id that is a
    ``__`` prefix of the stem (``item-id__chip.tif``). Geometry is the source
    item footprint in CRS84 (longitude, latitude), copied onto every tile from
    that item. The content hash is SHA-256 of the tile bytes.
    """
    items_file = Path(items_path)
    root = Path(tiles_dir)
    destination = Path(out_path)
    items, fallback_licence = _load_items(items_file)
    if not root.is_dir():
        raise ManifestError(f"tiles directory does not exist: {root}")

    item_ids = {item["id"] for item in items}
    by_id = {item["id"]: item for item in items}
    tile_files = _tile_files(root)
    if not tile_files:
        raise ManifestError(f"no tile files found in {root}")

    unmatched: list[str] = []
    staged: list[tuple[Path, str, str]] = []
    seen_ids: set[str] = set()
    for path in tile_files:
        matched = _match_tile(path, root, item_ids)
        rel = path.relative_to(root).as_posix()
        if matched is None:
            unmatched.append(rel)
            continue
        item_id, tile_id = matched
        if tile_id in seen_ids:
            raise ManifestError(f"duplicate tile id: {tile_id}")
        seen_ids.add(tile_id)
        staged.append((path, item_id, tile_id))
    if unmatched:
        raise ManifestError("tiles do not match a STAC item: " + ", ".join(unmatched))

    rows: list[dict[str, Any]] = []
    geometry_types: set[str] = set()
    for path, item_id, tile_id in staged:
        item = by_id[item_id]
        wkb, xmin, ymin, xmax, ymax, geom_type = _item_geometry(item)
        geometry_types.add(geom_type)
        spdx, url = _extract_licence(item, fallback_licence)
        rel = path.relative_to(root).as_posix()
        rows.append(
            {
                "tile_id": tile_id,
                "geometry": wkb,
                "xmin": xmin,
                "ymin": ymin,
                "xmax": xmax,
                "ymax": ymax,
                "source_item": item_id,
                "source_collection": _collection(item),
                "licence_spdx": spdx,
                "licence_url": url,
                "processing_steps": json.dumps(_processing_steps(item), separators=(",", ":")),
                "content_hash": sha256_file(path),
                "hash_algorithm": HASH_ALGORITHM,
                "tile_path": rel,
            }
        )
    rows.sort(key=lambda row: row["tile_id"])
    _write_table(destination, rows, sorted(geometry_types))
    used = {row["source_item"] for row in rows}
    unreferenced = tuple(sorted(item_id for item_id in item_ids if item_id not in used))
    return BuildResult(
        out_path=destination,
        tile_count=len(rows),
        tile_ids=tuple(row["tile_id"] for row in rows),
        unreferenced_items=unreferenced,
    )


def read_manifest(path: Path | str) -> Manifest:
    """Read a manifest and reject files that do not match this schema."""
    source = Path(path)
    try:
        table = pq.read_table(source)
    except pa.ArrowInvalid as exc:
        raise ManifestError(f"cannot read manifest: {exc}") from exc
    errors = _schema_errors(table)
    if errors:
        raise ManifestError(errors)
    geo = json.loads(table.schema.metadata[b"geo"])
    provenance = json.loads(table.schema.metadata[b"eoprov"])
    columns = {name: table.column(name).to_pylist() for name in REQUIRED_COLUMNS}
    rows: list[dict[str, Any]] = []
    count = table.num_rows
    for index in range(count):
        rows.append({name: columns[name][index] for name in REQUIRED_COLUMNS})
    return Manifest(rows=tuple(rows), geo=geo, provenance=provenance)


def _schema_errors(table: pa.Table) -> list[str]:
    errors: list[str] = []
    missing = [name for name in REQUIRED_COLUMNS if name not in table.column_names]
    if missing:
        errors.append("missing columns: " + ", ".join(missing))
        return errors
    metadata = table.schema.metadata or {}
    errors.extend(_metadata_errors(metadata))
    errors.extend(_type_errors(table))
    if errors:
        return errors
    columns = {name: table.column(name).to_pylist() for name in REQUIRED_COLUMNS}
    seen: dict[str, int] = {}
    for index in range(table.num_rows):
        tile_id = columns["tile_id"][index]
        label = tile_id if isinstance(tile_id, str) and tile_id else f"row {index}"
        row_errors = _row_errors(columns, index, label)
        if isinstance(tile_id, str) and tile_id:
            if tile_id in seen:
                row_errors.append(f"duplicate tile id: {tile_id}")
            seen[tile_id] = index
        errors.extend(row_errors)
    return errors


def _metadata_errors(metadata: dict[bytes, bytes]) -> list[str]:
    errors: list[str] = []
    raw_geo = metadata.get(b"geo")
    if raw_geo is None:
        errors.append("missing GeoParquet geo metadata")
    else:
        try:
            geo = json.loads(raw_geo)
        except json.JSONDecodeError:
            errors.append("GeoParquet geo metadata is not JSON")
        else:
            if geo.get("primary_column") != "geometry":
                errors.append("GeoParquet primary_column must be geometry")
            column = (geo.get("columns") or {}).get("geometry") or {}
            if column.get("encoding") != "WKB":
                errors.append("geometry encoding must be WKB")
    raw_extra = metadata.get(b"eoprov")
    if raw_extra is None:
        errors.append("missing eoprov metadata")
    else:
        try:
            extra = json.loads(raw_extra)
        except json.JSONDecodeError:
            errors.append("eoprov metadata is not JSON")
        else:
            if extra.get("schema_version") != SCHEMA_VERSION:
                errors.append(f"unsupported schema_version: {extra.get('schema_version')!r}")
    return errors


def _type_errors(table: pa.Table) -> list[str]:
    errors: list[str] = []
    string_columns = (
        "tile_id",
        "source_item",
        "source_collection",
        "licence_spdx",
        "licence_url",
        "processing_steps",
        "content_hash",
        "hash_algorithm",
        "tile_path",
    )
    for name in string_columns:
        if not _is_string(table.schema.field(name).type):
            errors.append(f"{name} must be a string column")
    if not _is_binary(table.schema.field("geometry").type):
        errors.append("geometry must be a binary column")
    for name in ("xmin", "ymin", "xmax", "ymax"):
        if not pa.types.is_floating(table.schema.field(name).type):
            errors.append(f"{name} must be a floating-point column")
    return errors


def _row_errors(columns: dict[str, list[Any]], index: int, label: str) -> list[str]:
    errors: list[str] = []
    tile_id = columns["tile_id"][index]
    if not isinstance(tile_id, str) or not tile_id.strip():
        errors.append(f"row {index}: tile_id is empty")
    for name in ("source_item", "processing_steps", "content_hash", "hash_algorithm", "tile_path"):
        value = columns[name][index]
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{label}: {name} is empty")
    steps = columns["processing_steps"][index]
    if isinstance(steps, str):
        step_error = _steps_error(steps)
        if step_error:
            errors.append(f"{label}: {step_error}")
    geometry = columns["geometry"][index]
    if not isinstance(geometry, (bytes, bytearray)) or not geometry:
        errors.append(f"{label}: geometry is empty")
    else:
        try:
            shape = shapely.from_wkb(geometry)
        except (ShapelyError, ValueError, TypeError) as exc:
            errors.append(f"{label}: geometry is not WKB ({exc})")
        else:
            if shape.is_empty:
                errors.append(f"{label}: geometry is empty")
    bounds: list[float] = []
    for name in ("xmin", "ymin", "xmax", "ymax"):
        value = columns[name][index]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"{label}: {name} is not a number")
            continue
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            errors.append(f"{label}: {name} is not finite")
            continue
        bounds.append(number)
    if len(bounds) == 4 and (bounds[0] > bounds[2] or bounds[1] > bounds[3]):
        errors.append(f"{label}: bbox is inverted")
    return errors


def _steps_error(raw: str) -> str | None:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return "processing_steps is not JSON"
    if not isinstance(parsed, list):
        return "processing_steps must be a JSON array"
    for step in parsed:
        if not isinstance(step, dict) or not isinstance(step.get("name"), str) or not step["name"].strip():
            return "each processing step must be an object with a name"
    return None


def _is_string(data_type: pa.DataType) -> bool:
    return pa.types.is_string(data_type) or pa.types.is_large_string(data_type)


def _is_binary(data_type: pa.DataType) -> bool:
    return pa.types.is_binary(data_type) or pa.types.is_large_binary(data_type)


def _write_table(path: Path, rows: list[dict[str, Any]], geometry_types: list[str]) -> None:
    xmin = min(row["xmin"] for row in rows)
    ymin = min(row["ymin"] for row in rows)
    xmax = max(row["xmax"] for row in rows)
    ymax = max(row["ymax"] for row in rows)
    geo = {
        "version": "1.1.0",
        "primary_column": "geometry",
        "columns": {
            "geometry": {
                "encoding": "WKB",
                "geometry_types": geometry_types,
                "crs": _CRS84,
                "edges": "planar",
                "bbox": [xmin, ymin, xmax, ymax],
                "covering": {
                    "bbox": {
                        "xmin": ["xmin"],
                        "ymin": ["ymin"],
                        "xmax": ["xmax"],
                        "ymax": ["ymax"],
                    }
                },
            }
        },
    }
    schema = arrow_schema().with_metadata(
        {
            b"geo": json.dumps(geo, separators=(",", ":")).encode("utf-8"),
            b"eoprov": json.dumps({"schema_version": SCHEMA_VERSION}).encode("utf-8"),
        }
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path, compression="none")


def _load_items(path: Path) -> tuple[list[dict[str, Any]], str | None]:
    if not path.is_file():
        raise ManifestError(f"STAC file does not exist: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ManifestError(f"STAC file is not JSON: {exc}") from exc
    fallback: str | None = None
    if isinstance(raw, dict) and raw.get("type") == "FeatureCollection":
        features = raw.get("features")
        if not isinstance(features, list):
            raise ManifestError("FeatureCollection is missing a features array")
        if isinstance(raw.get("license"), str) and raw["license"].strip():
            fallback = raw["license"].strip()
        items = features
    elif isinstance(raw, dict) and raw.get("type") == "Feature":
        items = [raw]
    elif isinstance(raw, list):
        items = raw
    else:
        raise ManifestError("STAC JSON must be a Feature, a FeatureCollection, or an array of Features")
    parsed: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or item.get("type") != "Feature":
            raise ManifestError("each STAC item must be a GeoJSON Feature")
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            raise ManifestError("STAC item is missing an id")
        item_id = item_id.strip()
        if item_id in seen:
            raise ManifestError(f"duplicate STAC item id: {item_id}")
        seen.add(item_id)
        item = dict(item)
        item["id"] = item_id
        parsed.append(item)
    if not parsed:
        raise ManifestError("STAC file contains no items")
    return parsed, fallback


def _tile_files(root: Path) -> list[Path]:
    resolved_root = root.resolve()
    found: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative_parts = path.relative_to(root).parts
        if any(part.startswith(".") for part in relative_parts):
            continue
        if path.suffix.lower() not in TILE_SUFFIXES:
            continue
        if not path.resolve().is_relative_to(resolved_root):
            raise ManifestError(f"tile path escapes the tiles directory: {path}")
        found.append(path)
    return found


def _match_tile(path: Path, root: Path, item_ids: set[str]) -> tuple[str, str] | None:
    relative = path.relative_to(root)
    for parent in relative.parents:
        if parent == Path("."):
            continue
        if parent.name in item_ids:
            return parent.name, relative.with_suffix("").as_posix()
    stem = path.stem
    if stem in item_ids:
        return stem, stem
    prefixed = [item_id for item_id in item_ids if stem.startswith(item_id + "__")]
    if not prefixed:
        return None
    item_id = max(prefixed, key=len)
    return item_id, stem


def _item_geometry(item: dict[str, Any]) -> tuple[bytes, float, float, float, float, str]:
    geometry = item.get("geometry")
    item_id = item["id"]
    if not isinstance(geometry, dict):
        raise ManifestError(f"{item_id}: item has no geometry")
    try:
        shape = shapely.geometry.shape(geometry)
    except (ShapelyError, ValueError, TypeError) as exc:
        raise ManifestError(f"{item_id}: geometry is not valid GeoJSON ({exc})") from exc
    if shape.is_empty:
        raise ManifestError(f"{item_id}: geometry is empty")
    xmin, ymin, xmax, ymax = shape.bounds
    return shapely.to_wkb(shape), float(xmin), float(ymin), float(xmax), float(ymax), shape.geom_type


def _collection(item: dict[str, Any]) -> str | None:
    collection = item.get("collection")
    if isinstance(collection, str) and collection.strip():
        return collection.strip()
    properties = item.get("properties")
    if isinstance(properties, dict):
        from_properties = properties.get("collection")
        if isinstance(from_properties, str) and from_properties.strip():
            return from_properties.strip()
    return None


def _extract_licence(item: dict[str, Any], fallback: str | None) -> tuple[str | None, str | None]:
    properties = item.get("properties") if isinstance(item.get("properties"), dict) else {}
    raw = properties.get("license") if isinstance(properties, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        raw = fallback
    spdx: str | None = None
    url: str | None = None
    if isinstance(raw, str) and raw.strip():
        token = raw.strip()
        if is_url(token):
            url = token
        else:
            spdx = canonicalize_licence_token(token)
    if url is None:
        url = _licence_link(item)
    return spdx, url


def _licence_link(item: dict[str, Any]) -> str | None:
    links = item.get("links")
    if links is None:
        return None
    if not isinstance(links, list):
        raise ManifestError(f"{item['id']}: links must be an array")
    for link in links:
        if not isinstance(link, dict) or link.get("rel") != "license":
            continue
        href = link.get("href")
        if isinstance(href, str) and href.strip():
            return href.strip()
    return None


def _processing_steps(item: dict[str, Any]) -> list[dict[str, str]]:
    properties = item.get("properties") if isinstance(item.get("properties"), dict) else {}
    if not isinstance(properties, dict):
        return []
    custom = properties.get("eoprov:steps")
    if custom is not None:
        if not isinstance(custom, list):
            raise ManifestError(f"{item['id']}: eoprov:steps must be an array")
        return [_normalize_step(item["id"], step) for step in custom]
    steps: list[dict[str, str]] = []
    level = properties.get("processing:level")
    if isinstance(level, str) and level.strip():
        steps.append({"name": "processing:level", "detail": level.strip()})
    software = properties.get("processing:software")
    if isinstance(software, str) and software.strip():
        steps.append({"name": "processing:software", "detail": software.strip()})
    elif isinstance(software, dict):
        steps.append(
            {
                "name": "processing:software",
                "detail": json.dumps(software, sort_keys=True, separators=(",", ":")),
            }
        )
    lineage = properties.get("processing:lineage")
    if isinstance(lineage, str) and lineage.strip():
        steps.append({"name": "processing:lineage", "detail": lineage.strip()})
    return steps


def _normalize_step(item_id: str, step: Any) -> dict[str, str]:
    if isinstance(step, str):
        if not step.strip():
            raise ManifestError(f"{item_id}: processing step name is empty")
        return {"name": step.strip()}
    if isinstance(step, dict):
        name = step.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ManifestError(f"{item_id}: processing step is missing a name")
        normalized = {"name": name.strip()}
        detail = step.get("detail")
        if detail is not None:
            if not isinstance(detail, str):
                detail = json.dumps(detail, sort_keys=True, separators=(",", ":"))
            normalized["detail"] = detail
        return normalized
    raise ManifestError(f"{item_id}: processing step must be a string or an object")
