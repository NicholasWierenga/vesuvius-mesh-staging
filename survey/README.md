# Beyond PHerc. 139

## Metadata from eight other scrolls

The [public index](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/metadata.json) reviewed on 26 December 2026 had SHA-256 `0a354596fb522753a1099151794b5b86b0090317c6813d78ebc1846549238876` after decompression. We selected eight ESRF collections with registered segment surfaces, omitted superseded entries and checked all 189 eligible directory records in that selection. This is a targeted snapshot. It cannot establish the prevalence in curated fitting patches or the full corpus.

| Population | Directories | Scroll and frame groups | Excess identifiers |
|---|---:|---:|---:|
| Mapped surfaces in every target frame | 90 | 11 | 78 |
| Mapped once per segment in its original frame | 49 | 8 | 41 |

For each scroll and target volume, subtract the number of distinct predicted object identities from the number of mapped directories. Sum these differences within the stated population. The second row is a subset of the first. **These are predicted conflicts from metadata, not native failure counts.** All seven multi-segment target groups contained a repeated ID. Of 90 mapped roots, 84 used `output_tifxyz` and six used `out`. There were no collisions within corresponding groups of 36 original or 14 flattened directories. The 49 normalized roots each shared a metadata digest and XYZ object-size and ETag signature with a mapped representation of the same segment. One pair was confirmed by reading all coordinates. The other 48 are inferred aliases.

[Per-scroll totals](registry/scrolls.csv) · [Frame counts](registry/incidence.csv) · [Predicted identifiers](registry/roots.csv) · [Listing signatures](registry/signatures.csv) · [Selected geometry hashes](registry/controls.csv)

## Two-mesh native tests

The [seven recorded trials](../evidence/native-pairs.csv) used new local stores with [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99). We chose small same-frame examples deliberately, then verified each store’s integrity, surface count and UUID set. No other geometry, links or fits entered these tests.

| Input and volume | Original | Staged |
|---|---:|---:|
| PHerc. 800, 20250521135224, `output_tifxyz` | 1 of 2, exit 1 | 2 of 2, exit 0 |
| PHerc. 814, 20260521123630, `out` | 1 of 2, exit 1 | 2 of 2, exit 0 |

The 814 pair required `--placeholder out`. One mesh has 317 finite negative x coordinates within its published bounds. After verifying the frame, we passed `--allow-negative-xy`. Those vertices satisfy [Villa’s positive-z validity rule](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/include/vc_object_store/geometry/Geometry.hpp#L87-L92). The survey’s stricter nonnegative-XY occupancy count is 38,735 for that mesh, while the full duplicate check retains 39,052 triples.

The normalized and mapped copies of one 800 segment have identical XYZ bytes. The original import gave one surface and a collision. A deliberately naive override using both folder names gave **two stored objects for one grid**. The staging tool refused that pair. A final control on the two distinct 800 meshes seeded one synthetic canonical UUID in a disposable copy. Its metadata remained byte-identical and the resulting two objects loaded with the expected identities.

## Reproduction

Run from the staging checkout. The first command checks the five frozen CSVs offline. The second and third make optional public requests and write into a new private folder. Omit `--roots` to require the exact historical index digest. The metadata comparison needs no Villa binary.

```sh
python survey/controls.py survey/registry --recount
python survey/incidence.py ../census --roots survey/registry/roots.csv
python survey/controls.py ../census
```

For the small [local controls](native_pairs.py), use an empty working path and keep the generated inputs and disposable databases private. The first command fetches only the selected files at pinned hashes, including a normalized copy. The second needs the compiled `vc_object_ingest` on PATH. It runs the deliberately invalid controls in fresh scratch databases. Never use those copies to update a real project.

```sh
python survey/native_pairs.py ../pair-check --fetch
python survey/native_pairs.py ../pair-check --native
```

## Source credits

Vesuvius Challenge / EduceLab, Giorgio Angelotti and coauthors, *CT Scans of Herculaneum Papyri*, using ESRF data. See the [official citation instructions](https://scrollprize.org/data#how-to-cite) and the official records for [211](https://scrollprize.org/data_browser/PHerc0211), [306B](https://scrollprize.org/data_browser/PHerc0306B), [343](https://scrollprize.org/data_browser/PHerc0343), [800](https://scrollprize.org/data_browser/PHerc0800), [814](https://scrollprize.org/data_browser/PHerc0814), [841](https://scrollprize.org/data_browser/PHerc0841), [1447](https://scrollprize.org/data_browser/PHerc1447) and [MAN 5](https://scrollprize.org/data_browser/PHercMAN5). The tables adapt public metadata, object listings and selected coordinate measurements under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). No raw TIFFs or metadata documents are included.
