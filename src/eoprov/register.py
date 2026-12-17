"""YAML register of geospatial model-weight licences.

Each entry records a page that was read. It is an engineering note, not legal advice.
"""

import datetime as dt
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

_HTTP_SCHEMES = {"http", "https"}


class RegisterError(Exception):
    """A register file does not match the entry schema."""


@dataclass(frozen=True)
class WeightEntry:
    schema_version: int
    id: str
    name: str
    provider: str
    source_url: str
    date_read: str
    licence: str
    commercial_use: str
    verification: str
    family: str | None = None
    aliases: tuple[str, ...] = ()
    licence_url: str | None = None
    weights_url: str | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "source_url": self.source_url,
            "date_read": self.date_read,
            "licence": self.licence,
            "commercial_use": self.commercial_use,
            "verification": self.verification,
            "aliases": list(self.aliases),
            "notes": self.notes,
        }
        if self.family is not None:
            payload["family"] = self.family
        if self.licence_url is not None:
            payload["licence_url"] = self.licence_url
        if self.weights_url is not None:
            payload["weights_url"] = self.weights_url
        return payload


def default_register_dir() -> Path:
    """Find the shipped register, preferring a checkout next to this package."""
    override = os.environ.get("EOPROV_REGISTER")
    if override:
        path = Path(override)
        if not path.is_dir():
            raise RegisterError(f"EOPROV_REGISTER is not a directory: {path}")
        return path
    for candidate in _register_candidates():
        if (candidate / "schema.json").is_file():
            return candidate
    raise RegisterError("cannot find the weights register; pass --register or set EOPROV_REGISTER")


def load_register(directory: Path | str | None = None) -> tuple[WeightEntry, ...]:
    """Load and validate every ``*.yaml`` entry in a register directory."""
    root = Path(directory) if directory is not None else default_register_dir()
    if not root.is_dir():
        raise RegisterError(f"register directory does not exist: {root}")
    schema_path = _schema_path(root)
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegisterError(f"cannot read register schema: {exc}") from exc
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise RegisterError(f"register schema is invalid: {exc}") from exc
    validator = Draft202012Validator(schema)
    entries: list[WeightEntry] = []
    claimed: dict[str, str] = {}
    for path in sorted(root.glob("*.yaml")):
        entry = _load_entry(path, validator)
        keys = [entry.id, *entry.aliases]
        for key in keys:
            folded = key.lower()
            previous = claimed.get(folded)
            if previous is not None:
                raise RegisterError(f"{path.name}: {key} collides with {previous}")
            claimed[folded] = entry.id
        entries.append(entry)
    return tuple(entries)


def lookup_weights(query: str, directory: Path | str | None = None) -> WeightEntry | None:
    """Return the entry whose id or alias matches ``query``, ignoring case."""
    needle = query.strip().lower()
    if not needle:
        return None
    for entry in load_register(directory):
        names = {entry.id.lower(), *(alias.lower() for alias in entry.aliases)}
        if needle in names:
            return entry
    return None


def _register_candidates() -> list[Path]:
    here = Path(__file__).resolve()
    candidates: list[Path] = []
    for parent in here.parents:
        checkout = parent / "register"
        if (parent / "pyproject.toml").is_file():
            candidates.append(checkout)
            break
    candidates.append(here.parent / "register_data")
    return candidates


def _schema_path(directory: Path) -> Path:
    local = directory / "schema.json"
    if local.is_file():
        return local
    for candidate in _register_candidates():
        bundled = candidate / "schema.json"
        if bundled.is_file():
            return bundled
    raise RegisterError(f"no schema.json in {directory} and no bundled schema was found")


def _load_entry(path: Path, validator: Draft202012Validator) -> WeightEntry:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise RegisterError(f"{path.name}: {exc}") from exc
    if not isinstance(raw, dict):
        raise RegisterError(f"{path.name}: entry must be a mapping")
    data = _coerce(path.name, raw)
    errors = sorted(validator.iter_errors(data), key=lambda error: (list(error.absolute_path), error.message))
    if errors:
        details = "; ".join(_format_error(error) for error in errors)
        raise RegisterError(f"{path.name}: {details}")
    if path.stem != data["id"]:
        raise RegisterError(f"{path.name}: file name must match id {data['id']}")
    _check_cross_fields(path.name, data)
    for field in ("source_url", "licence_url", "weights_url"):
        value = data.get(field)
        if isinstance(value, str):
            _require_http_url(path.name, field, value)
    try:
        dt.date.fromisoformat(data["date_read"])
    except ValueError as exc:
        raise RegisterError(f"{path.name}: date_read is not a calendar date") from exc
    aliases = tuple(data.get("aliases") or [])
    return WeightEntry(
        schema_version=data["schema_version"],
        id=data["id"],
        name=data["name"],
        provider=data["provider"],
        source_url=data["source_url"],
        date_read=data["date_read"],
        licence=data["licence"],
        commercial_use=data["commercial_use"],
        verification=data["verification"],
        family=data.get("family"),
        aliases=aliases,
        licence_url=data.get("licence_url"),
        weights_url=data.get("weights_url"),
        notes=data.get("notes") or "",
    )


def _coerce(filename: str, raw: dict[str, Any]) -> dict[str, Any]:
    data = dict(raw)
    commercial = data.get("commercial_use")
    if isinstance(commercial, bool):
        data["commercial_use"] = "yes" if commercial else "no"
    elif isinstance(commercial, str):
        data["commercial_use"] = commercial.strip().lower()
    verification = data.get("verification")
    if isinstance(verification, str):
        data["verification"] = verification.strip().lower()
    date_read = data.get("date_read")
    if isinstance(date_read, dt.datetime):
        data["date_read"] = date_read.date().isoformat()
    elif isinstance(date_read, dt.date):
        data["date_read"] = date_read.isoformat()
    if isinstance(data.get("licence"), str):
        data["licence"] = data["licence"].strip()
    if isinstance(data.get("id"), str):
        data["id"] = data["id"].strip()
    for field in ("name", "provider", "notes", "family"):
        if isinstance(data.get(field), str):
            data[field] = data[field].strip()
    if "commercial_use" in data and not isinstance(data["commercial_use"], str):
        raise RegisterError(
            f"{filename}: commercial_use must be yes, no, or unclear "
            "(quote the value if YAML read it as something else)"
        )
    return data


def _check_cross_fields(filename: str, data: dict[str, Any]) -> None:
    licence = str(data["licence"])
    commercial = str(data["commercial_use"])
    notes = str(data.get("notes") or "").strip()
    if licence.lower() == "unclear" and commercial != "unclear":
        raise RegisterError(f"{filename}: licence unclear requires commercial_use unclear")
    if commercial != "yes" and not notes:
        raise RegisterError(f"{filename}: notes are required when commercial_use is {commercial}")
    for alias in data.get("aliases") or []:
        if alias.lower() == data["id"].lower():
            raise RegisterError(f"{filename}: alias {alias} repeats the id")


def _require_http_url(filename: str, field: str, value: str) -> None:
    parsed = urlparse(value)
    if parsed.scheme not in _HTTP_SCHEMES or not parsed.netloc:
        raise RegisterError(f"{filename}: {field} must be an http(s) URL")


def _format_error(error: Any) -> str:
    location = "/".join(str(part) for part in error.absolute_path) or "(root)"
    return f"{location}: {error.message}"
