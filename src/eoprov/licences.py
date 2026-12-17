"""Licence tokens and the three shipping policies.

The classes below are rules for this checker. They are not legal advice and
they do not decide whether training a model is a derivative work.
"""

import re
from enum import Enum

from eoprov._never import assert_never


class LicenceClass(str, Enum):
    PERMISSIVE = "permissive"
    ATTRIBUTION = "attribution"
    SHARE_ALIKE = "share-alike"
    NONCOMMERCIAL = "noncommercial"
    NO_DERIVATIVES = "no-derivatives"
    PROPRIETARY = "proprietary"
    UNCLEAR = "unclear"


class Policy(str, Enum):
    COMMERCIAL = "commercial"
    RESEARCH_NONCOMMERCIAL = "research-noncommercial"
    PERMISSIVE_ONLY = "permissive-only"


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


def assess_policy(policy: Policy, classification: LicenceClass) -> tuple[str | None, str | None]:
    """Return ``(error_code, warning_code)`` for one licence class."""
    match policy:
        case Policy.COMMERCIAL:
            return _assess_commercial(classification)
        case Policy.RESEARCH_NONCOMMERCIAL:
            return _assess_research(classification)
        case Policy.PERMISSIVE_ONLY:
            return _assess_permissive(classification)
        case _ as unreachable:
            assert_never(unreachable)


def _assess_commercial(classification: LicenceClass) -> tuple[str | None, str | None]:
    match classification:
        case LicenceClass.PERMISSIVE:
            return None, None
        case LicenceClass.ATTRIBUTION:
            return None, "ATTRIBUTION_REQUIRED"
        case LicenceClass.SHARE_ALIKE:
            return "SHARE_ALIKE", None
        case LicenceClass.NONCOMMERCIAL:
            return "NONCOMMERCIAL", None
        case LicenceClass.NO_DERIVATIVES:
            return "NO_DERIVATIVES", None
        case LicenceClass.PROPRIETARY:
            return "PROPRIETARY", None
        case LicenceClass.UNCLEAR:
            return "UNCLEAR", None
        case _ as unreachable:
            assert_never(unreachable)


def _assess_research(classification: LicenceClass) -> tuple[str | None, str | None]:
    match classification:
        case (
            LicenceClass.PERMISSIVE
            | LicenceClass.ATTRIBUTION
            | LicenceClass.SHARE_ALIKE
            | LicenceClass.NONCOMMERCIAL
        ):
            return None, None
        case LicenceClass.NO_DERIVATIVES:
            return "NO_DERIVATIVES", None
        case LicenceClass.PROPRIETARY:
            return "PROPRIETARY", None
        case LicenceClass.UNCLEAR:
            return "UNCLEAR", None
        case _ as unreachable:
            assert_never(unreachable)


def _assess_permissive(classification: LicenceClass) -> tuple[str | None, str | None]:
    match classification:
        case LicenceClass.PERMISSIVE:
            return None, None
        case LicenceClass.ATTRIBUTION:
            return "ATTRIBUTION_REQUIRED", None
        case LicenceClass.SHARE_ALIKE:
            return "SHARE_ALIKE", None
        case LicenceClass.NONCOMMERCIAL:
            return "NONCOMMERCIAL", None
        case LicenceClass.NO_DERIVATIVES:
            return "NO_DERIVATIVES", None
        case LicenceClass.PROPRIETARY:
            return "PROPRIETARY", None
        case LicenceClass.UNCLEAR:
            return "UNCLEAR", None
        case _ as unreachable:
            assert_never(unreachable)
