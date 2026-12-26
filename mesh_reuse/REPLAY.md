# Reproduce four missing-only trials

Run from the staging checkout with [the pinned Python dependencies](../requirements.txt) and unmodified Linux `vc_object_ingest` and `vc_object_export` from [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store) on PATH. The trial accepts no existing project. It creates new stores in a private native Linux directory, including intentionally duplicated controls. Do not use a Windows drive mounted in WSL for output.

Prepare the [PHerc. 841 trio](../FRAME841.md#reproduce) at `../originals841` and `../staged841`, the [PHerc. 800 mapped pair](../survey/README.md#reproduction) under `../pair-check/PHerc0800`, and the [PHerc. 139 numbered meshes](../README.md#quick-start) at `../originals` and `../staged`. For PHerc. 139 use the study namespace `92f90373-5de6-48f0-860d-a5b35027df1a` when staging. For the pair, the survey's fetch and preparation step is sufficient. Keep the existing folders unmodified.

~~~bash
set -euo pipefail
umask 077
WORK=$(mktemp -d /tmp/surface-replay-XXXXXXXX)
TRIO=(../originals841 ../staged841)
FRAME=(--volume 20250821151531 --namespace 212d67e5-823b-5a4f-978e-c8d42180cc89
       --manifest-sha256 3eee4b25d0e0af98578a09e1bd151953d0539f367e3417274c1f6ac2cf0cdde7
       --policy segment-ink)
python -B -m mesh_reuse.demo "${TRIO[@]}" "$WORK/all.csv" "${FRAME[@]}" --keep 0,1,2
python -B -m mesh_reuse.demo "${TRIO[@]}" "$WORK/sparse.csv" "${FRAME[@]}" --keep 0,2 --with-mark
python -B -m mesh_reuse.demo ../pair-check/PHerc0800/original ../pair-check/PHerc0800/staged \
    "$WORK/pair.csv" --volume 20250521135224 --namespace 9df96d60-2bc0-53f1-9d13-79f7edd54285 \
    --manifest-sha256 73774f973c0a221224a3ec38c7afcf21670eceb0c670ce99b64f629989ad5da5 \
    --policy custom --keep 0
python -B -m mesh_reuse.demo ../originals ../staged "$WORK/numbered.csv" \
    --volume 20250728140407 --namespace 92f90373-5de6-48f0-860d-a5b35027df1a \
    --manifest-sha256 eaef6f75abfa10d277747c582677abedfa3765e1e3ffbb0171fca722ee17670d \
    --policy custom --keep 3,9,15,21,27,33 --with-mark
awk 'FNR == 1 && NR != 1 {next} {print}' \
    "$WORK/all.csv" "$WORK/sparse.csv" "$WORK/pair.csv" "$WORK/numbered.csv" |
    diff -u evidence/mesh-reuse.csv -
~~~

The [published table](../evidence/mesh-reuse.csv) contains aggregate counts only. The demo generates the earlier copies from zero-based indices in the sorted stage and imports them in reverse order. `segment-ink` models prior IDs for the source parent `mesh`. `custom` assigns deterministic training UUIDs before import. `--with-mark` sets every thousandth valid vertex of the first selected input to 17 on a new single-plane uint8 grid. These values have no archaeological meaning. The same synthetic mark stays on its existing owner. All newly prepared meshes are bare.

The baseline imports all canonical staged copies. A second control removes only the inherited UUID field from fresh ordinary inputs and uses Villa's namespace derivation. The manual control uses the known complement. The planner must independently select exactly those names, verify the earlier owners and then verify a complete native export after the addition. The zero-addition case runs no selective import. Each CSV is completed before publication to a new path.

For purely synthetic offline tests, run `python -B -m pytest -q` from the repository root. No test fixture contains public grids, human annotations or ink data.

