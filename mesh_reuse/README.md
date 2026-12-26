# Keep earlier surface IDs when a new batch overlaps

For the specific PHerc. 841 w00 workflow with one or two full-resolution grayscale channels, see the [separate owner check](../ink_owner/README.md). This general planner still refuses such maps.

Use this check when a fresh TIFXYZ batch includes grids already imported under another UUID convention. It writes **only the missing folders**, with a private map of retained owners, suppressed IDs, revisions, channels and proposed additions. No existing mesh, annotation or database is changed by the planner.

On the three [PHerc. 841 grids](../FRAME841.md), importing all three again after using Kwon-compatible IDs left **six surface objects for three distinct grids**. Removing the placeholder on fresh copies had the same result. The planner kept all three earlier owners and emitted no import folder. When only the first and last were present, it selected the middle grid alone and retained 37 synthetic mark samples on the first.

**Scope** — Use [Villa 54e1f07](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store), Linux CLI, schema 22, closed disposable copies, one nonempty surface-only project in a known level-zero frame. The [compatibility study](../compatibility/README.md) covers other versions and shows why both stable and prerelease imports can have unknown volume and coordinate scale. The reader here refuses missing frame information. It does not support schema 17, GUI projects, links, tags, edits, retired surfaces, external backing, partial history or mixed object kinds. The [PHerc. 139 recovery workflow](../recovery139/README.md) and its [marked experiment](../marked139/README.md) are separate.

## Native comparison

Each row uses the same closed starting state for four independent trials. The full batch and the copies with the placeholder deleted both assigned new IDs to earlier grids. Both imports succeeded. The manual trial omitted the known prior subset. The planner got its subset from checked exports and the earlier canonical stage. Both selective trials ended with exactly one owner per requested grid.

| Frame and prior owners | Full retry, owners / grids | Delete IDs, owners / grids | Manual owners | Planner kept + added | Earlier mark samples preserved |
|---|---:|---:|---:|---:|---:|
| PHerc. 841, all three | 6 / 3 | 6 / 3 | 3 | 3 + 0 | No channel |
| PHerc. 841, first and last | 5 / 3 | 5 / 3 | 3 | 2 + 1 | 37 |
| PHerc. 800, first of two | 3 / 2 | 3 / 2 | 2 | 1 + 1 | No channel |
| PHerc. 139, six of 37 | 43 / 37 | 43 / 37 | 37 | 6 + 31 | 108 |

[Aggregate CSV](../evidence/mesh-reuse.csv) · [Reproduce these tests](REPLAY.md) · [Operator commands](WORKFLOW.md)

The [trial code](demo.py) checks IDs and reads ordered point tiles on all four arms. The planner also recaptures every surface via native export and verifies the previous object records, revision IDs and payloads. All four completed selections reported zero remaining additions. The test uses public surface grids, a controlled subset, assigned identities and two synthetic mark arrays. The PHerc. 841 test reproduces the UUID and provenance rule of [Kwon’s helper](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py#L212-L236) with source parent `mesh`. The compatibility study runs the actual helper. [PR 3147](https://github.com/ScrollPrize/villa/pull/3147) describes a display workflow using w00. It does not establish adoption or a failure in that researcher’s project. No ink images were used.

A verified manual omission can give the same result. The added checks matter when several earlier identities, an initially marked surface or a misleadingly successful full retry make omission by UUID alone unreliable. This tests storage and ownership. No fit or physical connectivity improvement is implied.

## What can be matched

* The [capture step](capture.py) checks the full [closed-copy inventory](exact_coverage.py). It permits a single generation of direct, pending, version-1 surfaces, one new owner per commit. It requires the matching heads, receipts, journal, manifests, chunks and storage indexes. It then checks each native export against the stored point tiles and any allowed mark tiles. It never opens the supplied copy with a native writer.
* The [folder planner](plan.py) recomputes a full request from the originals and verifies the stage and capture against their independent digests. Every earlier title must match a unique requested folder stem. The identity must match the registered canonical UUID, an exact native full-folder derivation or an authenticated earlier canonical stage. A shared legacy key like `patch:output_tifxyz` cannot establish the earlier literal folder. Such a key is refused even if the title and XYZ agree.
* [Matching](match.py) requires a complete requested set containing all current owners. A prior canonical owner may replace an unused proposed ID derived from a placeholder. Two conflicting genuine canonical IDs stop the entire run. A canonical ID does not disclose a namespace. The approved request must contain at least one derived ID and the original namespace must be independently known. A changed namespace is not a repair technique.
* The check compares ordered float32 XYZ, all missing triples, shape, scale, coordinate frame and supported metadata. It checks native scale at float32 storage precision and also compares the decoded JSON scale numbers, so a change from `0.05` to `0.050000001` is rejected. Frame markers are checked after Unicode NFKC and case normalization. UUID derivation uses the **literal** folder name. The original spelling of an earlier path cannot be recovered from a display title.
* Requested folders are bare meshes with nonnegative XY, positive Z or complete `(-1,-1,-1)` gaps. The only optional channel is one previously registered, grid-aligned uint8 `mark.tif` imported with its owner. All samples must agree with an independent decoded digest and the original earlier stage. The demonstrations use synthetic marks. No mark is copied onto a new owner. Unknown channels, masks, unsupported metadata, unconfirmed edits and changed samples stop the workflow.
* In a separate refusal check, two copies of the [VOLUTA quality-channel case](../compatibility/README.md#a-genuine-quality-channel) had identical UUID and XYZ but different channel selections. This reader refused both because their additional source metadata falls outside its supported format. Those automated quality classes are unrelated to the synthetic marks in this table.

The tool cannot prove the data came from a trusted publisher, rule out translated copies with all identifying clues removed, establish that a different project still matches a snapshot, or validate an intentionally falsified capture. A cropped export listing cannot prove absence. Stop when the frame, owner, earlier channel or complete inventory is uncertain.

Credit [Vesuvius Challenge / EduceLab, ESRF and the PHerc. 139 contributors](../README.md#attribution-and-prior-work), [PHerc. 841](../FRAME841.md) and [PHerc. 800](../survey/README.md#source-credits). Adapted data and aggregate findings follow [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Original code is [MIT licensed](../LICENSE). OpenAI Codex and AI subagents developed and tested this tool. It has not received human technical review.

