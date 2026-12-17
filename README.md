# eo-provenance

Per-tile provenance for Earth-observation training data, and a register of licences for public geospatial model weights.

Earth-observation training sets are rarely one licence. A STAC collection often carries a single `license` field, or the token `various`, while the tiles in a folder came from several scenes, sensors, and providers. After chipping, the filename is what is left. The scene id, the footprint, and the licence that applied to that scene are gone. Nothing records a hash of the tile bytes, so a later swap is invisible.

Model weights have the same split. A model card, a code repository, and a download record can name different grants. A ship decision that remembers one of those pages drops the others.

`eo-provenance` writes one manifest row per tile and checks that manifest against an explicit policy. It also keeps a dated reading of public model-weight licences. The checker applies those rules. It is an engineering policy tool. It is not legal advice, and it does not decide whether training a model is a derivative work.

| Question before you ship | Usual record | What this tool records |
| --- | --- | --- |
| May these tiles train a model I can ship? | One licence on the collection, if any | A licence on every tile, rolled up under a named policy |
| Which scene did this tile come from? | A filename convention | The STAC item id and that item's footprint |
| Have the tile bytes changed? | Nothing stable | SHA-256 of the tile file |
| What licence are these weights under? | A model card, read by hand | A YAML entry with the URL and the date it was read |

## Install

Python 3.11, 3.12, or 3.13.

```bash
pip install eo-provenance
```

From a checkout of this repository:

```bash
pip install -e ".[dev]"
```

The console command is `eoprov`.

## Quick start

The commands below use the fixture collection in this repository. `scene-a` is Apache-2.0. `scene-b` has a licence URL and no token, so the checker marks it unclear. `scene-c` has no tile file, so the build omits it and lists it as unreferenced.

```bash
eoprov build \
  --from-stac tests/fixtures/items.json \
  --tiles tests/fixtures/tiles \
  --out manifest.parquet
eoprov check manifest.parquet --policy commercial --tiles tests/fixtures/tiles --format table
eoprov weights lookup prithvi-eo-2.0
eoprov weights validate
```

`eoprov check --policy commercial` exits 1. Unclear fails that policy, and `scene-b` is unclear. The same manifest passes a custom policy that allows `unclear`. See [Custom policy](#custom-policy).

The same calls from Python:

```python
from eoprov import build_manifest, check_manifest, lookup_weights

build_manifest(
    "tests/fixtures/items.json",
    "tests/fixtures/tiles",
    "manifest.parquet",
)
report = check_manifest(
    "manifest.parquet",
    "commercial",
    tiles_dir="tests/fixtures/tiles",
)
print(report.exit_code, report.to_dict()["summary"])

entry = lookup_weights("prithvi-eo-2.0")
print(entry.licence, entry.commercial_use)
```

`report.exit_code` is 1 for this fixture under `commercial`. `entry.licence` is `Apache-2.0` and `entry.commercial_use` is `yes`.

A tile is included when its file name matches an item:

1. The nearest parent directory whose name is an item id (`tiles/scene-b/chip-0.tif`).
2. Otherwise the file stem (`tiles/scene-a.tif`).
3. Otherwise the longest item id that is a `__` prefix of the stem (`tiles/scene-b__chip-1.tif`).

Accepted suffixes are `.tif`, `.tiff`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.jp2`, `.npy`, `.nc`, and `.bin`. Hidden files and files inside hidden directories are ignored. A tile that matches no item fails the build. An item with no tile is omitted and listed as unreferenced.

Geometry in the manifest is the source item footprint in CRS84 (longitude, then latitude), copied onto every tile from that item. This package does not read raster georeferencing.

The content hash is SHA-256 of the tile bytes, stored as lowercase hex. `eoprov check` always checks that the hash is well formed. Pass `--tiles` to recompute it from the files.

Licence fields come from `properties.license` (an SPDX-style token or `proprietary` / `various`), from a link with `rel: license`, or from a `license` string on the FeatureCollection when an item has none. `eoprov:steps` on the item, when present, is stored as the processing steps. Otherwise `processing:level`, `processing:software`, and `processing:lineage` are recorded. A URL with no known token is unclear: this tool does not interpret licence pages.

## Manifest

GeoParquet 1.1, WKB geometry, primary column `geometry`. File metadata `eoprov.schema_version` is `1`.

| Column | Meaning |
| --- | --- |
| `tile_id` | Stable id. Unique in the file. |
| `geometry` | Source item footprint, WKB, CRS84 |
| `xmin`, `ymin`, `xmax`, `ymax` | Footprint bounds in CRS84, also the GeoParquet bbox covering |
| `source_item` | STAC item id |
| `source_collection` | STAC collection id, if the item has one |
| `licence_spdx` | Canonical token when this checker knows it, otherwise the raw token. Null when only a URL was found |
| `licence_url` | Licence URL, if one was found |
| `processing_steps` | JSON array of objects with a `name` and optional `detail` |
| `content_hash` | Lowercase SHA-256 of the tile bytes |
| `hash_algorithm` | `sha256` |
| `tile_path` | Path of the tile relative to the tiles directory |

## Policies

`eoprov check manifest.parquet --policy <policy>`

| Policy | Passes | Fails |
| --- | --- | --- |
| `commercial` | Permissive terms (Apache-2.0, MIT, BSD, ISC, CC0, Unlicense, CDLA-Permissive-2.0, and the other permissive tokens this checker knows) and attribution terms (CC-BY, ODC-By) | Non-commercial, share-alike / copyleft, no-derivatives, proprietary, unclear, missing |
| `research-noncommercial` | Permissive, attribution, share-alike, and non-commercial terms | No-derivatives, proprietary, unclear, missing |
| `permissive-only` | Permissive terms only | Attribution, share-alike, non-commercial, no-derivatives, proprietary, unclear, missing |

A licence that is both non-commercial and share-alike (for example CC-BY-NC-SA) is reported as non-commercial. A no-derivatives term is reported as no-derivatives even when it is also non-commercial, because every policy rejects it. An unversioned token such as `CC-BY-NC` stays unclear, because the checker does not guess a version.

Attribution under `commercial` is a warning, not a failure: the check still passes and the flag `ATTRIBUTION_REQUIRED` says attribution is required. The same flag is an error under `permissive-only`.

`MIXED` is raised when more than one licence class is present. It is a warning when every tile passes, and an error when any tile fails.

| Exit code | Meaning |
| --- | --- |
| 0 | Passed. Warnings may still be present. |
| 1 | A policy rule failed. Also used when a weights lookup misses, or a link check fails. |
| 2 | The manifest, the policy file, or the register is invalid, a hash does not match, a tile path is missing or unsafe, or the command line is invalid. |

When both a policy rule and an integrity check fail, the exit code is 2.

`--format json` is the default. `--format table` prints the same result as text.

Pass exactly one of `--policy` and `--policy-file`.

## Custom policy

A custom policy names every licence class once, as `allow`, `warn`, or `deny`. Class names are `permissive`, `attribution`, `share-alike`, `noncommercial`, `no-derivatives`, `proprietary`, and `unclear`. A missing licence is always an error. The built-in policies are this same map with fixed choices. A custom policy is how you record a different choice, including allowing `unclear` when you have decided that a bare URL is acceptable for that shipment.

`policy.yaml`:

```yaml
name: allow-unclear-url
allow:
  - permissive
  - unclear
warn: []
deny:
  - attribution
  - share-alike
  - noncommercial
  - no-derivatives
  - proprietary
```

```bash
eoprov check manifest.parquet --policy-file policy.yaml --tiles tests/fixtures/tiles
```

The fixture manifest passes this file with exit code 0: `scene-a` is permissive and `scene-b` is unclear. The report's `policy` field is `allow-unclear-url`. `MIXED` is a warning, because the two tiles are different classes and both are allowed.

From Python the same map is a `CustomPolicy`. Every `LicenceClass` must appear:

```python
from eoprov import CustomPolicy, LicenceClass, check_manifest

policy = CustomPolicy.build(
    "allow-unclear-url",
    allow={LicenceClass.PERMISSIVE, LicenceClass.UNCLEAR},
    deny={
        LicenceClass.ATTRIBUTION,
        LicenceClass.SHARE_ALIKE,
        LicenceClass.NONCOMMERCIAL,
        LicenceClass.NO_DERIVATIVES,
        LicenceClass.PROPRIETARY,
    },
)
report = check_manifest("manifest.parquet", policy)
```

`classify_licence` and `assess_policy` are public if you want the class and the flag code without writing a manifest. `resolve_policy("commercial")` returns the built-in rules as a `CustomPolicy`.

## Model weights register

`register/*.yaml` is a seed of 21 public EO and geospatial models. Each entry was read from the `source_url` on `date_read`. `verification: verified` means that page was read. It does not mean commercial use is allowed.

`commercial_use` is `yes`, `no`, or `unclear`. `unclear` is used when the source does not state a licence, when code and weights disagree, or when the terms do not fit a plain yes or no (OlmoEarth's use restrictions are the example). Nothing in the seed was filled in to close a gap.

This table is an engineering summary of those files. It is not legal advice and it is not permission to redistribute a checkpoint.

| Id | Licence | Commercial use |
| --- | --- | --- |
| `alphaearth-foundations` | unclear | unclear |
| `anysat` | MIT | yes |
| `clay-v1.5` | Apache-2.0 | yes |
| `copernicus-fm` | CC-BY-4.0 | yes |
| `croma` | MIT | yes |
| `dofa` | CC-BY-4.0 | yes |
| `olmoearth-v1-base` | OlmoEarth-Artifact-License | unclear |
| `panopticon` | CC-BY-4.0 | yes |
| `prithvi-eo-1.0-100m` | Apache-2.0 | yes |
| `prithvi-eo-2.0` | Apache-2.0 | yes |
| `prithvi-eo-2.0-300m-tl` | Apache-2.0 | yes |
| `prithvi-eo-2.0-600m-tl` | Apache-2.0 | yes |
| `prithvi-wxc-1.0-2300m` | CDLA-Permissive-2.0 | yes |
| `prithvi-wxc-1.0-2300m-rollout` | Apache-2.0 | yes |
| `remoteclip` | unclear | unclear |
| `satclip-vit16-l40` | MIT | yes |
| `satlaspretrain` | ODC-By-1.0 | yes |
| `satmae` | CC-BY-4.0 | unclear |
| `scale-mae` | CC-BY-NC-4.0 | no |
| `spectralgpt` | unclear | unclear |
| `terramind-1.0-large` | Apache-2.0 | yes |

`eoprov weights lookup <model>` matches the id or an alias, ignoring case. `eoprov weights validate` checks every entry against `register/schema.json`. `eoprov weights verify-links` requests each URL. Give `--map urls.json` to resolve URLs from a JSON object of URL to HTTP status (or `{"status": 404}` / `{"error": "timed out"}`) and make no network calls. A URL missing from the map fails closed. The test suite uses that map and a local HTTP server. CI does not call the public internet, because a dead model card should not fail the package build.

### Contributing an entry

1. Read the model card, the repository licence, or another primary page. Record that exact URL as `source_url` and the day you read it as `date_read`.
2. Copy the fields in `register/schema.json`. The file name must be `<id>.yaml`.
3. Put the licence name the source states in `licence`. If it does not state one, use `unclear`.
4. Set `commercial_use` to `yes` or `no` only when the source supports that. Otherwise use `unclear` and explain why in `notes`. Notes are required whenever `commercial_use` is not `yes`. Quote `yes` and `no` in YAML so they stay strings.
5. Run `eoprov weights validate` and `eoprov weights verify-links`.

## Limitations

- The three built-in policies, and any custom policy, are rules you choose. A pass does not clear a dataset for redistribution.
- The checker does not read a licence page and does not decide that training is a derivative work. Share-alike can pass `research-noncommercial` and still matter for a model you ship.
- Unknown tokens and bare URLs are `unclear`. CC-BY-NC-SA is recorded as non-commercial. CC-BY-NC-ND is recorded as no-derivatives. Unversioned names stay `unclear`.
- Geometry is the STAC item footprint, not the pixel grid of the tile.
- Register rows are true on the `date_read` of the cited page. Pages change. `commercial_use: yes` means the recorded grant allows commercial use as an engineering label.
- A link check looks at HTTP status. A 200 does not mean the licence text is unchanged.
- `verify-links` without `--map` sends requests. CI does not do that.

## Licence

Copyright 2026 Parsa Riahi. Licensed under the Apache License, Version 2.0. See `LICENSE`.
