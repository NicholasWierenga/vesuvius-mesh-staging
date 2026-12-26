# What happens if a later import uses a different namespace?

Keep a record of the original namespace and the UUIDs that reached the store. For these 37 PHerc. 139 meshes, deleting the placeholder on copies and supplying the original namespace produced the same 37 IDs as staging. Using the full folder name as the key did too. The difference appears when a later command omits or changes the namespace.

| Native input | Starting surfaces | Derivation argument | Result |
|---|---:|---|---|
| Deleted placeholder | 0 | Original namespace | 37 reference IDs |
| Deleted placeholder or folder key | 0 | Omitted | Zero surfaces, 37 problems per test |
| Already staged copies | 0 | Omitted | 37 reference IDs |
| Villa exports from the clean staged store | 0 | Omitted | 37 reference IDs |
| Folder key | 37 | Original namespace | 37 existing IDs reported, no new objects |
| Folder key | 37 | Deliberately changed | 37 added, **74 objects for 37 grids**, zero problems |
| The same already staged copies | 37 | Deliberately changed | 37 existing IDs reported, no new objects |

The repeated-import tests start from separate closed copies of the same fully staged store. The changed option is a controlled operator error. [Villa preserves canonical UUIDs](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/GeometryInput.cpp#L17-L27) already recorded in the input files. **Running staging again under a different namespace can generate different IDs.** Reusing an existing staged file and regenerating it are separate operations.

The [receipts](namespace-controls.csv) count active surface objects, distinct decoded XYZ grids, IDs matching the original convention (`canonical`), and records with native derivation metadata. The export test rebuilds a fresh store from 37 individually exported folders and verifies current IDs, frames, names, scale and XYZ bytes. This does not test history migration, annotations, approvals or relationships. A matching count alone would not detect the [partial-import problem](README.md).

Follow the [native replay setup](README.md#reproduce-in-a-private-directory) and run the following from the staging checkout. Use a new CSV path outside the inputs. No point collections or existing store are required.

```sh
python recovery-study/namespace_controls.py ../originals ../namespace-controls.csv
```

The program uses [the same fixture and payload assertions](replay.py). It changes one namespace deterministically to UUIDv5 of the original namespace and `controlled-namespace-change`. Each result is checked against all expected active surface IDs and stored XYZ tiles. The [staging credits and terms](../README.md#attribution-and-prior-work) apply. Aggregate data follow [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) and code is [MIT licensed](../LICENSE).
