# Changelog

## 0.1.0 - 2026-12-17

First public release.

- Build a GeoParquet 1.1 manifest from STAC items and tile files. Each row stores the source item id, the item footprint in CRS84, the licence token or URL, the processing steps, and a SHA-256 of the tile bytes.
- Check a manifest under `commercial`, `research-noncommercial`, `permissive-only`, or a custom policy file. Recompute hashes when a tiles directory is passed.
- Ship a 21-entry register of public geospatial model-weight licences, with lookup, schema validation, and link checks that can run from an offline map.
- State, in the tool and in this repository, that these checks are an engineering policy. They are not legal advice.
