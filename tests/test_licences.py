"""Token canonicalization and licence classes."""

from eoprov.licences import LicenceClass, canonicalize_licence_token, classify_licence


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
