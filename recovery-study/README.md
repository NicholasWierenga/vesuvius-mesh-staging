# What a successful retry can hide

**Check the destination before retrying a failed import.** On a copy of the PHerc. 139 project that retained w025, Villa reported 37 additions and zero problems. The result had 38 surface objects for 37 distinct XYZ grids. Looking up w025 by its new staged UUID missed a synthetic mark attached to the existing object.

This [fixed replay](replay.py) uses new disposable stores and never accepts a project database. It reproduces the [original failure](../NATIVE.md) with w025 supplied explicitly first. A different input order can leave a different survivor. The 36-folder comparison is a hand-selected control for this exact case. It is unsafe to assume the same omission in another store.

## What the native commands stored

See also [the namespace control](NAMESPACE.md) and [the marked-surface experiment](../marked139/README.md). In the latter, the operator verifies the existing mark before and after adding only the missing surfaces.

| Starting surfaces | Operation | Exit | Added | Problems | Active surfaces | Distinct grids |
|---|---|---:|---:|---:|---:|---:|
| None | Import originals, w025 first | 1 | 1 | 36 | 1 | 1 |
| None | Import staged copies | 0 | 37 | 0 | 37 | 37 |
| None | Use full folder names as keys | 0 | 37 | 0 | 37 | 37 |
| Existing w025 | Retry all staged copies | 0 | 37 | 0 | 38 | 37 |
| Existing w025 | Retry all folder keys | 0 | 37 | 0 | 38 | 37 |
| Existing w025 | Import the other 36 staged copies | 0 | 36 | 0 | 37 | 37 |

The [import receipts](imports.csv) compare actual stored data. The simple fallback changes `meta.json` on copies by substituting each complete folder name, including `.tifxyz`, for `output_tifxyz`. With the same namespace, [Villa’s native derivation](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/SurfaceInput.cpp#L81-L91) produces the same 37 UUIDs and geometries as staging on a clean store. The fallback also leaves 37 native derivation records. The canonical staged imports carry their mapping separately in `staging.json`. Neither approach by itself reconciles an earlier partial import.

The hand-selected case keeps w025's earlier UUID and current geometry revision. Only 36 of the final 37 IDs therefore match the staged manifest. In each arm the replay verifies the active object IDs, frame, grid scale, dimensions and every XYZ tile against the [pinned sources](../source/mesh_sources139.json). It rejects a failed SQLite integrity check or an uncheckpointed write log. The readback targets local schema 22.

## One grid, two lookups

On a separate copy of the partial store, the test adds a synthetic `mark` channel through [Villa’s supported channel editor](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/editing.md#L65-L88), then retries all 37 staged folders. The fixture assigns values 1 through 41 at evenly spaced indices of the valid samples in row-major order. It represents no archaeological observation.

| Native export of w025 | UUID | Result |
|---|---|---|
| Existing record | `7a305006-d468-5464-ac90-f703c92709a7` | All 41 mark values intact |
| Staged duplicate | `901dec83-706c-525f-87fe-e9215359e7be` | No mark channel |

Both exports reproduced the same 354 × 331 XYZ grid. The [channel receipt](mark.csv) records the ordered XYZ hash and the marked array hash. A blank pixel count means the channel is absent. The old object's data remain intact. A downstream tool using only the newly staged ID will see a different object.

## Refreshing pending contacts

The optional [link comparison](relink.csv) uses the same 2,423 point collections in each store. Before refresh, importing the remaining grids preserved all 51 pending contacts on the old owner. After running Villa's detector on the full set, 43 retained their edge IDs and 8 points switched to a different winning grid in the 36-folder recovery. The extra duplicate in the 37-folder retry did not raise the total above 2,446. A correct contact count alone cannot rule out a duplicate.

The replay compares every active contact against the fresh staged run by collection UUID, point ID, target XYZ digest, triangle indices, anchor coordinates, projected grid coordinates and detector distance. Pairwise identity selection between duplicate grids can depend on tie ordering. The table reports what happened here. All contacts are pending. The checks establish neither the true physical attachments nor the accuracy of a fitted surface.

## Reproduce in a private directory

From the staging checkout, follow the [setup and original mesh download](../README.md#quick-start). Use [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store) with `vc_object_ingest` and `vc_object_export` on PATH. Use a local Linux temporary directory with enough space for the scratch copies and support for atomic directory renaming. On WSL, keep the temporary workspace on the Linux filesystem. Supply a new output directory outside the inputs.

```sh
python recovery-study/replay.py ../originals ../retry
```

For the optional contact test, first generate all 24 transfer documents with the pinned [winding bridges checkout](https://github.com/NicholasWierenga/vesuvius-winding-bridges/blob/2f39f9cef415e058eeeb29ec1b8c28e213ac51a9/BENCHMARK.md#L58-L59). Run the following from that checkout.

```sh
python -m benchmark.run transfer ../cache ../results --fetch
```

Return to the staging checkout with `vc_object_links` also on PATH. Pass the path to those results. The script checks the [point document digests](../benchmark/bridge-documents.json) before importing them.

```sh
python recovery-study/replay.py ../originals ../retry-with-links --pairs ../results
```

The script creates the partial state using repeated `--surface` arguments in one command. It deliberately omits w025 when issuing the 36-folder control. The following command forms describe the internal steps on scratch copies. The replay supplies each path and UUID and never requests permission to overwrite an export.

```sh
vc_object_ingest --db COPY --author A3 --derive-uuids 92f90373-5de6-48f0-860d-a5b35027df1a --volume-uuid 20250728140407 --scale-factor 1 --surface FOLDER
vc_object_ingest --db COPY --author A3 --surface-channel EXISTING_UUID mark SYNTHETIC_TIFF
vc_object_export --db COPY --uuid LOOKUP_UUID --output NEW_FOLDER
vc_object_links --db COPY --author A3 --link-pcl-surfaces
```

The reports contain only counts, identifiers and digests. Credit [Vesuvius Challenge / EduceLab, ESRF and Biblioteca Nazionale di Napoli](../README.md#attribution-and-prior-work) and the [AFV V2 input providers](../NATIVE.md#scope). Aggregate tables and adapted data follow [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Original code is [MIT licensed](../LICENSE).
