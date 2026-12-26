# One namespace and 37 local PHerc. 139 folders

A shared legacy key is a problem when two different local surfaces would become one object. The [source manifest](source/mesh_sources139.json) fixes the frame and byte hashes for 37 numbered PHerc. 139 segment folders. All 37 source UUID fields say `output_tifxyz`. All 37 have distinct XYZ geometry. The experiment uses the published transform into volume `20250728140407` at level zero and never resamples a mesh.

## Native results

The [upstream Villa importer and linker](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store) ran on two closed copies of one scratch store. Each copy started with 2,423 unreviewed, two-point same-winding collections from 24 PHerc. 139 crops and no surfaces. We used the same single dataset namespace, coordinate scale and input folder names in both arms. The only changed mesh field was the top-level UUID.

| Local folder input | Import exit | Surfaces imported | Problems reported | Point-to-surface links detected |
|---|---:|---:|---:|---:|
| Original metadata | 1 | 1 | 36 | 51 |
| Staged copies | 0 | 37 | 0 | 2,446 |

The [native readback](evidence/native-staging.csv) counts pending point-to-surface edges among 4,846 point records. With the original files, 25 collections touched one surface at a single endpoint, 13 had both endpoints on one surface and none spanned two surfaces. With the staged copies, 626 had one contact, 789 had two on the same surface, 121 touched two different surfaces and 887 had no contacts. All 37 surfaces received at least one pending link.

[Villa’s detector](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/linking/PointCollectionSurface.cpp#L301-L357) selects at most one winning surface per collection point within the 2.5-voxel radius. Multiple point identifiers may refer to a common location. Pending edges are neither approved attachments nor measurements of correct winding constraints.

The first row deliberately inspects a **partial import** in a disposable database because that failure can otherwise leave an incomplete project. Its link count depends on which surface got in first. Do not continue using a failed import in an operational project. More detected links mean more geometry was available for routing. They may include multiple contacts per collection. There is no inference about physical correctness, reconstruction quality or fitted spiral accuracy.

Passing each folder separately to the same command with `--renumber-point-ids` also left the collisions unresolved. That flag concerns point IDs. The [identity comparison](IDENTITY_CONTROLS.md) describes simpler ways to choose the same keys on these 37 examples. The principal benefit of staging is checking the batch and preserving the provenance of each independent copy.

## Conditions for reproduction

Use the [source fetch, verification, staging and import instructions](README.md#quick-start) in a private working area. With the published inputs and namespace `92f90373-5de6-48f0-860d-a5b35027df1a`, the expected staging manifest has SHA-256 `eaef6f75abfa10d277747c582677abedfa3765e1e3ffbb0171fca722ee17670d`. A fresh empty store can reproduce the surface counts without point collections. The link counts require exactly the matched point inputs.

Use the [native replay script](benchmark/native_staging.py) in the staging checkout with `vc_object_ingest` on PATH. It verifies the original files, stages an independent copy, invokes the importer and checks actual stored UUIDs. It uses temporary empty databases and requires a new CSV path in an existing directory.

```sh
python benchmark/native_staging.py ../originals ../native.csv
```

For the optional point-to-surface test, first reproduce the 24-crop transfer set from the separate [CT winding bridges for PHerc. 139](https://github.com/NicholasWierenga/vesuvius-winding-bridges/tree/2f39f9cef415e058eeeb29ec1b8c28e213ac51a9) source checkout with `python -m benchmark.run transfer ../cache ../results --fetch`. Then return to this checkout. The [input index](benchmark/bridge-documents.json) records each expected document stem and point payload digest. No point geometry is distributed here. The following variant also requires `vc_object_links` on PATH.

```sh
python benchmark/native_staging.py ../originals ../native-with-pairs.csv --pairs ../results
```

The scratch comparison used these commands with a different new copy and input directory per condition. Execute the linking command on the failed arm only for a controlled measurement of the partial state.

```sh
vc_object_ingest --db STORE --author A3 --derive-uuids 92f90373-5de6-48f0-860d-a5b35027df1a --volume-uuid 20250728140407 --scale-factor 1 --surface FOLDER
vc_object_links --db STORE --author A3 --link-pcl-surfaces
```

## What was actually stored

The initial database retained just w025, segment `20250108000000`. Its object ID was `7a305006-d468-5464-ac90-f703c92709a7`. The stored XYZ payload had shape 354 × 331 × 3. The decoded bytes matched the source's three TIFFs stacked as little-endian float32 XYZ, including the missing positions. Every one of the 37 stored arrays in the second database also matched its own source. The [per-object receipt](evidence/payloads.csv) records IDs, shapes and SHA-256 digests. Which conflicting object survives can depend on enumeration order.

To repeat the payload check, use the matching Villa Python bindings and the same pinned native importer as above. The script creates two new disposable stores without point collections, checks the current geometry of every retained object, and reads its stored points. Give a fresh path for the output.

```sh
python benchmark/surface_payloads.py ../originals ../payloads.csv
```

To reproduce the [figure](evidence/section.png) from the published receipts and the 37 originals, install the optional plotting dependency and run

```sh
python -m pip install matplotlib==3.11.2
python benchmark/section.py ../originals ../section.png
```

To draw the result of your own payload check, add `--table ../payloads.csv`. The script verifies input digests and stored geometry hashes. The plane Z = 5,102 is the rounded median of the 37 bounding-box midpoints in the 9.362 µm reconstruction. For display only, split each complete cell from upper left to lower right and intersect both triangles with the XY plane. Leave holes open. The result contains 28,708 line segments. This is a visualization of the measured import outcome. It cannot establish the correctness of the underlying traces. The mesh adaptation and figure are credited to the Vesuvius Challenge, ESRF and Biblioteca Nazionale di Napoli under [CC BY-NC 4.0](README.md#attribution-and-prior-work).

## Scope

Only the local-folder workflow is evaluated. A canonical UUID in original metadata is preserved. Registered URL-backed placeholders, existing store records and producer-side UUID overrides have different semantics. A two-folder URL test on a local HTTP server succeeded under separately registered identities. For local paths, be aware that a recursive dataset root can discover other copies nearby. Isolate the source directory when testing.

The optional comparison uses surface meshes and automatic trace outputs. It contains no scan payloads, text, model weights or stored project files. See the [data credit and terms](README.md#attribution-and-prior-work). The point inputs use [SharpMeow's AFV V2 release](https://huggingface.co/datasets/SharpMeow/pherc0139-afv-fibers/tree/3c6fd38e79007a9662e7990c15a89540db8d3578), with credit to [Qualzz20’s AFV V2 model](https://huggingface.co/Qualzz20/afv_fiber_9um_v2) and [Qualzz's generator](https://github.com/Qualzz/AVF_SPLINE_GENERATOR). Derived tables follow [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).


## Retrying a partial import

The original folder import left one surface in the database, even though the command failed. On an isolated copy of that database, we imported all 37 staged folders under the same namespace. The command exited successfully and reported 37 ingested, zero already in the store and zero problems.

The store now contained **38 active surface objects with 37 distinct XYZ payloads**. The first version of w025 had the placeholder-derived ID. The staged version had the folder-derived ID. The 51 earlier point-to-surface contacts still referenced the original object immediately after ingestion. We did not count them as contacts on the duplicate.

To reproduce the distinction, use disposable copies of the two runs above. Before any relinking, compare importing the staged set into an empty surface collection with importing it into a copy of the original failed run. Count active surface records and compare the stored XYZ tiles and shapes. An ID count or a successful exit alone cannot detect this duplicate. Do not run this experiment on a working project. If a partial store contains edits, retain that store and its history.

Reproduce this [retry and synthetic-mark test](recovery-study/README.md) or run the [recovery planner on disposable stores](recovery139/README.md). The 36-only control in the first study omits a known survivor. The second study reads the store to make that selection.
