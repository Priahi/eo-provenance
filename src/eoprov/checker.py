"""Validate a manifest and roll licences up under a shipping policy."""

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eoprov.hashing import sha256_file
from eoprov.licences import (
    CustomPolicy,
    LicenceClass,
    Policy,
    assess_policy,
    classify_licence,
    resolve_policy,
)
from eoprov.manifest import HASH_ALGORITHM, ManifestError, read_manifest

EXIT_OK = 0
EXIT_POLICY = 1
EXIT_INVALID = 2

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_INTEGRITY_CODES = {
    "HASH_MISMATCH",
    "HASH_FILE_MISSING",
    "HASH_INVALID",
    "TILE_PATH_UNSAFE",
    "TILES_DIR_MISSING",
    "SCHEMA",
}

_FLAG_MESSAGES = {
    ("PERMISSIVE", "error"): "Permissive terms are outside this policy.",
    ("PERMISSIVE", "warning"): "Permissive terms are present.",
    ("NONCOMMERCIAL", "error"): "Non-commercial terms are incompatible with this policy.",
    ("NONCOMMERCIAL", "warning"): "Non-commercial terms are present.",
    ("SHARE_ALIKE", "error"): "Share-alike or copyleft terms are incompatible with this policy.",
    ("SHARE_ALIKE", "warning"): "Share-alike or copyleft terms are present.",
    ("NO_DERIVATIVES", "error"): "No-derivatives terms are incompatible with using these tiles to train a model.",
    ("NO_DERIVATIVES", "warning"): "No-derivatives terms are present.",
    ("PROPRIETARY", "error"): "Proprietary terms are incompatible with this policy.",
    ("PROPRIETARY", "warning"): "Proprietary terms are present.",
    ("UNCLEAR", "error"): "One or more tiles have a licence this checker cannot classify.",
    ("UNCLEAR", "warning"): "One or more tiles have a licence this checker cannot classify.",
    ("MISSING_LICENCE", "error"): "One or more tiles have no licence identifier or URL.",
    ("ATTRIBUTION_REQUIRED", "error"): "Attribution-only terms are outside this policy.",
    ("ATTRIBUTION_REQUIRED", "warning"): "Attribution is required.",
    ("MIXED", "error"): "The manifest mixes licence classes and at least one class fails this policy.",
    ("MIXED", "warning"): "The manifest contains more than one licence class.",
    ("EMPTY_MANIFEST", "error"): "The manifest has no tiles.",
    ("HASH_MISMATCH", "error"): "Tile bytes do not match content_hash.",
    ("HASH_FILE_MISSING", "error"): "A tile file listed in the manifest is missing.",
    ("HASH_INVALID", "error"): "content_hash or hash_algorithm is not lowercase SHA-256.",
    ("TILE_PATH_UNSAFE", "error"): "tile_path escapes the tiles directory.",
    ("TILES_DIR_MISSING", "error"): "The tiles directory does not exist.",
    ("SCHEMA", "error"): "The manifest does not match the schema.",
}


@dataclass(frozen=True)
class Flag:
    code: str
    severity: str
    message: str
    tile_ids: tuple[str, ...]
    licences: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "tile_ids": list(self.tile_ids),
            "licences": list(self.licences),
        }


@dataclass(frozen=True)
class CheckReport:
    ok: bool
    policy: str
    exit_code: int
    tile_count: int
    error_count: int
    warning_count: int
    summary: dict[str, dict[str, int]]
    flags: tuple[Flag, ...]
    hash_checks: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "policy": self.policy,
            "exit_code": self.exit_code,
            "tile_count": self.tile_count,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "summary": self.summary,
            "flags": [flag.to_dict() for flag in self.flags],
            "hash_checks": self.hash_checks,
        }


def check_manifest(
    path: Path | str,
    policy: str | Policy | CustomPolicy,
    tiles_dir: Path | str | None = None,
) -> CheckReport:
    """Validate schema and hashes, then roll licences up under ``policy``.

    ``policy`` is a built-in name, a ``Policy``, or a ``CustomPolicy``.
    Exit codes on the report: 0 passed (warnings allowed), 1 a policy rule
    failed, 2 the manifest or a hash check is invalid. Integrity failures
    take precedence over policy failures.
    """
    rules = resolve_policy(policy)
    try:
        manifest = read_manifest(path)
    except ManifestError as exc:
        return _schema_report(rules.name, str(exc))
    except OSError as exc:
        return _schema_report(rules.name, f"cannot read manifest: {exc}")

    rows = list(manifest.rows)
    hash_checks, integrity_flags = _hash_flags(rows, tiles_dir)
    licence_flags, summary = _licence_flags(rows, rules)
    flags = tuple(sorted([*integrity_flags, *licence_flags], key=lambda flag: (flag.severity, flag.code)))
    exit_code = _exit_code(flags)
    errors = sum(1 for flag in flags if flag.severity == "error")
    warnings = sum(1 for flag in flags if flag.severity == "warning")
    return CheckReport(
        ok=exit_code == EXIT_OK,
        policy=rules.name,
        exit_code=exit_code,
        tile_count=len(rows),
        error_count=errors,
        warning_count=warnings,
        summary=summary,
        flags=flags,
        hash_checks=hash_checks,
    )


def _schema_report(policy: str, message: str) -> CheckReport:
    flag = Flag("SCHEMA", "error", message, (), ())
    return CheckReport(
        ok=False,
        policy=policy,
        exit_code=EXIT_INVALID,
        tile_count=0,
        error_count=1,
        warning_count=0,
        summary={"by_licence": {}, "by_class": {}},
        flags=(flag,),
        hash_checks=_empty_hashes(),
    )


def _empty_hashes() -> dict[str, Any]:
    return {
        "algorithm": HASH_ALGORITHM,
        "files_checked": 0,
        "mismatches": [],
        "missing_files": [],
        "invalid": [],
        "unsafe_paths": [],
    }


def _exit_code(flags: tuple[Flag, ...]) -> int:
    codes = {flag.code for flag in flags if flag.severity == "error"}
    if codes.intersection(_INTEGRITY_CODES):
        return EXIT_INVALID
    if codes:
        return EXIT_POLICY
    return EXIT_OK


def _licence_flags(
    rows: list[dict[str, Any]],
    policy: CustomPolicy,
) -> tuple[list[Flag], dict[str, dict[str, int]]]:
    by_licence: Counter[str] = Counter()
    by_class: Counter[str] = Counter()
    grouped: dict[tuple[str, str], list[tuple[str, str]]] = {}
    classes: list[str] = []
    summary: dict[str, dict[str, int]]
    if not rows:
        flag = _make_flag("EMPTY_MANIFEST", "error", (), ())
        summary = {"by_licence": {}, "by_class": {}}
        return [flag], summary
    for row in rows:
        spdx = row.get("licence_spdx")
        url = row.get("licence_url")
        label = spdx or url or "missing"
        by_licence[str(label)] += 1
        classification = classify_licence(spdx if isinstance(spdx, str) else None, url if isinstance(url, str) else None)
        class_name = classification.value if isinstance(classification, LicenceClass) else "missing"
        by_class[class_name] += 1
        classes.append(class_name)
        tile_id = str(row["tile_id"])
        if classification is None:
            _add_group(grouped, "MISSING_LICENCE", "error", tile_id, "missing")
            continue
        error_code, warning_code = assess_policy(policy, classification)
        if error_code is not None:
            _add_group(grouped, error_code, "error", tile_id, str(label))
        if warning_code is not None:
            _add_group(grouped, warning_code, "warning", tile_id, str(label))
    flags = [_group_flag(key, members) for key, members in grouped.items()]
    if len(set(classes)) > 1:
        severity = "error" if any(flag.severity == "error" for flag in flags) else "warning"
        flags.append(_make_flag("MIXED", severity, (), tuple(sorted(set(classes)))))
    summary = {
        "by_licence": dict(sorted(by_licence.items())),
        "by_class": dict(sorted(by_class.items())),
    }
    return flags, summary


def _add_group(
    grouped: dict[tuple[str, str], list[tuple[str, str]]],
    code: str,
    severity: str,
    tile_id: str,
    licence: str,
) -> None:
    grouped.setdefault((code, severity), []).append((tile_id, licence))


def _group_flag(key: tuple[str, str], members: list[tuple[str, str]]) -> Flag:
    code, severity = key
    tile_ids = tuple(sorted({tile_id for tile_id, _licence in members}))
    licences = tuple(sorted({licence for _tile_id, licence in members}))
    return _make_flag(code, severity, tile_ids, licences)


def _make_flag(code: str, severity: str, tile_ids: tuple[str, ...], licences: tuple[str, ...]) -> Flag:
    message = _FLAG_MESSAGES[(code, severity)]
    if licences:
        message = f"{message} ({', '.join(licences)})"
    return Flag(code, severity, message, tile_ids, licences)


def _hash_flags(
    rows: list[dict[str, Any]],
    tiles_dir: Path | str | None,
) -> tuple[dict[str, Any], list[Flag]]:
    checks = _empty_hashes()
    invalid: list[tuple[str, str]] = []
    unsafe: list[str] = []
    missing: list[tuple[str, str]] = []
    mismatches: list[tuple[str, str]] = []
    root = Path(tiles_dir).resolve() if tiles_dir is not None else None
    if root is not None and not root.is_dir():
        flag = _make_flag("TILES_DIR_MISSING", "error", (), ())
        return checks, [flag]
    for row in rows:
        tile_id = str(row["tile_id"])
        algorithm = row.get("hash_algorithm")
        digest = row.get("content_hash")
        if algorithm != HASH_ALGORITHM or not isinstance(digest, str) or _HASH_RE.fullmatch(digest) is None:
            invalid.append((tile_id, str(digest)))
            checks["invalid"].append(
                {"tile_id": tile_id, "content_hash": digest, "hash_algorithm": algorithm}
            )
            continue
        if root is None:
            continue
        relative = row.get("tile_path")
        if not isinstance(relative, str) or _path_is_unsafe(relative):
            unsafe.append(tile_id)
            checks["unsafe_paths"].append({"tile_id": tile_id, "tile_path": relative})
            continue
        target = (root / relative).resolve()
        if not target.is_relative_to(root):
            unsafe.append(tile_id)
            checks["unsafe_paths"].append({"tile_id": tile_id, "tile_path": relative})
            continue
        if not target.is_file():
            missing.append((tile_id, relative))
            checks["missing_files"].append({"tile_id": tile_id, "tile_path": relative})
            continue
        actual = sha256_file(target)
        checks["files_checked"] += 1
        if actual != digest:
            mismatches.append((tile_id, digest))
            checks["mismatches"].append(
                {
                    "tile_id": tile_id,
                    "tile_path": relative,
                    "expected": digest,
                    "actual": actual,
                }
            )
    flags: list[Flag] = []
    if invalid:
        flags.append(
            _make_flag(
                "HASH_INVALID",
                "error",
                tuple(sorted(tile_id for tile_id, _digest in invalid)),
                (),
            )
        )
    if unsafe:
        flags.append(_make_flag("TILE_PATH_UNSAFE", "error", tuple(sorted(set(unsafe))), ()))
    if missing:
        flags.append(
            _make_flag(
                "HASH_FILE_MISSING",
                "error",
                tuple(sorted(tile_id for tile_id, _path in missing)),
                (),
            )
        )
    if mismatches:
        flags.append(
            _make_flag(
                "HASH_MISMATCH",
                "error",
                tuple(sorted(tile_id for tile_id, _digest in mismatches)),
                (),
            )
        )
    return checks, flags


def _path_is_unsafe(relative: str) -> bool:
    if "\\" in relative or "\x00" in relative:
        return True
    path = Path(relative)
    return path.is_absolute() or ".." in path.parts
