"""Per-tile provenance manifests and a licence register for Earth observation.

This package is an engineering policy tool. It is not legal advice.
"""

from eoprov.checker import CheckReport, check_manifest
from eoprov.licences import (
    CustomPolicy,
    LicenceClass,
    Policy,
    assess_policy,
    classify_licence,
    load_custom_policy,
    resolve_policy,
)
from eoprov.links import verify_links
from eoprov.manifest import BuildResult, build_manifest, read_manifest
from eoprov.register import WeightEntry, load_register, lookup_weights

__version__ = "0.1.0"

__all__ = [
    "BuildResult",
    "CheckReport",
    "CustomPolicy",
    "LicenceClass",
    "Policy",
    "WeightEntry",
    "__version__",
    "assess_policy",
    "build_manifest",
    "check_manifest",
    "classify_licence",
    "load_custom_policy",
    "load_register",
    "lookup_weights",
    "read_manifest",
    "resolve_policy",
    "verify_links",
]
