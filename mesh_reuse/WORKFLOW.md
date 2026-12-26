# Preflight a closed surface-only copy

For a self-contained exercise without any user-provided database, start with [the four disposable tests](REPLAY.md). The standalone planner below reads folders only. The preceding capture tool needs a closed scratch copy to establish that the export covers every owner.

## Stop before capture if the source is uncertain

Use only a trusted, independent, complete, closed, standalone copy made after a clean shutdown and checkpoint. Keep any project and its backups separate. Never pass an active store, make a filesystem copy of a running database, unlink its journals or use hard links. Keep the original files and all receipts immutable throughout. Names, channels, geometry and paths in exports or receipts may be sensitive.

Use the [tested CLI build and input limits](README.md#what-can-be-matched). Check the intended reconstruction and scale from registration records. A successful import can leave both unknown. If they are missing, stop. For a new disposable example only, establish the correct level-zero frame independently and import fresh copies with the verified volume and coordinate scale. Adding metadata cannot transform wrong-frame coordinates. Do not edit an existing store to make a check pass.

The complete request consists of the original folders and a verified [standard stage](../README.md#quick-start), with ordinary placeholders or canonical IDs. Each folder needs exactly one matching `-on-<volume>` marker or explicit compatible `coordinates`. The approved stage must use the original dataset namespace. At least one requested key must be derived. For a prior custom ID or mark, also keep the separately verified earlier stage of those already imported canonical folders. Do not reconstruct a missing earlier inventory from the proposed IDs. A manifest describes expected files. The full capture establishes what was committed.

## 1. Capture on a separate replica

Use Bash from the staging checkout with trusted `vc_object_export` on PATH. Use a private **native Linux filesystem** for the new output, including under WSL. The exporter's no-replace rename failed with `EINVAL` on a mounted Windows drive. These examples assume the earlier copy at `../private/before.vcobj` and the PHerc. 841 inputs. Set `BEFORE_SHA` to the independently recorded SHA-256 of the closed copy and keep the printed capture digests separately.

~~~bash
set -euo pipefail
umask 077
W=$(mktemp -d /tmp/mesh-reuse-XXXXXXXX)
BEFORE=../private/before.vcobj
NS=212d67e5-823b-5a4f-978e-c8d42180cc89
VOL=20250821151531
MANIFEST=3eee4b25d0e0af98578a09e1bd151953d0539f367e3417274c1f6ac2cf0cdde7
MARK=()
CAPTURE=$(python -B -m mesh_reuse.capture "$BEFORE" "$W/before" \
    --snapshot-sha256 "$BEFORE_SHA" "${MARK[@]}")
printf '%s\n' "$CAPTURE"
~~~

For one approved synthetic mark, replace `MARK=()` **before capture** with `MARK=(--mark-owner "$OWNER" --mark-sha256 "$MARK_SHA")`. Use the existing canonical owner and the SHA-256 of the independent, decoded, single-plane uint8 samples in row-major order. The digest of the TIFF file is different. The earlier stage must include its original `mark.tif`. Omission or an extra mark stops the capture.

The tool first checks the closed file and its digest. Readers and native commands operate on an independent temporary replica. Its output contains `capture.json` and one version-pinned export per owner. A hand-built JSON file, a selected set of exports or a checksum computed from an untrusted receipt cannot substitute for this step.

## 2. Produce and recheck the missing folders

If the earlier owners have the registered staged IDs, or use Villa’s exact full-folder key derivation, start with `PRIOR=()`. For earlier custom canonical IDs, set `PRIOR=(--prior ../earlier-stage --prior-sha256 "$PRIOR_SHA")` using the earlier stage's independently recorded `staging.json` digest. The prior must consist of existing, unedited canonical members of the current request with matching literal names. If Kwon's helper created them with `segment_ink_source_uuid`, append `PRIOR+=(--segment-parent mesh)` using the **actual original parent name**. The helper’s ID depends on it. Keep all three inputs in disjoint trees.

~~~bash
PRIOR=()
# Set the earlier-stage options above here if required.
INPUT=(../originals841 ../staged841 "$W/before" "$W/proposal"
       --namespace "$NS" --volume "$VOL" --manifest-sha256 "$MANIFEST"
       --receipt-sha256 "$CAPTURE" --snapshot-sha256 "$BEFORE_SHA"
       "${PRIOR[@]}" "${MARK[@]}")
python -B -m mesh_reuse.plan "${INPUT[@]}" > "$W/summary.json"
cat "$W/summary.json"
PLAN=$(python -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["plan_sha256"])' "$W/summary.json")
python -B -m mesh_reuse.plan "${INPUT[@]}" --plan-sha256 "$PLAN"
~~~

The planner validates all inputs again when `--plan-sha256` is supplied. Inspect `proposal/plan.json` for the retained owner map. Zero missing produces only the plan. **Do not import anything in that case.** Otherwise `proposal/missing/` contains independent copies of only the named additions. Keep each suppressed ID in your records. The partial folder must never become the authoritative full stage.

## 3. Test only on another disposable clone

Only the [demo](demo.py) runs the importer automatically, in fresh temporary stores. To rehearse manually, verify a new isolated clone against `BEFORE_SHA` before use. If it differs, stop. Never aim a retry at a live destination. For the stated build the import on that private clone uses `--surface "$W/proposal/missing"`, the same namespace, `--volume-uuid "$VOL"` and `--scale-factor 1`. The current IDs of retained surfaces must not be changed. Do not import the full stage or try to transplant marks.

After a clean close, obtain another independent, complete snapshot in `AFTER` and its recorded digest in `AFTER_SHA`. Check it before making any further changes.

~~~bash
LATER=$(python -B -m mesh_reuse.capture "$AFTER" "$W/after" \
    --snapshot-sha256 "$AFTER_SHA" "${MARK[@]}")
python -B -m mesh_reuse.plan "${INPUT[@]}" --plan-sha256 "$PLAN" \
    --after "$W/after" --after-sha256 "$LATER" --after-snapshot-sha256 "$AFTER_SHA"
~~~

Verification requires the same store and generation, unchanged previous records and export files, one new commit per expected owner and no other changes. A successful run reports `remaining` equal to zero for that pinned request. Any failure means stop and retain the evidence for review.

