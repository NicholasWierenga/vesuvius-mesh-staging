# PHerc. 841 check on a complete mapped frame

We chose a separate complete test frame before retrieving any geometry. Starting with the frozen survey, group the mapped rows (`tifxyz-transformed`) of PHerc. 841 and PHerc. 1447 by scroll and target volume. Keep groups of at least three roots without sidecars and with at most 80,000,000 bytes. Rank by the sum of XYZ bytes in `survey/registry/signatures.csv` and metadata bytes in `survey/registry/roots.csv`.

PHerc. 841, volume `20250821151531`, had three mapped roots totaling **1,814,424 bytes** (1,813,566 for XYZ and 858 for metadata). The two other eligible totals were 1,815,748 and 7,987,359 bytes. We included all three selected roots. This is a small, size-selected test. The survey had already seen the metadata and object listings.

The frozen checks used [Vesuvius Challenge / EduceLab’s public catalog](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/metadata.json), SHA-256 `0a354596fb522753a1099151794b5b86b0090317c6813d78ebc1846549238876`. It lists public read access, ESRF acquisition `20250719115350`, target voxel size 9.366 µm and [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The input list records the original keys, object ETags, byte counts and SHA-256 digests. Credit the [PHerc. 841 dataset](https://scrollprize.org/data_browser/PHerc0841) and follow the [project citation guidance](https://scrollprize.org/data#how-to-cite).

The unchanged helper passed preflight, staging and verification with no optional flags. It changed only the repeated placeholder `output_tifxyz` in each metadata document. All nine staged coordinate TIFFs were separate files with bytes identical to their originals. The three distinct UUIDs agree with UUIDv5 of the survey’s namespace and the string `patch:` followed by the complete folder name, including `.tifxyz`.

| Segment | Grid rows × columns | Retained XYZ triples | Derived UUID |
|---|---:|---:|---|
| 20260220213127 | 211 × 238 | 36,829 | `8f6f1eef-fdf0-5bba-9b20-4f5230fd9783` |
| 20260220214732 | 232 × 236 | 37,027 | `be503b56-22d1-5c13-8196-d2722fd40250` |
| 20260221022814 | 188 × 245 | 34,875 | `58b05428-c9e5-5ee7-94d3-485c1981d77e` |

We then ran [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store) on the two sets of three local folders. Each used an empty scratch store, scale 1, the named target volume and one consistent namespace. **Villa imported one of three originals with two conflicts and all three staged copies with zero conflicts.** Both stores passed the SQLite integrity check and contained exactly the expected surface identities. The [result table](evidence/native-frame841.csv) concerns identity and ingestion. This experiment did not test links or fitting accuracy.

## Reproduce

From the source checkout, keep `frame841.py` beside `frame841.json` in `source/`. Use the project dependencies and requests for the initial download. The original and staged directories must be private, new paths with existing parents. The second command rechecks the local files offline.

```sh
python source/frame841.py ../originals841 --registry survey/registry --fetch
python source/frame841.py ../originals841 --registry survey/registry
NS=212d67e5-823b-5a4f-978e-c8d42180cc89
python stage_tifxyz.py ../originals841 --namespace "$NS" --check
python stage_tifxyz.py ../originals841 ../staged841 --namespace "$NS"
python stage_tifxyz.py ../originals841 ../staged841 --namespace "$NS" --verify
```

To reproduce the [native comparison](benchmark/native_frame841.py), place the pinned `vc_object_ingest` on PATH. Use a new CSV with an existing parent directory. The script validates the exact input inventories, runs both conditions in temporary stores, and checks UUIDs and exit codes before emitting the report.

```sh
python benchmark/native_frame841.py ../originals841 ../staged841 ../native-frame841.csv
```

The namespace above is the fixed survey control, derived from `uuid5(UUID("a5c3a13b-4d71-44f1-b964-458d78b2a834"), "PHerc0841")`. For a different dataset, use its own stable namespace.
