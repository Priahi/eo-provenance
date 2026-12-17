"""Token canonicalization and licence classes."""

import pytest

from eoprov.licences import (
    CustomPolicy,
    LicenceClass,
    assess_policy,
    canonicalize_licence_token,
    classify_licence,
    resolve_policy,
)


def test_known_aliases_canonicalize() -> None:
    assert canonicalize_licence_token("apache 2.0") == "Apache-2.0"
    assert canonicalize_licence_token("Apache-2.0") == "Apache-2.0"
    assert canonicalize_licence_token("cc by nc sa 4.0") == "CC-BY-NC-SA-4.0"
    assert canonicalize_licence_token("gplv3") == "GPL-3.0-only"
    assert canonicalize_licence_token("not-a-real-licence") == "not-a-real-licence"


def test_classify_special_cases() -> None:
    assert classify_licence("CC-BY-NC-SA-4.0", None) is LicenceClass.NONCOMMERCIAL
    assert classify_licence("CC-BY-NC-ND-4.0", None) is LicenceClass.NO_DERIVATIVES
    assert classify_licence("proprietary", None) is LicenceClass.PROPRIETARY
    assert classify_licence("various", None) is LicenceClass.UNCLEAR
    assert classify_licence("CC-BY-NC", None) is LicenceClass.UNCLEAR
    assert classify_licence(None, "https://example.com/terms") is LicenceClass.UNCLEAR
    assert classify_licence(None, None) is None
    assert classify_licence("  ", "  ") is None


def test_builtin_commercial_warns_on_attribution() -> None:
    rules = resolve_policy("commercial")
    assert rules.name == "commercial"
    assert LicenceClass.PERMISSIVE in rules.allow
    assert LicenceClass.ATTRIBUTION in rules.warn
    assert assess_policy(rules, LicenceClass.ATTRIBUTION) == (None, "ATTRIBUTION_REQUIRED")
    research = resolve_policy("research-noncommercial")
    assert assess_policy(research, LicenceClass.SHARE_ALIKE) == (None, None)


def test_custom_policy_is_exhaustive() -> None:
    with pytest.raises(ValueError, match="does not cover"):
        CustomPolicy.build("partial", allow={LicenceClass.PERMISSIVE})
    with pytest.raises(ValueError, match="more than once"):
        CustomPolicy.build(
            "overlap",
            allow={LicenceClass.PERMISSIVE},
            deny=set(LicenceClass),
        )
    with pytest.raises(ValueError, match="policy name"):
        CustomPolicy.build("Commercial", allow=set(LicenceClass))
