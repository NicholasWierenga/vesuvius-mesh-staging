# Keep a marked w025 on its original owner

**This is a disposable PHerc. 139 experiment.** The command creates its own stores. It accepts no project database, edits no input folders and emits one aggregate CSV. The [ordinary recovery tool](../recovery139/README.md) still refuses marked or edited surfaces.

A full retry of the 37 staged meshes after the original identity collision can leave two owners of w025. In the [native failure control](../recovery-study/mark.csv), a lookup by the new staged ID found the same coordinates and **none of the 41 synthetic marks**. The marks remained on the original object. An operator who trusts only the new ID could mistake that second grid for an unmarked surface.

In this replay we first establish which original owner survived. We then keep that owner and use only the missing 36 staged inputs. The original mark edit precedes the retry. It changes the existing surface from object version 2 to 3. The comparison starts **after** that edit.

| Check immediately after adding the 36 | [Measured result](../evidence/marked-recovery.csv) |
|---|---|
| Active surface owners and distinct grids | 37 and 37 |
| Earlier w025 object and marked geometry revisions | Both unchanged |
| Mark values retained on the original owner | All 41, with all 117,174 decoded bytes identical |
| Original two-point collections | All 2,423 unchanged |
| Original pending point contacts | All 51 unchanged |
| Remaining surfaces selected on the completed copy | 0 |

An operator who independently identifies the surviving grid and manually omits its staged counterpart can obtain the same result. The [manual comparison](../recovery-study/README.md) illustrates this choice. The demo adds checks of the original owner, stored history, decoded mark and exact 36 additions. It cannot choose an owner for an arbitrary failed project or recover lost annotations.

## Run the experiment

Use Python 3.12 with the [pinned packages](../requirements.txt), the [37 verified original folders](../README.md#quick-start) and all 24 transfer documents from the [Winding Bridges checkout](https://github.com/NicholasWierenga/vesuvius-winding-bridges/tree/2f39f9cef415e058eeeb29ec1b8c28e213ac51a9). Follow [the transfer instructions](../NATIVE.md#conditions-for-reproduction) first. The input index binds each document stem and point payload. No CT data, grids, point files, TIFF marks or project stores are bundled here.

Use a trusted [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store) build with `vc_object_ingest`, `vc_object_links` and `vc_object_export` on PATH. Run from the staging checkout root, on native Linux storage, with a new private output directory outside both inputs. Under WSL, use a native Linux directory for scratch and CSV output. The exporter's atomic rename returned `EINVAL` on a Windows drive under `/mnt/c`. Stop on any error. Never force an overwrite.

~~~sh
set -eu
umask 077
WORK=$(mktemp -d /tmp/marked139-XXXXXXXX)
python -B -m marked139.demo ../originals "$WORK/marked.csv" \
    --pairs ../results \
    --owner 7a305006-d468-5464-ac90-f703c92709a7 \
    --channel mark \
    --mark-sha256 68d2ac436d9832a7c4e6e1df8d9453bb27767e8a6ad068ab317116b106660f30
diff -u evidence/marked-recovery.csv "$WORK/marked.csv"
~~~

The three required options explicitly select the old object, the sole allowed channel and the SHA-256 of the **decoded** uint8 samples in row-major order. Other values are refused. The command creates its own synthetic channel on an isolated clone. It assigns values 1 through 41 at evenly spaced indices among valid vertices of the 354 by 331 grid. This pattern represents no ancient or human annotation. The generated revision and store IDs vary across runs and are compared only within each run.

## What the checks cover

1. The [demo](demo.py) verifies the fixed PHerc. 139 inputs, imports the 2,423 collections, deliberately reproduces the one-of-37 collision with w025 first and creates the original contacts. It captures a closed copy before the single mark edit and another afterward.
2. The [history reader](marked_db22.py) proves the marked revision inherits the original ordered XYZ and that its only new array is the selected mark. The [ledger checks](ledger.py) bind the schema and the collection IDs, point IDs, source document names and ordered coordinates. This is a strict schema-22 experiment. A changed layout or transaction sequence can cause a refusal.
3. The [planner](plan.py) checks the 37-folder manifest, matches the legacy owner and stages only the missing 36. The demo imports them into a fresh copy. The verifier checks all native creation receipts, the journal and the old records. It recomputes the missing set on the completed copy. The CSV field `second_plan_additions` is the size of that set. No second import runs.
4. Before and after the retry, [native exports](mark_check.py) of the same exact store, generation, owner and object version independently confirm the frame, ordered XYZ and all decoded mark samples against the stored chunks and generated fixture. The test does not require TIFF container encodings to match.
5. The [contact checks](marked_edges22.py) compare the original pending records, both endpoint histories and the 102 membership entries. The old surface references still point to version 2. These specific point-only anchors have no named channel dependencies and the relevant points and validity are unchanged. This interpretation follows [Villa's dependency rules](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/geometry/Dependencies.hpp#L217-L272). The graph evidence comes from checked store rows. The exporter alone does not verify links.

The result covers ingestion before any contact refresh. Refreshing the detector can legitimately change winners. The experiment establishes neither physical contact correctness nor fit improvement. For a live project, unrelated edits, other channels, uncertain ownership or incomplete history, use a verified backup and the [Villa editing workflow](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/editing.md).

[Source attribution](../README.md#attribution-and-prior-work) and [AFV input credits](../NATIVE.md#scope) apply. Aggregate evidence follows [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Original code uses the [MIT license](../LICENSE). OpenAI Codex and AI subagents developed and tested this demonstration. It has not received human technical review.

