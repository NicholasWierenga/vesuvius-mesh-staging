# Keep the w00 surface and its existing channels

**A narrow PHerc. 841 check for Villa 54e1f07.** Use it on closed, disposable, surface-only CLI copies when w00 already owns one or two full-size channels and the other two [mapped grids](../FRAME841.md) are absent. The planner verifies that starting state, writes two bare neighbor folders and checks a second closed copy after a trial import. It never imports into a supplied store or moves an existing map.

The [ordinary planner](../mesh_reuse/README.md) still refuses this case. This separate command requires the original helper output and independent evidence of the expected owner and channel bytes. The optional later-addition check also needs a matching copy from before the first channel edit.

[Run a disposable comparison](REPLAY.md) · [Check an isolated copy](WORKFLOW.md) · [Source paths and earlier work](PRIOR.md) · [Frame and version checks](VERSIONS.md)

## What happened on three public grids

The [native trials](../evidence/w00-owners.csv) used the original registered 211 × 238 w00 grid, the two other PHerc. 841 grids and **synthetic** single-plane grayscale patterns. The maps have the channel names and full-canvas dimensions used in the earlier workflow. No actual prediction, ink image, model, user annotation or existing project entered these tests.

| Trial on a separate clone | Final owners | Distinct grids | Earlier maps on the original owner |
|---|---:|---:|---|
| Retry all three conventionally staged folders | 4 | 3 | Still present. The new w00 alias has none. |
| Scripted omission of the known w00 folder | 3 | 3 | All samples and both revision IDs unchanged |
| Import the planner's two missing folders | 3 | 3 | All samples and both revision IDs unchanged |

One map contains 20,087,200 uint8 samples. A complete three-channel synthetic folder was also tested separately. Native ingestion preserved all three named arrays. Both registration and an attempted check against a two-map receipt refused it without issuing an import folder. For the two-map test, 40,174,400 decoded bytes matched before and after. The checker verifies the entire named array and all 1,254 ordered storage tiles per channel, including the final partial tile. It checks the native export under the same store, generation, owner and object version. It separately compares the object revision, geometry revision and earlier history rows.

**The careful manual script tied the planner.** The script names the two neighbors explicitly. The planner verifies that exactly one earlier owner is present and emits the complement of w00 in the pinned request. Both call the importer once and use the same post-import checks. No reduction in operator time, mistakes or effort versus that careful procedure has been demonstrated. The practical use is a repeatable preflight and refusal of unverified cases. This is a fixed three-grid workflow.

## How a restored map can conceal an earlier replacement

Kwon’s helper converts `Reader-V3` and `reader_v3` to the same key, `ink_reader_v3`. With `--check-name Reader-V3`, the planner refused an existing key and wrote no proposal. The [collision rehearsal](collision.py) deliberately bypassed that warning on a separate fresh clone. The helper replaced the existing channel, then wrote the original samples back. Both command invocations succeeded.

| State | Object version | Histogram matches | All pixels match | Both prior revision IDs match | Planner accepts |
|---|---:|---|---|---|---|
| First addition | 2 | Yes | Yes | Yes | Yes |
| Replaced through `Reader-V3` | 3 | Yes | No | No | No |
| Original pixel values restored | 4 | Yes | Yes | No | No |

[Measured comparison](../evidence/w00-collision.csv). The independent script checks the current object roster, frame, UUID, ordered XYZ and every exported pixel. The restored state passes those visible checks. Comparing the previously recorded revision IDs also catches the restoration. The planner rejects the extra committed edits even if the latest snapshot has a valid new file digest. It cannot recover an overwritten channel or detect an operation that left no committed change.

## Boundaries

* Exactly one earlier owner, either of the [two explicit identity profiles](PRIOR.md), in volume `20250821151531` at coordinate scale 1. The original folder convention matters. The tool checks the supplied identity and output evidence. It cannot discover the historical parent from a copied folder or UUID.
* The first profile imports one or two maps with the surface at version 1. The second starts with only bare w00 and allows one or two sequential additions of previously absent channels. It requires the bare snapshot from that lineage. A mixed history, replacement, other edit, hidden owner, link, tag, deleted object or extra surface stops the check. Already complete copies are ineligible as starting states.
* Allowed keys are `ink` or the supported lowercase `ink_*` form. Every plane must be 4,220 rows × 4,760 columns, grayscale uint8, with distinct independently recorded digests. The verifier checks names, file bytes, grid, scale, ordered pixels and exact array coverage. It does not infer spatial alignment, correct orientation of predictions on papyrus or model provenance. Unsupported shapes, masks and third maps are refused. **Keep the entire original set intact.** The published three-map folder round trip is outside this scope.
* Use the exact CLI source and a native Linux filesystem. No GUI, schema-17 migration, stable-build support or real-project safety claim follows. A channel added later cannot establish a missing coordinate frame. See [the two-version checks](VERSIONS.md).

The [data and software credits](PRIOR.md#credits) apply. Aggregate tables follow [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Original code uses the [MIT license](../LICENSE). OpenAI Codex and AI subagents developed and tested this experiment. It has not received human technical review.

