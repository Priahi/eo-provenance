"""Exhaustiveness helper for matches on unions and enums."""

from typing import Never


def assert_never(value: Never) -> Never:
    raise RuntimeError(f"unhandled value: {value!r}")
