# Reproduce the native controls

The [operator instructions](WORKFLOW.md) use an independently known earlier owner. These controlled trials instead create their own isolated stores and grayscale patterns from scratch. The commands accept no existing database, model checkpoint, prior prediction, network endpoint or GUI project.

## Prerequisites

1. Use Python 3.12 with [the pinned dependencies](../requirements.txt) and trusted Linux `vc_object_ingest` and `vc_object_export` binaries on PATH, both from [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store). This planner is deliberately specific to schema 22. Use a native Linux temporary filesystem with room for the trial stores and TIFFs.
2. Prepare [all three public PHerc. 841 inputs and their verified stage](../FRAME841.md#reproduce). Use the recorded 9.366 µm reconstruction, scale 1 and dataset namespace. The bare stage's `staging.json` SHA-256 must be `3eee4b25d0e0af98578a09e1bd151953d0539f367e3417274c1f6ac2cf0cdde7`.
3. Supply a trusted local copy of [Hyojun Kwon's script](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py). The trial checks its SHA-256 after normalizing CRLF to LF and runs that pinned code from a temporary file. It uses `--prediction` and performs no rendering or inference.

## Commands

Run these from the staging repository root. Each profile creates a fresh source tree and a new store. Exact native exports of inherited channels can take several minutes across a complete comparison.

~~~bash
set -euo pipefail
umask 077
W=$(mktemp -d /tmp/w00-replay-XXXXXXXX)
HELPER=../vesuvius-challenge/tools/segment_ink.py
INPUT=(../originals841 ../staged841)
python -B -m ink_owner.collision "${INPUT[@]}" "$W/collision.csv" --helper "$HELPER"
diff -u evidence/w00-collision.csv "$W/collision.csv"

run_case() {
    python -B -m ink_owner.demo "${INPUT[@]}" "$W/$1.csv" --helper "$HELPER" \
        --route "$2" --profile "$3" --count "$4"
}
run_case pair roundtrip initial 2
run_case single roundtrip additive 1
run_case two_edits roundtrip additive 2
run_case catalog_one catalog initial 1
run_case catalog_two catalog additive 2
awk 'FNR == 1 && NR != 1 {next} {print}' "$W/pair.csv" "$W/single.csv" \
    "$W/two_edits.csv" "$W/catalog_one.csv" "$W/catalog_two.csv" \
    | diff -u evidence/w00-owners.csv -
~~~

For a short check, run the collision test and the first `run_case` only. Compare the first result row with [the published table](../evidence/w00-owners.csv). Run `python -B -m pytest -q` for the synthetic offline tests.

## How the comparison works

The [demo](demo.py) generates two deterministic patterns. The second reverses the first pattern horizontally. Their histograms match and their samples differ. A one-channel run uses `ink_reader_v3`. A two-channel run uses `ink_ink9um_s43` followed by `ink_reader_v3`. The earlier operator inputs are identified by **both** their helper filenames and independently generated decoded hashes.

* **Initial**. Run the pinned helper’s store-folder target into a fresh directory. Verify every copied TIFF. Ingest the complete single surface with the explicit coordinate frame.
* **Additive**. Generate the same independent source witness. Import a separately prepared bare helper folder in the correct frame and keep its sealed snapshot. Run the store target once per requested channel. Require exactly one committed addition per name. These witnesses are extra prerequisites for this check.
* **Full retry**. Import the three bare staged inputs into a clone. Read all native point tiles, check the original owner's history and inspect the new alias's array roster. The alias holds only points.
* **Manual omission**. On another clone, issue one import with two literal paths fixed before planning. Check the resulting snapshot with the same post-import verifier as the planned arm.
* **Planned omission**. Revalidate the plan against the exact intended clone and import its two-folder directory. Compare the selected native exports, revisions, array sources and history with the earlier snapshot.

The [name-collision trial](collision.py) uses a distinct single-map store and an earlier receipt. It tests a forward-name warning, replaces a channel only on a temporary copy and restores the original samples through another real helper invocation. Its independent inspection uses the entire visible owner roster, metadata, ordered XYZ, channel samples and a saved revision pair. No tool in this package should be used to replace an operator’s channel.

The CSVs report repeated controls on one public grid, with two naming conventions and several channel histories. They are not separate archaeological observations. Only the CSVs persist after successful completion.

