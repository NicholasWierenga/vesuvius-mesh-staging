# Recover the missing PHerc. 139 surfaces

Use this helper only for the pinned local PHerc. 139 example and **closed, independent scratch copies**. For a disposable project, the simplest remedy is to start with a verified copy from before the failed import. For a working project with unknown history, stop and use a known backup or review the project in Villa. The planner covers only the cases listed below.

## Why a successful retry can be wrong

[The native recovery study](../recovery-study/README.md) found that importing the 37 staged folders after one original surface had been committed produced **38 objects for 37 grids**. The existing w025 had Villa's legacy ID `7a305006-d468-5464-ac90-f703c92709a7`. The staged copy would use `901dec83-706c-525f-87fe-e9215359e7be`. Replacing the shared name with each folder's basename solves the clean-import problem but still assigns the existing grid a second identity on retry. A separate controlled edit left 41 synthetic marks on the earlier object and none on its duplicate.

The planner compares the **stored grid** and its provenance against all 37 candidate folders. It never assumes that w025 survived. On closed copies of the study stores the following checks passed.

| Snapshot | Result |
|---|---|
| One original grid retained | Identified its earlier UUID and prepared just the 36 absent folders |
| Immediately after importing those 36 | Verified the one old owner and its revision, 2,423 point collections and all 51 original relationships unchanged |
| Same completed snapshot, second plan | Zero additions and no import directory |
| Full retry with two owners of one grid | Refused to create a plan |
| Separate detector refresh | 43 pending point contacts retained the same winner, eight switched, 2,395 were new and none lost contact |

The [fixed replay](../recovery-study/README.md) selects the other 36 inputs by hand. The automated exercise below determines which folder to omit from the first snapshot and passes just those 36 staged copies to the importer. Refreshing contact winners can revise object versions. **Verify the import before any refresh.** A switched winner can be legitimate. Pending contact counts cannot establish physical correctness or fit quality.

## Disposable exercise

Use the [staging requirements](../requirements.txt), the [37 original directories](../README.md#quick-start) and a trusted [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store) build with `vc_object_ingest` and `vc_object_export` on PATH. Run from the checkout root. For the second command, also supply `vc_object_links` and the [24 transfer documents](../NATIVE.md#conditions-for-reproduction). Use a **new** private output location with an existing parent.

**WSL** — Keep the output CSV, inventory JSON, temporary working folders and copied stores on a native Linux filesystem. The exporter creates its temporary directory under the output parent. On a Windows drive mounted at `/mnt/c`, `renameat2(RENAME_NOREPLACE)` returned `EINVAL`. If that occurs, stop and repeat in a new private Linux directory. Do not remove an existing file or force an overwrite.

```sh
python -B -m recovery139.demo ../originals ../recovery.csv
python -B -m recovery139.demo ../originals ../recovery-points.csv --pairs ../results
```

The demo builds disposable databases, intentionally triggers the collision, stages only missing grids, verifies the recovered snapshot and repeats planning. It never accepts a project database. With `--pairs`, it also compares pending contacts after a separate detector refresh. The original folders contain no real marks. The [no-collection check](../evidence/recovery-empty.csv) exercised a genuine native import in an empty store. It retained the original object, added 36, then proposed zero on the second plan. The [paired check](../evidence/recovery-pairs.csv) repeated the procedure with the 2,423 collections and detector refresh. For both cases, the default native-export checks and the schema-only replay gave byte-identical aggregate CSVs. A changed or marked store is outside this planner's supported input.

## Plan from a separate closed snapshot

Use the same full `../staged` tree as in the [main instructions](../README.md#quick-start) and the namespace that was used for the failed import. The example below assumes the published reference namespace only. Set `WORK` to an existing private directory on native Linux storage with enough free space. `before.vcobj` must already be an independent, closed, complete, standalone copy. Never point the helper at a live operator store. Do not copy a live SQLite file, discard journals, delete lock files or treat a directory containing an incomplete copy as safe.

```sh
NS=92f90373-5de6-48f0-860d-a5b35027df1a
BEFORE=$(python -B -m recovery139.inventory --snapshot "$WORK/before.vcobj" --stage ../staged --namespace "$NS" --output "$WORK/before.json")
python -B -m recovery139.recover ../staged "$WORK/before.json" "$WORK/proposal" --snapshot "$WORK/before.vcobj" --inventory-sha256 "$BEFORE" --namespace "$NS"
```

Stop if a command fails. Keep the printed inventory SHA-256 and plan SHA-256 separately. These hashes check for changes since capture. They cannot authenticate a forged inventory. Keep every inventory private because it contains project metadata and source references.

Read `proposal/plan.json`. The `retained` rows map folder names and proposed staged UUIDs to the UUIDs actually in the store. The `additions` list contains only the remaining candidates. Never substitute a new ID for an existing owner. **If the list is empty, stop.** A completed plan creates no `missing` folder.

Before an experimental import, repeat the planning command with `--verify-ready`. The verification checks the snapshot digest, inventory, stage, plan and every proposed file. Confirm the printed digest still matches the recorded plan.

```sh
python -B -m recovery139.recover ../staged "$WORK/before.json" "$WORK/proposal" --snapshot "$WORK/before.vcobj" --inventory-sha256 "$BEFORE" --namespace "$NS" --verify-ready
```

On another identical closed scratch copy, import **only** `proposal/missing`. Use a fresh clone and do not point the importer at the whole staged tree or the original project. The demo is the automated example of this sequence. It checks the new store on a separate closed snapshot before running any optional detector refresh. Native surface imports are separate commits and may partially succeed. On failure retain the log and re-inventory a closed copy of the resulting state.

## Verify preserved history before relinking

Capture `after.json` from an independent closed post-import copy with the same inventory command, changing the snapshot and output arguments. Keep the same full staged tree and namespace. Use the plan digest recorded before the import as `PLAN_SHA`.

```sh
python -B -m recovery139.verify "$WORK/before.json" "$WORK/after.json" "$WORK/proposal/plan.json" --plan-sha256 "$PLAN_SHA"
```

The verifier checks retained records, active relationships, endpoint pins, surface payloads and the exact planned additions. Run the planner on the verified post-import snapshot again with a **new** output path and the independently recorded digest of `after.json`. It should report zero additions. It expects no intervening edits. Use the existing object ID and [Villa editing workflow](../OPERATIONS.md) for stored marks or changed data. This helper never transfers annotations, changes ownership, removes duplicate objects or rewrites links.

If testing a separate detector refresh on another disposable copy, capture a third inventory afterwards. Run the contact diagnostic on the **two inventories bracketing that refresh**.

```sh
python -B -m recovery139.contact_changes "$WORK/after.json" "$WORK/refreshed.json" "$WORK/contacts.csv"
```

Pending detector contacts are keyed by point-collection UUID and point ID. Ambiguous or unresolved keys must be reviewed separately. A stored winner does not reveal ties with other candidate surfaces.

## Scope of the evidence

* The 37 original folders and all 148 input digests are pinned. Staging changes only the top-level legacy identity. The planner checks folder, name, derived identity, volume, scale, grid dimensions, ordered little-endian float32 XYZ including holes, channels and provenance. An unordered fingerprint can warn about a rotation but cannot establish exact equality.
* The inventory checks a second temporary replica of a closed, single-generation, history-enabled schema-22 store. SQLite opens it in immutable, read-only mode. Villa creates the point-source index only when it is needed. A surface-only snapshot may have none of its tables. A partial index, registrations without matching objects, or any point collection without the full index is refused. The reader checks the application and schema versions, supported features, object heads, revisions, geometry manifests, tile digests, point IDs and supported link history. By default it also checks the native surface exports on that temporary replica. `--reader schema22` explicitly omits the native export cross-check. It does not bypass the pinned payload or history checks. The checks follow the pinned [source identity index](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/imports/SourceIdentityIndex.cpp) and [surface importer](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/SurfaceInput.cpp).
* Supported snapshots contain only unedited reference surfaces, the matching two-point unannotated same-winding collection format and supported pending point-to-surface detector edges. Unknown surfaces, ambiguous identities, unobservable geometry, edited payloads, additional channels, retired objects, composed stores, unsupported references and other schema versions are reasons to stop. A refusal does not mean a project is corrupt.
* Work only with trusted local snapshots and stable directory trees. These checks cannot protect against concurrent changes or prove that differently sampled grids are physically equivalent. The tool cannot make a live store safe by copying one file.

Source, license and data terms follow the [staging credits](../README.md#attribution-and-prior-work) and [trace credits](../NATIVE.md#scope). The [aggregate contact comparison](../evidence/recovery-contacts.csv) and other derived measurements use [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Original code uses the [MIT license](../LICENSE). OpenAI Codex and AI subagents developed the helper. It has not received human technical review.
