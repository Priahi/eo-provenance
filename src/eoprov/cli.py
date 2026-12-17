"""Command line for eoprov."""

import argparse
import json
from pathlib import Path
from typing import Any

from eoprov import __version__
from eoprov.checker import EXIT_INVALID, check_manifest
from eoprov.licences import Policy, load_custom_policy
from eoprov.links import LinkCheckError, fetcher_from_map, verify_links
from eoprov.manifest import ManifestError, build_manifest
from eoprov.register import RegisterError, load_register, lookup_weights


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    match args.command:
        case "build":
            return _cmd_build(args)
        case "check":
            return _cmd_check(args)
        case "weights":
            return _cmd_weights(args)
        case other:
            parser.error(f"unknown command {other}")


def _weight_parent() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--register", type=Path, help="Register directory (default: the shipped register)")
    common.add_argument("--format", choices=("json", "table"), default="json")
    return common


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eoprov",
        description="Per-tile provenance manifests and a licence register for Earth observation.",
    )
    parser.add_argument("--version", action="version", version=f"eoprov {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="Build a GeoParquet manifest from STAC items and tiles")
    build.add_argument("--from-stac", required=True, type=Path, dest="stac", help="STAC Feature, FeatureCollection, or array of items")
    build.add_argument("--tiles", required=True, type=Path, help="Directory of tile files")
    build.add_argument("--out", required=True, type=Path, help="Output GeoParquet path")
    build.add_argument("--format", choices=("json", "table"), default="json")

    check = commands.add_parser("check", help="Validate a manifest and roll up licences")
    check.add_argument("manifest", type=Path)
    check.add_argument("--policy", choices=[policy.value for policy in Policy], help="Built-in shipping policy")
    check.add_argument("--policy-file", type=Path, help="YAML custom policy; exclusive with --policy")
    check.add_argument("--tiles", type=Path, help="Recompute SHA-256 against these tile files")
    check.add_argument("--format", choices=("json", "table"), default="json")

    weights = commands.add_parser("weights", help="Model-weight licence register")
    weight_commands = weights.add_subparsers(dest="weights_command", required=True)

    lookup = weight_commands.add_parser("lookup", parents=[_weight_parent()], help="Show one register entry")
    lookup.add_argument("model")

    weight_commands.add_parser("validate", parents=[_weight_parent()], help="Validate every register entry")

    verify = weight_commands.add_parser(
        "verify-links",
        parents=[_weight_parent()],
        help="Check register URLs",
    )
    verify.add_argument("--map", type=Path, help="Offline JSON map of URL to HTTP status; skips the network")
    verify.add_argument("--timeout", type=float, default=10.0, help="Per-request timeout in seconds")
    return parser


def _cmd_build(args: argparse.Namespace) -> int:
    try:
        result = build_manifest(args.stac, args.tiles, args.out)
    except ManifestError as exc:
        return _emit_error(args.format, EXIT_INVALID, str(exc))
    payload = result.to_dict()
    _emit(args.format, payload, _format_build(payload))
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    if (args.policy is None) == (args.policy_file is None):
        return _emit_error(
            args.format,
            EXIT_INVALID,
            "pass exactly one of --policy and --policy-file",
        )
    try:
        policy = load_custom_policy(args.policy_file) if args.policy_file is not None else args.policy
        report = check_manifest(args.manifest, policy, tiles_dir=args.tiles)
    except ValueError as exc:
        return _emit_error(args.format, EXIT_INVALID, str(exc))
    payload = report.to_dict()
    _emit(args.format, payload, _format_check(payload))
    return report.exit_code


def _cmd_weights(args: argparse.Namespace) -> int:
    try:
        if args.weights_command == "lookup":
            return _cmd_lookup(args)
        if args.weights_command == "validate":
            return _cmd_validate(args)
        if args.weights_command == "verify-links":
            return _cmd_verify(args)
    except RegisterError as exc:
        return _emit_error(args.format, EXIT_INVALID, str(exc))
    except LinkCheckError as exc:
        return _emit_error(args.format, EXIT_INVALID, str(exc))
    return _emit_error(args.format, EXIT_INVALID, f"unknown weights command {args.weights_command}")


def _cmd_lookup(args: argparse.Namespace) -> int:
    entry = lookup_weights(args.model, args.register)
    if entry is None:
        payload = {"ok": False, "error": "not_found", "query": args.model, "exit_code": 1}
        text = f"not found: {args.model}"
        _emit(args.format, payload, text)
        return 1
    payload = {"ok": True, "exit_code": 0, "entry": entry.to_dict()}
    _emit(args.format, payload, _format_entry(entry.to_dict()))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    entries = load_register(args.register)
    payload = {"ok": True, "entries": len(entries), "exit_code": 0}
    lines = [f"entries: {len(entries)}"]
    lines.extend(entry.id for entry in entries)
    _emit(args.format, payload, "\n".join(lines))
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    entries = load_register(args.register)
    fetch = None
    if args.map is not None:
        try:
            raw_map = json.loads(args.map.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LinkCheckError(f"cannot read offline map: {exc}") from exc
        fetch = fetcher_from_map(raw_map)
    report = verify_links(entries, fetch=fetch, timeout=args.timeout)
    payload = report.to_dict()
    _emit(args.format, payload, _format_links(payload))
    return report.exit_code


def _emit(fmt: str, payload: dict[str, Any], table: str) -> None:
    if fmt == "table":
        print(table)
        return
    print(json.dumps(payload, indent=2))


def _emit_error(fmt: str, code: int, message: str) -> int:
    payload = {"ok": False, "error": message, "exit_code": code}
    _emit(fmt, payload, f"error: {message}")
    return code


def _format_build(payload: dict[str, Any]) -> str:
    lines = [
        f"tiles: {payload['tiles']}",
        f"out: {payload['out']}",
        "unreferenced_items: " + (", ".join(payload["unreferenced_items"]) or "-"),
    ]
    return "\n".join(lines)


def _format_check(payload: dict[str, Any]) -> str:
    result = "pass" if payload["ok"] else "fail"
    lines = [
        f"policy: {payload['policy']}",
        f"result: {result}",
        f"tiles: {payload['tile_count']}",
        f"exit_code: {payload['exit_code']}",
        f"errors: {payload['error_count']}",
        f"warnings: {payload['warning_count']}",
        "",
        "licences",
        _render_table(["licence", "tiles"], [[key, str(value)] for key, value in payload["summary"]["by_licence"].items()]),
        "",
        "classes",
        _render_table(["class", "tiles"], [[key, str(value)] for key, value in payload["summary"]["by_class"].items()]),
        "",
        "flags",
    ]
    flag_rows = [
        [flag["severity"], flag["code"], flag["message"]]
        for flag in payload["flags"]
    ]
    lines.append(_render_table(["severity", "code", "message"], flag_rows))
    return "\n".join(lines)


def _format_entry(entry: dict[str, Any]) -> str:
    lines = [
        f"id: {entry['id']}",
        f"name: {entry['name']}",
        f"provider: {entry['provider']}",
        f"licence: {entry['licence']}",
        f"commercial_use: {entry['commercial_use']}",
        f"verification: {entry['verification']}",
        f"source_url: {entry['source_url']}",
        f"date_read: {entry['date_read']}",
    ]
    if entry.get("licence_url"):
        lines.append(f"licence_url: {entry['licence_url']}")
    if entry.get("weights_url"):
        lines.append(f"weights_url: {entry['weights_url']}")
    if entry.get("aliases"):
        lines.append("aliases: " + ", ".join(entry["aliases"]))
    notes = entry.get("notes") or ""
    if notes:
        lines.extend(["notes:", notes])
    return "\n".join(lines)


def _format_links(payload: dict[str, Any]) -> str:
    lines = [
        f"result: {'pass' if payload['ok'] else 'fail'}",
        f"checked: {payload['checked']}",
        f"failed: {payload['failed']}",
        f"exit_code: {payload['exit_code']}",
        "",
        _render_table(
            ["id", "role", "status", "ok", "error"],
            [
                [
                    row["id"],
                    row["role"],
                    "" if row["status"] is None else str(row["status"]),
                    "yes" if row["ok"] else "no",
                    row["error"] or "",
                ]
                for row in payload["results"]
            ],
        ),
    ]
    return "\n".join(lines)


def _render_table(headers: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "(none)"
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def format_row(row: list[str]) -> str:
        return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row))

    lines = [format_row(headers), format_row(["-" * width for width in widths])]
    lines.extend(format_row(row) for row in rows)
    return "\n".join(lines)
