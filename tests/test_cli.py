"""CLI smoke tests for build, check, lookup, and offline link checks."""

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from eoprov import __version__
from eoprov.cli import main

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def test_help_and_usage() -> None:
    with pytest.raises(SystemExit) as help_exit:
        main(["--help"])
    assert help_exit.value.code == 0
    with pytest.raises(SystemExit) as usage_exit:
        main([])
    assert usage_exit.value.code == 2


def test_build_check_and_weights(capsys, manifest_builder, fixtures: Path) -> None:
    items, tiles, out = manifest_builder(
        [
            {"id": "ok", "license": "Apache-2.0", "content": b"ok"},
            {"id": "nc", "license": "CC-BY-NC-4.0", "content": b"nc"},
        ]
    )
    assert main(["build", "--from-stac", str(items), "--tiles", str(tiles), "--out", str(out)]) == 0
    built = json.loads(capsys.readouterr().out)
    assert built["ok"] is True
    assert built["tiles"] == 2

    assert main(["check", str(out), "--policy", "commercial", "--format", "json"]) == 1
    failed = json.loads(capsys.readouterr().out)
    assert failed["exit_code"] == 1
    assert any(flag["code"] == "NONCOMMERCIAL" for flag in failed["flags"])

    assert main(["check", str(out), "--policy", "research-noncommercial", "--tiles", str(tiles), "--format", "table"]) == 0
    table = capsys.readouterr().out
    assert "result: pass" in table
    assert "research-noncommercial" in table

    assert main(["weights", "lookup", "prithvi-eo-2.0"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["entry"]["licence"] == "Apache-2.0"
    assert found["entry"]["commercial_use"] == "yes"

    assert main(["weights", "lookup", "missing-model", "--format", "table"]) == 1
    assert "not found" in capsys.readouterr().out

    assert main(["weights", "validate"]) == 0
    validated = json.loads(capsys.readouterr().out)
    assert validated["entries"] == 21

    register = fixtures / "register"
    fail_map = fixtures / "link_map_fail.json"
    assert main(["weights", "verify-links", "--register", str(register), "--map", str(fail_map)]) == 1
    link_report = json.loads(capsys.readouterr().out)
    assert link_report["failed"] == 1

    ok_map = fixtures / "link_map_ok.json"
    assert main(["weights", "verify-links", "--register", str(register), "--map", str(ok_map), "--format", "table"]) == 0
    assert "result: pass" in capsys.readouterr().out


def test_module_entrypoint() -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    completed = subprocess.run(
        [sys.executable, "-m", "eoprov", "--version"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    assert completed.returncode == 0
    assert completed.stdout.strip().startswith("eoprov ")


def test_custom_policy_file_and_missing_choice(manifest_builder, tmp_path: Path, capsys) -> None:
    items, tiles, out = manifest_builder([{"id": "tile", "license": "MIT", "content": b"ok"}])
    assert main(["build", "--from-stac", str(items), "--tiles", str(tiles), "--out", str(out)]) == 0
    capsys.readouterr()
    policy = tmp_path / "policy.yaml"
    policy.write_text(
        "\n".join(
            [
                "name: deny-permissive",
                "allow: []",
                "warn: []",
                "deny:",
                "  - permissive",
                "  - attribution",
                "  - share-alike",
                "  - noncommercial",
                "  - no-derivatives",
                "  - proprietary",
                "  - unclear",
                "",
            ]
        ),
        encoding="utf-8",
    )
    assert main(["check", str(out), "--policy-file", str(policy)]) == 1
    failed = json.loads(capsys.readouterr().out)
    assert failed["policy"] == "deny-permissive"
    assert any(flag["code"] == "PERMISSIVE" for flag in failed["flags"])
    assert main(["check", str(out), "--policy", "commercial", "--policy-file", str(policy)]) == 2
    assert main(["check", str(out)]) == 2


def test_version_matches_pyproject() -> None:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)["project"]
    assert project["version"] == __version__
    assert project["authors"] == [{"name": "Parsa Riahi"}]
    assert "Programming Language :: Python :: 3.13" in project["classifiers"]


def test_bad_register_exits_invalid(tmp_path: Path, capsys) -> None:
    (tmp_path / "demo.yaml").write_text("[]\n", encoding="utf-8")
    code = main(["weights", "validate", "--register", str(tmp_path)])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
