"""Offline-testable checks for URLs recorded in the weights register."""

import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from eoprov.checker import EXIT_OK, EXIT_POLICY
from eoprov.register import WeightEntry

Fetcher = Callable[[str, float], tuple[int | None, str | None]]
_USER_AGENT = "eoprov-link-checker/0.1"
_HEAD_FALLBACK = {405, 501}


class LinkCheckError(Exception):
    """The offline map or another link-check input is invalid."""


@dataclass(frozen=True)
class LinkResult:
    entry_id: str
    role: str
    url: str
    ok: bool
    status: int | None
    error: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.entry_id,
            "role": self.role,
            "url": self.url,
            "ok": self.ok,
            "status": self.status,
            "error": self.error,
        }


@dataclass(frozen=True)
class LinkReport:
    ok: bool
    exit_code: int
    checked: int
    failed: int
    results: tuple[LinkResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "exit_code": self.exit_code,
            "checked": self.checked,
            "failed": self.failed,
            "results": [result.to_dict() for result in self.results],
        }


def verify_links(
    entries: tuple[WeightEntry, ...] | list[WeightEntry],
    *,
    fetch: Fetcher | None = None,
    timeout: float = 10.0,
) -> LinkReport:
    """Check each entry URL. ``fetch`` replaces the network for tests and ``--map``."""
    if timeout <= 0:
        raise LinkCheckError("timeout must be positive")
    fetcher = fetch if fetch is not None else urllib_fetcher
    cache: dict[str, tuple[int | None, str | None]] = {}
    results: list[LinkResult] = []
    for entry in entries:
        for role, url in _targets(entry):
            if url not in cache:
                cache[url] = fetcher(url, timeout)
            status, error = cache[url]
            ok = error is None and status is not None and status < 400
            results.append(
                LinkResult(
                    entry_id=entry.id,
                    role=role,
                    url=url,
                    ok=ok,
                    status=status,
                    error=error,
                )
            )
    failed = sum(not result.ok for result in results)
    exit_code = EXIT_OK if failed == 0 else EXIT_POLICY
    return LinkReport(
        ok=failed == 0,
        exit_code=exit_code,
        checked=len(results),
        failed=failed,
        results=tuple(results),
    )


def urllib_fetcher(url: str, timeout: float) -> tuple[int | None, str | None]:
    """HEAD a URL, then GET a single byte when the server rejects HEAD."""
    try:
        status = _status(url, "HEAD", timeout, ranged=False)
    except _NetworkFailure as exc:
        return None, str(exc)
    if status in _HEAD_FALLBACK:
        try:
            status = _status(url, "GET", timeout, ranged=True)
        except _NetworkFailure as exc:
            return None, str(exc)
    if status >= 400:
        return status, f"HTTP {status}"
    return status, None


def fetcher_from_map(mapping: dict[str, Any]) -> Fetcher:
    """Build a fetcher from a URL to status-code map. Missing URLs fail closed."""
    if not isinstance(mapping, dict):
        raise LinkCheckError("offline map must be a JSON object of URL to status")

    def fetch(url: str, timeout: float) -> tuple[int | None, str | None]:
        del timeout
        if url not in mapping:
            return None, "url not in offline map"
        value = mapping[url]
        if isinstance(value, bool) or not isinstance(value, (int, dict)):
            return None, "offline map entry must be an integer status or an object"
        if isinstance(value, int):
            return _status_error(value)
        error = value.get("error")
        status = value.get("status")
        if error:
            return status if isinstance(status, int) else None, str(error)
        if isinstance(status, bool) or not isinstance(status, int):
            return None, "offline map entry needs an integer status"
        return _status_error(status)

    return fetch


class _NetworkFailure(Exception):
    pass


def _targets(entry: WeightEntry) -> list[tuple[str, str]]:
    targets = [("source_url", entry.source_url)]
    if entry.licence_url:
        targets.append(("licence_url", entry.licence_url))
    if entry.weights_url:
        targets.append(("weights_url", entry.weights_url))
    return targets


def _status_error(status: int) -> tuple[int, str | None]:
    if status >= 400:
        return status, f"HTTP {status}"
    return status, None


def _status(url: str, method: str, timeout: float, *, ranged: bool) -> int:
    headers = {"User-Agent": _USER_AGENT}
    if ranged:
        headers["Range"] = "bytes=0-0"
    request = urllib.request.Request(url, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        raise _NetworkFailure(f"{type(reason).__name__}: {reason}") from exc


__all__ = [
    "EXIT_OK",
    "EXIT_POLICY",
    "Fetcher",
    "LinkCheckError",
    "LinkReport",
    "LinkResult",
    "fetcher_from_map",
    "urllib_fetcher",
    "verify_links",
]
