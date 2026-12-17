"""Licence tokens, the built-in shipping policies, and custom policies.

The classes below are rules for this checker. They are an engineering
policy tool. They are not legal advice, and they do not decide whether
training a model is a derivative work.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml


class LicenceClass(StrEnum):
    PERMISSIVE = "permissive"
    ATTRIBUTION = "attribution"
    SHARE_ALIKE = "share-alike"
    NONCOMMERCIAL = "noncommercial"
    NO_DERIVATIVES = "no-derivatives"
    PROPRIETARY = "proprietary"
    UNCLEAR = "unclear"


class Policy(StrEnum):
    COMMERCIAL = "commercial"
    RESEARCH_NONCOMMERCIAL = "research-noncommercial"
    PERMISSIVE_ONLY = "permissive-only"


_CLASS_CODES: dict[LicenceClass, str] = {
    LicenceClass.PERMISSIVE: "PERMISSIVE",
    LicenceClass.ATTRIBUTION: "ATTRIBUTION_REQUIRED",
    LicenceClass.SHARE_ALIKE: "SHARE_ALIKE",
    LicenceClass.NONCOMMERCIAL: "NONCOMMERCIAL",
    LicenceClass.NO_DERIVATIVES: "NO_DERIVATIVES",
    LicenceClass.PROPRIETARY: "PROPRIETARY",
    LicenceClass.UNCLEAR: "UNCLEAR",
}

_POLICY_NAME = re.compile(r"^[a-z0-9][a-z0-9._+-]*$")


@dataclass(frozen=True)
class CustomPolicy:
    """Every licence class is allowed, warned, or denied.

    ``name`` is the label stored on a check report. A class listed in more
    than one set is an error, and a class missing from all three is an error.
    """

    name: str
    allow: frozenset[LicenceClass]
    warn: frozenset[LicenceClass]
    deny: frozenset[LicenceClass]

    def __post_init__(self) -> None:
        name = self.name.strip() if isinstance(self.name, str) else ""
        if _POLICY_NAME.fullmatch(name) is None:
            raise ValueError(
                "policy name must match [a-z0-9][a-z0-9._+-]* "
                "(lowercase, starting with a letter or digit)"
            )
        allow = _as_classes("allow", self.allow)
        warn = _as_classes("warn", self.warn)
        deny = _as_classes("deny", self.deny)
        overlap = (allow & warn) | (allow & deny) | (warn & deny)
        if overlap:
            listed = ", ".join(sorted(item.value for item in overlap))
            raise ValueError(f"licence class listed more than once: {listed}")
        missing = set(LicenceClass) - allow - warn - deny
        if missing:
            listed = ", ".join(sorted(item.value for item in missing))
            raise ValueError(f"policy does not cover: {listed}")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "allow", allow)
        object.__setattr__(self, "warn", warn)
        object.__setattr__(self, "deny", deny)

    @classmethod
    def build(
        cls,
        name: str,
        *,
        allow: Iterable[LicenceClass] = (),
        warn: Iterable[LicenceClass] = (),
        deny: Iterable[LicenceClass] = (),
    ) -> CustomPolicy:
        return cls(name, frozenset(allow), frozenset(warn), frozenset(deny))


def _as_classes(field: str, values: Iterable[LicenceClass]) -> frozenset[LicenceClass]:
    found: list[LicenceClass] = []
    for item in values:
        if not isinstance(item, LicenceClass):
            raise ValueError(f"{field} must contain licence classes, not {item!r}")
        found.append(item)
    return frozenset(found)


_KEY_BREAKS = re.compile(r"[\s_]+")
_KEY_HYPHENS = re.compile(r"-{2,}")


def _normalize_key(value: str) -> str:
    collapsed = _KEY_BREAKS.sub("-", value.strip().lower())
    return _KEY_HYPHENS.sub("-", collapsed)


def _register(classification: LicenceClass, canonical: str, *aliases: str) -> dict[str, tuple[str, LicenceClass]]:
    entries: dict[str, tuple[str, LicenceClass]] = {}
    for alias in (canonical, *aliases):
        entries[_normalize_key(alias)] = (canonical, classification)
    return entries


def _catalogue() -> dict[str, tuple[str, LicenceClass]]:
    groups = [
        _register(
            LicenceClass.PERMISSIVE,
            "Apache-2.0",
            "apache-2",
            "apache2",
            "apache-2.0-only",
        ),
        _register(LicenceClass.PERMISSIVE, "MIT"),
        _register(LicenceClass.PERMISSIVE, "MIT-0"),
        _register(LicenceClass.PERMISSIVE, "BSD-2-Clause"),
        _register(LicenceClass.PERMISSIVE, "BSD-3-Clause"),
        _register(LicenceClass.PERMISSIVE, "BSD-3-Clause-Clear"),
        _register(LicenceClass.PERMISSIVE, "ISC"),
        _register(LicenceClass.PERMISSIVE, "0BSD"),
        _register(LicenceClass.PERMISSIVE, "Unlicense"),
        _register(LicenceClass.PERMISSIVE, "Zlib"),
        _register(LicenceClass.PERMISSIVE, "CC0-1.0", "cc0"),
        _register(LicenceClass.PERMISSIVE, "PDDL-1.0"),
        _register(LicenceClass.PERMISSIVE, "CDLA-Permissive-1.0"),
        _register(LicenceClass.PERMISSIVE, "CDLA-Permissive-2.0"),
        _register(LicenceClass.ATTRIBUTION, "CC-BY-4.0"),
        _register(LicenceClass.ATTRIBUTION, "CC-BY-3.0"),
        _register(LicenceClass.ATTRIBUTION, "CC-BY-2.5"),
        _register(LicenceClass.ATTRIBUTION, "CC-BY-2.0"),
        _register(LicenceClass.ATTRIBUTION, "CC-BY-1.0"),
        _register(LicenceClass.ATTRIBUTION, "ODC-By-1.0", "odc-by"),
        _register(LicenceClass.SHARE_ALIKE, "CC-BY-SA-4.0"),
        _register(LicenceClass.SHARE_ALIKE, "CC-BY-SA-3.0"),
        _register(LicenceClass.SHARE_ALIKE, "CC-BY-SA-2.0"),
        _register(LicenceClass.SHARE_ALIKE, "GPL-2.0-only", "gpl-2.0", "gpl-2", "gplv2"),
        _register(LicenceClass.SHARE_ALIKE, "GPL-2.0-or-later"),
        _register(LicenceClass.SHARE_ALIKE, "GPL-3.0-only", "gpl-3.0", "gpl-3", "gplv3", "gpl-v3"),
        _register(LicenceClass.SHARE_ALIKE, "GPL-3.0-or-later"),
        _register(LicenceClass.SHARE_ALIKE, "AGPL-3.0-only", "agpl-3.0"),
        _register(LicenceClass.SHARE_ALIKE, "LGPL-2.1-only", "lgpl-2.1"),
        _register(LicenceClass.SHARE_ALIKE, "LGPL-3.0-only", "lgpl-3.0"),
        _register(LicenceClass.SHARE_ALIKE, "MPL-2.0"),
        _register(LicenceClass.SHARE_ALIKE, "ODbL-1.0", "odbl"),
        _register(LicenceClass.SHARE_ALIKE, "CDLA-Sharing-1.0"),
        _register(LicenceClass.NONCOMMERCIAL, "CC-BY-NC-4.0"),
        _register(LicenceClass.NONCOMMERCIAL, "CC-BY-NC-3.0"),
        _register(LicenceClass.NONCOMMERCIAL, "CC-BY-NC-2.0"),
        _register(LicenceClass.NONCOMMERCIAL, "CC-BY-NC-SA-4.0"),
        _register(LicenceClass.NONCOMMERCIAL, "CC-BY-NC-SA-3.0"),
        _register(LicenceClass.NO_DERIVATIVES, "CC-BY-ND-4.0"),
        _register(LicenceClass.NO_DERIVATIVES, "CC-BY-ND-3.0"),
        _register(LicenceClass.NO_DERIVATIVES, "CC-BY-NC-ND-4.0"),
        _register(LicenceClass.NO_DERIVATIVES, "CC-BY-NC-ND-3.0"),
        _register(LicenceClass.PROPRIETARY, "proprietary", "all-rights-reserved"),
        _register(LicenceClass.UNCLEAR, "various", "other", "unclear"),
    ]
    catalogue: dict[str, tuple[str, LicenceClass]] = {}
    for group in groups:
        overlap = set(catalogue).intersection(group)
        if overlap:
            raise RuntimeError(f"duplicate licence aliases: {sorted(overlap)}")
        catalogue.update(group)
    return catalogue


_CATALOGUE = _catalogue()
_URL_PREFIXES = ("https://", "http://")


def parse_policy(value: str) -> Policy:
    try:
        return Policy(value)
    except ValueError:
        known = ", ".join(policy.value for policy in Policy)
        raise ValueError(f"unknown policy {value!r}; expected one of: {known}") from None


def is_url(value: str) -> bool:
    return value.strip().lower().startswith(_URL_PREFIXES)


def canonicalize_licence_token(token: str) -> str:
    """Return the canonical token when this checker knows it."""
    found = _CATALOGUE.get(_normalize_key(token))
    if found is None:
        return token.strip()
    return found[0]


def classify_licence(spdx: str | None, url: str | None) -> LicenceClass | None:
    """Classify a tile licence.

    ``None`` means both the token and the URL are absent. A URL with no known
    token is ``UNCLEAR``: this checker does not interpret licence pages.
    A licence that is both non-commercial and share-alike is reported as
    non-commercial. A no-derivatives term is reported as no-derivatives even
    when it is also non-commercial, because every policy rejects it.
    """
    token = spdx.strip() if isinstance(spdx, str) else ""
    link = url.strip() if isinstance(url, str) else ""
    if not token:
        if link:
            return LicenceClass.UNCLEAR
        return None
    found = _CATALOGUE.get(_normalize_key(token))
    if found is None:
        return LicenceClass.UNCLEAR
    return found[1]


def _builtin(name: str, allow: set[LicenceClass], warn: set[LicenceClass] | None = None) -> CustomPolicy:
    warned = warn or set()
    denied = set(LicenceClass) - allow - warned
    return CustomPolicy.build(name, allow=allow, warn=warned, deny=denied)


_BUILTIN_RULES: dict[Policy, CustomPolicy] = {
    Policy.COMMERCIAL: _builtin(
        Policy.COMMERCIAL.value,
        {LicenceClass.PERMISSIVE},
        {LicenceClass.ATTRIBUTION},
    ),
    Policy.RESEARCH_NONCOMMERCIAL: _builtin(
        Policy.RESEARCH_NONCOMMERCIAL.value,
        {
            LicenceClass.PERMISSIVE,
            LicenceClass.ATTRIBUTION,
            LicenceClass.SHARE_ALIKE,
            LicenceClass.NONCOMMERCIAL,
        },
    ),
    Policy.PERMISSIVE_ONLY: _builtin(
        Policy.PERMISSIVE_ONLY.value,
        {LicenceClass.PERMISSIVE},
    ),
}


def resolve_policy(policy: str | Policy | CustomPolicy) -> CustomPolicy:
    """Return the rules for a built-in name, a ``Policy``, or a custom policy."""
    if isinstance(policy, CustomPolicy):
        return policy
    if isinstance(policy, Policy):
        return _BUILTIN_RULES[policy]
    if isinstance(policy, str):
        return _BUILTIN_RULES[parse_policy(policy)]
    raise ValueError(f"unknown policy {policy!r}")


def assess_policy(
    policy: Policy | CustomPolicy,
    classification: LicenceClass,
) -> tuple[str | None, str | None]:
    """Return ``(error_code, warning_code)`` for one licence class."""
    rules = policy if isinstance(policy, CustomPolicy) else _BUILTIN_RULES[policy]
    code = _CLASS_CODES[classification]
    if classification in rules.allow:
        return None, None
    if classification in rules.warn:
        return None, code
    if classification in rules.deny:
        return code, None
    raise RuntimeError(f"policy {rules.name} does not cover {classification.value}")


def load_custom_policy(path: Path | str) -> CustomPolicy:
    """Load a YAML policy file with ``name``, ``allow``, ``warn``, and ``deny``."""
    file = Path(path)
    try:
        raw = yaml.safe_load(file.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot read policy file: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("policy file must be a mapping")
    unknown = sorted(set(raw) - {"name", "allow", "warn", "deny"})
    if unknown:
        raise ValueError("unknown policy fields: " + ", ".join(unknown))
    name = raw.get("name")
    if not isinstance(name, str):
        raise ValueError("policy name must be a string")
    return CustomPolicy.build(
        name,
        allow=_parse_class_list(raw.get("allow"), "allow"),
        warn=_parse_class_list(raw.get("warn"), "warn"),
        deny=_parse_class_list(raw.get("deny"), "deny"),
    )


def _parse_class_list(value: Any, field: str) -> frozenset[LicenceClass]:
    if value is None:
        return frozenset()
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list of licence classes")
    found: list[LicenceClass] = []
    known = ", ".join(member.value for member in LicenceClass)
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"{field} entries must be strings")
        try:
            found.append(LicenceClass(item))
        except ValueError:
            raise ValueError(f"unknown licence class {item!r}; expected one of: {known}") from None
    return frozenset(found)


def _check_tables() -> None:
    if set(_CLASS_CODES) != set(LicenceClass):
        raise RuntimeError("a licence class has no flag code")
    if set(_BUILTIN_RULES) != set(Policy):
        raise RuntimeError("a shipping policy has no rules")


_check_tables()
