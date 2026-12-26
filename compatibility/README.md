# Which Villa import will keep my surface and channel?

**Check the destination first.** Reusing one UUID convention consistently matters more than which one you choose for a fresh project. With three real PHerc. 841 grids, two working import methods used different IDs. Running one after the other added three duplicates without reporting an error on either tested build.

If you already imported part of a batch, the [overlap planner](../mesh_reuse/README.md) checks earlier owners and prepares only missing folders on supported copies from the prerelease build. It requires a known coordinate frame and independent evidence of the prior IDs. The stable release and VOLUTA quality channel are outside that planner’s scope.

These are Linux command-line tests built from Villa’s [4 November stable source](https://github.com/ScrollPrize/villa/tree/f7756c758c450880389ca0e48acc0d3a95b43099/vc_object_store) and [25 December prerelease source](https://github.com/ScrollPrize/villa/tree/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store), both in 2026. The release labels can move. We tested those exact revisions, without operating VC3D or a researcher’s project.

## PHerc. 841

The three [original folders](../FRAME841.md) all say `output_tifxyz`. They include w00, segment `20260220213127` on the 9.366 µm reconstruction. In [Villa PR 3147](https://github.com/ScrollPrize/villa/pull/3147), Hyojun Kwon reports giving an imported copy of w00 its own UUID and testing two ink maps. We used the public XYZ files. **The two ink maps and the panel change were outside this test.**

| Input or action | Stable f7756c7, schema 17 | Prerelease 54e1f07, schema 22 |
|---|---:|---:|
| Original w00, no flags | 0/1 | 0/1 |
| Three originals, no flags | 0/3 | 0/3 |
| Originals with namespace and volume flags | Flags unavailable | 1/3 |
| Delete the placeholder on copies, then use those flags | Flags unavailable | 3/3 |
| Staged canonical UUIDs, no flags | 3/3 | 3/3 |
| Kwon’s folder helper, no flags | 3/3 | 3/3 |
| Staged copies after the helper | 6 objects, 3 distinct grids | 6 objects, 3 distinct grids |

Here “no flags” means no identity or frame flags. See [all 28 cases](841.csv). On the newer build, the raw w00 succeeds alone with derivation enabled. In a batch, the [shared metadata key takes precedence](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/SurfaceInput.cpp#L81-L91) and the remaining two conflict. The replay supplies w00 first explicitly. Other orders may retain another object.

### Verify the coordinate frame separately

Both command-line builds stored the conventionally staged meshes with **unknown volume and scale** when no frame was supplied. A successful UUID check cannot establish registration.

* **f7756c7** has no [namespace or volume arguments](https://github.com/ScrollPrize/villa/blob/f7756c758c450880389ca0e48acc0d3a95b43099/vc_object_store/apps/vc_object_ingest.cpp#L18-L44). For these registered meshes the replay makes a further disposable copy and adds `"coordinates": {"volume_uuid": "20250821151531", "scale_factor": 1}` at the top level of its `meta.json`. All three re-export with that frame. The [stable GUI source](https://github.com/ScrollPrize/villa/blob/f7756c758c450880389ca0e48acc0d3a95b43099/volume-cartographer/apps/VC3D/MenuActionController.cpp#L2423-L2448) also offers binding to the active volume and asks for a scale.
* **54e1f07** accepts `--volume-uuid 20250821151531 --scale-factor 1`. Its [namespace option](https://github.com/ScrollPrize/villa/commit/3fbb3bbadb) can derive identities for legacy files. Keep one namespace per dataset. Canonical staged IDs do not require derivation.

Use those numbers only for these level-zero PHerc. 841 grids. Binding metadata leaves all vertex coordinates unchanged. If another reconstruction is active, stop and check registration. Keep the verified staging directory separate from any further metadata copies.

## A genuine quality channel

Andreas Hadjinicolaou’s [VOLUTA PHerc. 139 turn 025](https://github.com/AndreasHad04/pherc139-unrolled/tree/5a50e3dfe3fd573639f54eb86853d7fea7a5db87/turns/PHerc0139_t025) carries a 1,249 × 418 uint8 quality map. The classes describe reading support, holes, stretching and uncertain turn numbers. It is a different grid from the numbered w025 segment used in the [synthetic retry experiment](../recovery-study/README.md).

On both versions, Kwon’s helper produced the same surface UUID whether or not `mark` was requested. Including it in the channel map preserved every decoded sample. An empty channel map intentionally omitted the file. On 54e1f07 direct import with namespace and frame arguments preserved it too. [All eleven cases](mark.csv) use PHerc. 139 volume `20250728140407` for explicit binding.

**Before switching workflows**, compare the owner UUID, ordered XYZ, volume, coordinate scale, channel names, shape, type and decoded samples. If two IDs refer to the same grid, or a required channel is absent, keep the existing project intact. Check the [existing-object workflow](../OPERATIONS.md) before taking further action. These tests do not establish history or relationship continuity.

## Replay offline

Use [the project dependencies](../requirements.txt) and trusted matching `vc_object_ingest` and `vc_object_export` tools on PATH. Use a native Linux temporary directory for atomic exports, including under WSL. Prepare the three [PHerc. 841 sources](../FRAME841.md#reproduce) and the exact VOLUTA turn directory above. Keep all five files, including `mark.tif`. Also supply the [pinned segment_ink.py](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py) from a trusted local checkout.

Run from the staging repository. Use fresh report paths for each version. Change PATH to the other tool pair and set `REV=54e1f07` for the second pass.

```sh
REV=f7756c7
HELPER=../vesuvius-challenge/tools/segment_ink.py
python compatibility/replay.py 841 ../originals841 ../"$REV"-841.csv --version "$REV" --helper "$HELPER"
python compatibility/replay.py mark ../pherc139-unrolled/turns/PHerc0139_t025 ../"$REV"-mark.csv --version "$REV" --helper "$HELPER"
```

The [replay](replay.py) checks the helper’s SHA-256 after normalizing CRLF to LF, loads the verified module and calls its [folder writer](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py#L212-L236). The 841 input parent is named `mesh`, which affects the helper's ID. The test runs no inference. It checks tool options and schema, but the caller must supply the named builds. All database writes are confined to new disposable stores. The CSV is the only persistent output.

In the tables, `bound` counts records with the expected volume and scale in both the store and export. `exact_exports` counts matching XYZ arrays, and `exact_marks` counts byte-identical decoded quality arrays. Zero marks can mean no surface or no channel. Check `surfaces` alongside it.

Credit Vesuvius Challenge / EduceLab, ESRF, Biblioteca Nazionale di Napoli, the [841](https://scrollprize.org/data_browser/PHerc0841) and [139](https://scrollprize.org/data_browser/PHerc0139) contributors, and [VOLUTA](https://github.com/AndreasHad04/pherc139-unrolled/blob/5a50e3dfe3fd573639f54eb86853d7fea7a5db87/LICENSE). Source data and these aggregate tables follow [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The original replay uses [MIT](../LICENSE). [Kwon’s helper](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/LICENSE) and [Villa](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/LICENSE) are external MIT-licensed tools.
