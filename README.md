# Stage surfaces for Villa and keep existing IDs

For a **new project**, start with the PHerc. 139 example below. If the project already contains some of the requested grids, [check the import conventions](compatibility/README.md) before retrying. [The overlap planner](mesh_reuse/README.md) can prepare only the missing folders for a supported, closed project copy. The [single-surface recovery procedure](recovery139/README.md) covers a separate failed-import case.

## When different surfaces share an ID

All 37 numbered PHerc. 139 meshes in the [source list](source/mesh_sources139.json) use the same placeholder, `"uuid": "output_tifxyz"`, in `meta.json`. Villa can assign different surfaces the same object ID even when their folders have unique names.

`stage_tifxyz.py` creates a separate copy with stable IDs. By default it replaces only that exact placeholder. Existing canonical UUIDs are preserved. **The source files stay untouched.** No database is opened during staging.

In a [native local-folder test](NATIVE.md) with one dataset namespace, the original import retained one surface and reported 36 problems. The staged import loaded **all 37 with zero problems**. The two stores produced 51 and 2,446 pending point-to-surface links, respectively. Both stores began with the same 2,423 test point collections. The counts measure automatic routing. No review of the links or improvement to a fit is implied.

A simpler workaround produces the same 37 IDs on these examples. Removing the placeholder from temporary metadata copies lets Villa fall back to the full folder name. [Identity controls](IDENTITY_CONTROLS.md) compare the options. The helper adds batch checks for repeated geometry, conflicting identifiers and frame mismatches, plus a verifiable map from the original files to the staged copies.

![PHerc. 139 at Z 5102, showing the single surface available after the failed local import and the 37 available after staging](evidence/section.png)

The orange line is w025, the single surface saved before the first run failed. Both panels use the same plane, scale and source points. All 37 stored coordinate arrays matched the source bytes after staging. The illustration shows a section through the imported meshes. [Native payloads and figure reproduction](NATIVE.md#what-was-actually-stored) · [Vesuvius Challenge, ESRF and Biblioteca Nazionale di Napoli, CC BY-NC 4.0](#attribution-and-prior-work)

[Earlier batches and synthetic marks](IDENTITY_CONTROLS.md#separate-batches-and-marks) · [Other scrolls and actual two-mesh tests](survey/README.md) · [What the native count means](NATIVE.md)

[Three more meshes from PHerc. 841](FRAME841.md) · [Earlier IDs and sidecar checks](OPERATIONS.md)

> **Use a fresh destination after a failed import.** Staging alone checks files and prior manifests. It cannot see an object that Villa already stored under another ID. In our [retry test](NATIVE.md#retrying-a-partial-import), loading all 37 staged folders into a copy of the failed project reported zero problems but left 38 surface records for 37 distinct grids. Keep the original project and any edits intact. Use a separate clean store for the example below.

### If earlier batches used other IDs

Two working import methods can assign different IDs to the **same grid**. In our [stable and prerelease comparison](compatibility/README.md), mixing them left six records for three PHerc. 841 grids. Removing the placeholder alone cannot tell which earlier object carries a mark.

The [overlap planner](mesh_reuse/README.md) checks the existing geometry, frame, ownership and supported channels before selecting any new folders. In a prerelease test, it retained two earlier objects with 37 synthetic mark samples, added the missing third object and selected nothing on the next pass. A careful manual selection matched this result. [Four native comparisons on three scrolls](evidence/mesh-reuse.csv) include a six-of-37 case with 108 synthetic mark samples.

Use this only on an independent, closed, surface-only copy from the tested command-line build. The planner requires verified prior records. It refuses a shared legacy ID, unknown frames, later edits and unsupported channels. It cannot validate a live project or the graphical interface.

### If PHerc. 841 w00 already carries full-size maps

Use the [separate w00 check](ink_owner/README.md) for the narrow case of one or two previously verified grayscale channels. It checks the earlier owner, revisions and decoded samples. It can warn when two proposed channel names resolve to the same stored key. It never edits the existing project.

In [five trials](evidence/w00-owners.csv) with public geometry and synthetic maps, a full retry left four objects for three grids. The extra w00 object had no maps. The check and a careful manual selection both kept three objects with every original sample intact. In a separate [replacement test](evidence/w00-collision.csv), writing the original pixels back restored their values but left a different revision history.

Read the [requirements](ink_owner/WORKFLOW.md) first. A known coordinate frame, the original helper outputs and independent records of the expected channels are essential. Keep unsupported data intact, including any additional maps.

### If Villa already stored one surface

The [recovery planner](recovery139/README.md) identifies a retained PHerc. 139 surface by its stored geometry and source information, then prepares only the missing folders. Use a closed, independent copy. With 2,423 point collections in the test store, the planner preserved the old object and all 51 prior pending contacts, added 36 surfaces and proposed no additions on a second pass. It refuses changed or marked surfaces and ambiguous or unsupported stores. Retain the original and consult a known backup if an edit is present.

A full retry can hide an earlier edit. We attached 41 synthetic marks to the surviving grid and tried the full import in a disposable copy. The marks remained on the old object. Looking up the same geometry by its new ID returned none of them. [Native reproduction, including the manual control](recovery-study/README.md) · [Planner evidence](evidence/recovery-pairs.csv) · [Surface-only case](evidence/recovery-empty.csv)

The general staging utility below works on folders. The recovery planner has a narrower scope. It covers the pinned 37-grid example and the documented Villa schema only.

Two additional experiments show how to check the identity of a surface across imports.

* [Keeping a marked owner](marked139/README.md) uses new disposable stores and synthetic annotations. A missing-only retry retained all 41 values on the original revision. This example accepts no user database. The ordinary planner still refuses edited surfaces.
* [Changing the namespace](recovery-study/NAMESPACE.md) can create 74 records for 37 grids when the ID is derived again from the folder name. Reusing the original staged copies kept the original 37 identities. Preserve both the copies and their manifest.

## Quick start

Use Python 3.12 in a virtual environment. From the source checkout, install the pinned dependencies.

```sh
python -m pip install -r requirements.txt
```

Work on a trusted, local directory tree. Make sure no other process is modifying either directory during the run. Every direct child of the input directory must be a real `*.tifxyz` folder with its files directly inside it. If you already have your meshes in `../originals`, skip the download.

```sh
python source/fetch_meshes139.py ../originals --fetch
```

This optional example uses only the Python standard library. It downloads 58,258,192 bytes from the public bucket and verifies 37 sets of `meta.json`, `x.tif`, `y.tif` and `z.tif` against pinned SHA-256 digests. Add `--cache ../cache` to reuse an existing read-only cache named by SHA-256. To verify an existing copy of this exact collection offline, run `python source/fetch_meshes139.py ../originals --verify-only`.

To reproduce the 37-mesh reference run, use namespace `92f90373-5de6-48f0-860d-a5b35027df1a`. For a different dataset, choose its own namespace. If you need a new one, run the following command once and save the result.

```sh
python -c "import uuid; print(uuid.uuid4())"
```

Replace `YOUR_DATASET_UUID` below with that value. Use the same namespace for every step. [Check the coordinate frame](#check-the-coordinate-frame) before staging. Choose a new staging directory outside the source tree, with an existing parent. The tool refuses to overwrite an existing output directory.

```sh
python stage_tifxyz.py ../originals --namespace YOUR_DATASET_UUID --check
python stage_tifxyz.py ../originals ../staged --namespace YOUR_DATASET_UUID
python stage_tifxyz.py ../originals ../staged --namespace YOUR_DATASET_UUID --verify
```

The first command checks the source without writing a copy. The second creates the staging directory. The third rechecks the source and staged files with the supplied namespace, without writing changes. Stop on any error. If the source changes later, stage it again under a new output path and compare manifests.

## Check the coordinate frame

Before staging, confirm that every surface belongs to the same target volume, scale and coordinate frame. A folder name such as `20250108000000-on-20250728140407-9.362um-t2.tifxyz` identifies the source segment first and the target reconstruction after `-on-`.

Staging stops when the 14-digit target IDs following `-on-` disagree, when the `volume` field in `meta.json` has a conflicting 14-digit prefix, or when multiple folders start with the same 14-digit source segment ID. If the `volume` field is present, it must start with 14 digits followed by the end of the value, a dash, a dot or an underscore. These checks also cover supplied prior manifests. Missing hints can leave a mismatch undetected. Check the source records even when the command succeeds.

Keep only the intended representation of each segment. Do not rename a native-frame mesh and a normalized or remapped copy to make them look unrelated. Changing UUIDs does not transform coordinates.

## Allow another placeholder after review

By default, the only replaceable value is `output_tifxyz`. If you find a different repeated value such as `out`, first check the export history and the affected surfaces. Use `--placeholder KEY` only after confirming that the value is a placeholder shared by distinct surfaces. A repeated name by itself is insufficient evidence.

```sh
python stage_tifxyz.py ../reviewed --namespace YOUR_DATASET_UUID --placeholder out --check
python stage_tifxyz.py ../reviewed ../reviewed-staged --namespace YOUR_DATASET_UUID --placeholder out
python stage_tifxyz.py ../reviewed ../reviewed-staged --namespace YOUR_DATASET_UUID --placeholder out --verify
```

Each additional key must exactly match at least two `uuid` values in the current batch. Use 1–64 ASCII characters. Start with a letter, digit or underscore. The remaining characters may also include dots and dashes. UUID-like keys are rejected. Repeat `--placeholder` once per reviewed key and use the same options for all three commands. The 37-mesh example needs no additional keys.

## Add a later batch

Keep each `staging.json` in a trusted location. When staging a separate batch for the same dataset, supply each earlier manifest with `--prior PATH_TO_STAGING_JSON`. Repeat `--prior` once per manifest on the check, staging and verification commands. All manifests must use the same dataset namespace.

```sh
python stage_tifxyz.py ../next --namespace YOUR_DATASET_UUID --prior ../staged/staging.json --check
python stage_tifxyz.py ../next ../next-staged --namespace YOUR_DATASET_UUID --prior ../staged/staging.json
python stage_tifxyz.py ../next ../next-staged --namespace YOUR_DATASET_UUID --prior ../staged/staging.json --verify
```

The helper refuses previously used UUIDs, folder names and aliases. It also detects an ordinary copy or a regridded version containing the same valid XYZ samples with the same multiplicities, even when the grid is rotated. It checks only the local inventories you provide. It cannot detect collisions in an unlisted batch or a store, or prevent future conflicts.

## Inspect the result

Open `../staged/staging.json` and check the namespace, folder names and surface count. Keep this manifest with the staged files. Because the staged UUID is already canonical, Villa skips its own `uuid_derivation` annotation. The manifest preserves the mapping. Its `schema_version` is 1. Each entry in `surfaces` records the following information.

| Field | Meaning |
|---|---|
| `folder`, `action` | Original folder name and the action taken |
| `source_uuid`, `uuid` | Source and staged identities |
| `original_meta_sha256` | Digest of the original `meta.json` |
| `geometry_sha256` | Digest of sorted valid XYZ triples, retaining repeated points |
| `shape_yx`, `xyz_count` | Grid shape and number of valid vertices |
| `volume_hint` | 14-digit volume prefix, when present in the metadata |
| `files` | Each staged file’s relative name and SHA-256 digest |

Only the `uuid` metadata value changes for a placeholder. Coordinate TIFFs and regular sidecar files are copied byte for byte under their original names. The tool leaves grid orientation, scale and external references alone.

For the pinned 37-mesh example and reference namespace, the staging check found 37 distinct derived UUIDs. All 111 coordinate TIFF digests matched the source list. The SHA-256 of the resulting `staging.json` was `eaef6f75abfa10d277747c582677abedfa3765e1e3ffbb0171fca722ee17670d`. A different namespace produces different IDs and a different manifest.

## Try an isolated native import

For the listed PHerc. 139 meshes, use a **new scratch store** and the 9.362 µm reference frame. This separate step requires a built `vc_object_ingest` from [Villa revision 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99). The example volume and scale apply only to these registered meshes.

```sh
vc_object_ingest --db ../pherc139-check.vcobj --author staging-check --derive-uuids YOUR_DATASET_UUID --volume-uuid 20250728140407 --scale-factor 1 --surface ../staged
```

Check the exit status and reported object counts. For the example collection, expect 37 distinct surfaces. [Villa commits surfaces individually](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/ingestion.md#L44-L52). A failed import can leave earlier objects in the store. Keep the log, resolve the issue and retry with another empty scratch store. Do not run this example against a working database. The staging tool cannot repair links or migrate existing identities.

## Why folder names matter

[Villa’s surface reader](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/SurfaceInput.cpp#L81-L89) prefers a nonempty metadata UUID to the directory name. [Its UUID derivation](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/GeometryInput.cpp) preserves valid UUIDs and otherwise uses the selected name. All 37 placeholder values supply the same key. The `--renumber-point-ids` option applies to point collections and cannot resolve a surface collision.

For a placeholder the helper uses `uuid.uuid5(namespace, "patch:" + directory.name)`, including the final `.tifxyz`. This matches Villa’s fallback when a surface UUID is absent. Moving a collection to another parent directory leaves the derived identities unchanged. Renaming a surface or changing namespaces changes its derived ID. Replacing geometry under an unchanged name keeps the ID. Check the hashes before treating a copy as the same material.

## What the checks cover

* Use unique, Windows-portable names ending in lowercase `.tifxyz`. Avoid reserved device names, links, reparse points, nested directories and non-regular files. The namespace must be a canonical lowercase, non-nil RFC 4122 UUID.
* Each surface needs `type` set to `seg`, `format` set to `tifxyz`, two positive scale values and matching `x.tif`, `y.tif` and `z.tif` grids. Each grid must be a single 2-D float32 image of at most 8 million pixels with standard TIFF orientation. Use finite XYZ, positive z and at least one valid point. A missing vertex must use `(-1, -1, -1)`. This follows [Villa’s coordinate validity rule](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/include/vc_object_store/geometry/Geometry.hpp#L87-L92) with extra checks. By default x and y must be nonnegative. For a registered surface extending past the XY origin, inspect the transform and bounds first. Use `--allow-negative-xy` in all three steps only for such a reviewed batch. This flag cannot authorize partial -1 sentinels or nonpositive z.
* Unknown ID forms, an existing `uuid_derivation` on a placeholder, repeated output UUIDs and repeated geometry require review. The duplicate check ignores auxiliary files and compares valid XYZ samples with multiplicity. Rotating or flipping the index grid leaves that collection of samples unchanged. A new sampling density or a coordinate transform can change the samples and escape this check.
* Resolve conflicts using the source provenance. Renaming a duplicate or choosing a different namespace just to bypass a collision risks creating two identities for the same material. Passing the checks cannot establish that a surface is correctly registered or belongs to a particular winding.

## Offline tests

Run `python -m pytest -q` in the source checkout. The tests use synthetic inputs. No network, native library or real database is required. Some tests of filesystem links skip when the operating system does not permit link creation.

## When to use another route

* [Villa change 1299](https://github.com/ScrollPrize/villa/pull/1299) added an explicit UUID option for fresh OBJ conversions. In the [pinned converter](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/volume-cartographer/apps/src/vc_obj2tifxyz.cpp#L153-L161), directory exports accept `--uuid`. Store output assigns an ID itself. See also [change 2077](https://github.com/ScrollPrize/villa/pull/2077).
* For existing **local folders** this tool makes checked copies for use with a single dataset namespace. [Villa change 3147](https://github.com/ScrollPrize/villa/pull/3147) describes an earlier example of assigning an ID to an imported copy for the channel workflow. Our example uses only PHerc. 139.
* For **registered remote sources**, [Villa's registered geometry API](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/ingestion.md#L138-L159) supports a different identity path. An existing URL placeholder can supply its own object identity. That is outside the scope of this local-folder comparison.
* For a populated project, use the project's existing surface identities and review the [upstream editing workflow](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/editing.md). Staging does not migrate links, annotations or store history.

## Attribution and prior work

The [PHerc. 139 data](https://scrollprize.org/data_browser/PHerc0139) come from the Biblioteca Nazionale di Napoli. The examples use ESRF acquisition `20250720065842` and numbered meshes registered to reconstruction `20250728140407` at 9.362 µm. Credit Vesuvius Challenge / EduceLab, Giorgio Angelotti and coauthors, *Vesuvius Challenge – CT Scans of Herculaneum Papyri*. See the [citation guidance](https://scrollprize.org/data#how-to-cite) and [bucket license](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/LICENSE.txt). Source data and adapted copies remain subject to [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Aggregate findings tables use the same CC BY-NC 4.0 terms. This package contains no mesh payloads. The [MIT license](LICENSE) covers the original software.

[aviAd12g’s tifxyz-doctor](https://github.com/aviad12g/tifxyz-doctor/tree/5ca0444fb31863c8e02466316bf9e560cf567876) previously documented UUID reuse in a read-only survey. [khj1222’s ink export workflow](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/docs/37_ink_maps_as_vc3d_channels.md) already replaces the placeholder with a deterministic UUID. The [existing copy helper](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py#L212-L236) already keeps the old key and can copy a single mesh without extra channels. [The August producer audit](https://huggingface.co/datasets/AviadCoh/vesuvius-august-evidence/blob/main/uuid-producer-audit/README.md) found a match to legacy converter defaults. The original production command remains unverified. This tool adds whole-batch checks, previous-batch comparisons, byte verification and Villa-compatible full-folder keys.

OpenAI Codex and AI subagents developed and tested this utility. It has not received human technical review.
