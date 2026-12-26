# Inspect an earlier owner without writing to it

The [disposable replay](REPLAY.md) is the tested entry point. The commands here separate registration, preflight and verification for the **same closed study setup**. They do not accept other sheets, frame scales or projects. Stop if any required witness is unavailable.

## 1. Identify the original inputs

Use the [three verified PHerc. 841 folders and stage](../FRAME841.md#reproduce), a trusted [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store) export executable on PATH and [the pinned Python dependencies](../requirements.txt). Work on a private native Linux filesystem. Atomic export can fail on WSL drives under `/mnt/c`. Keep all inputs and outputs in separate directories. Do not share the generated receipts or exports.

* Confirm the [literal earlier path and assigned owner](PRIOR.md). A copied helper folder can keep its identity after relocation. Running the helper anew from a different raw input parent can assign a different ID. `--store-uuid` selects the database target only. It does not override the folder target. Do not assume both targets used the same owner.
* Keep the complete earlier helper output with its metadata, three XYZ TIFFs and the original channel TIFFs. Each key needs a separate, previously trusted SHA-256 of decoded uint8 pixels in row-major order. An abbreviated digest, TIFF container hash or newly observed export cannot establish the intended samples. File hashes and decoded hashes serve different purposes.
* A store-only helper run does **not** create a folder witness or a pre-edit backup. For later additions, both the independent matching helper output and an authenticated snapshot taken before the first addition are mandatory. The pre-edit copy must contain the same bare w00 object alone. A different run with identical pixels is not a substitute.
* Start with a fresh private source directory. The helper may leave older maps in a reused output. A third map, including `ink_ink9um_s43_reverse` from the published folder report, is unsupported. Keep it intact and stop.
* Check volume `20250821151531` and coordinate scale 1 before adding channels. A subsequent channel edit can leave a previously unknown frame unset. See the [version comparison](VERSIONS.md). No frame is inferred from the surface title.

## 2. Register the expected samples

Use Bash from the repository root. This example assumes the synthetic roundtrip two-channel evidence under `EARLIER`. Set `FIRST_SHA` and `SECOND_SHA` from the trusted earlier inputs. Repeat `--channel` in the original addition order. For one channel supply only that key and its own digest.

~~~bash
set -euo pipefail
umask 077
W=$(mktemp -d /tmp/w00-preflight-XXXXXXXX)
OWNER=31d4619f-0769-54cd-bd5d-712dc055b195
RECEIPT=$(python -B -m ink_owner.contract "$EARLIER" "$W/receipt.json" \
    --owner "$OWNER" --channel "ink_ink9um_s43=$FIRST_SHA" \
    --channel "ink_reader_v3=$SECOND_SHA")
printf '%s\n' "$RECEIPT"
~~~

The [registration check](contract.py) binds the expected names and samples to all earlier file digests. Keep this receipt digest separately. It protects against subsequent changes. The original source path is an operator assertion constrained by the accepted profile. The receipt cannot prove where a folder was historically located.

## 3. Check the closed prior copy

Use only independently verified, closed, complete, standalone snapshots made after a clean shutdown and checkpoint. Never give this command a live store. Never copy a running SQLite database, remove sidecars, reuse a failed trial or force an overwrite. Set `BEFORE` and `BEFORE_SHA` to a separate copy and its recorded digest from after channel publication and before any neighbors.

For channels present at initial ingestion, leave `BASE=()`. For subsequent additions use `BASE=(--bare "$BARE" --bare-sha256 "$BARE_SHA")`. New revisions are accepted only in the exact one- or two-addition chain ending at the selected owner. The planner checks each inherited array against its actual publisher. The numbers describe different quantities. The mesh has XY scale values `[0.05, 0.05]`, the registration has scale factor 1, and the synthetic maps have 20 pixels per grid step.

~~~bash
BASE=()
# For later additions replace BASE above with the authenticated pre-edit option.
INPUT=(../originals841 ../staged841 "$EARLIER" "$W/receipt.json"
       "$BEFORE" "$W/proposal" --receipt-sha256 "$RECEIPT"
       --snapshot-sha256 "$BEFORE_SHA" "${BASE[@]}")
python -B -m ink_owner.plan "${INPUT[@]}" > "$W/result.json"
cat "$W/result.json"
PLAN=$(python -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["plan_sha256"])' "$W/result.json")
python -B -m ink_owner.plan "${INPUT[@]}" --plan-sha256 "$PLAN"
~~~

The [planner](plan.py) reads the native history and exports exact versions from independent temporary replicas. It creates `proposal/plan.json` and `proposal/missing/` with just the two neighboring meshes. Earlier maps never enter that folder. Any mismatch stops the operation.

For a read-only test of a proposed **single forward** helper stem, append `--check-name Reader-V3` to the final verification command. With `ink_reader_v3` already present this must stop. This optional check tests the keys at the time of the snapshot. It neither persists a name reservation nor controls future writes. It does not expand reverse or both-direction requests. A clear name alone cannot authorize an edit. A careful script using the [pinned normalization function](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py#L190-L195) can make the same comparison. Multiple channel requests can commit separately in the [native importer](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/apps/vc_object_ingest.cpp#L104-L124). A failure on a later channel does not roll back an earlier replacement.

## 4. Verify a separate trial

Only the [demonstrations](REPLAY.md) automate imports, exclusively into disposable stores they create. For a manual rehearsal, confirm a new isolated clone is byte-identical to `BEFORE`. Immediately before native ingestion, repeat the recheck using that clone in place of `BEFORE`. Use only the verified `proposal/missing/`, the indicated level-zero frame and the original dataset namespace on the scratch clone. Do not touch a real project. Keep the recorded prior copy unchanged.

After the trial is cleanly closed, set `AFTER` and `AFTER_SHA` to a separate complete result snapshot and its independent digest. Use the input array referring to the **unchanged** earlier copy.

~~~bash
python -B -m ink_owner.plan "${INPUT[@]}" --plan-sha256 "$PLAN" \
    --after "$AFTER" --after-sha256 "$AFTER_SHA"
~~~

Success requires two new creation commits, the complete three-owner roster, both expected bare additions and the exact earlier revision, history and named payloads. `missing=2` records the original proposal. `remaining=0` means the after-check found the full requested roster. Reusing a completed copy as a fresh starting point is refused. Do not infer that a different store matches this trial.

