"""Per-tile provenance manifests and a licence register for Earth observation."""

from eoprov.checker import check_manifest
from eoprov.links import verify_links
from eoprov.manifest import build_manifest, read_manifest
from eoprov.register import load_register, lookup_weights

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "build_manifest",
    "check_manifest",
    "load_register",
    "lookup_weights",
    "read_manifest",
    "verify_links",
]
