# Identity and sidecars in an existing project

**Check the project's current and retired surface UUIDs before preparing any new import.** If the same material already exists, changing its ID or re-importing the folder may split its history. Check the source segment, scale, target reconstruction, grid and active revision. Reconcile conflicting records or a partial import before proposing new objects.

## New additions

1. Verify the earlier source and staging trees separately. A `--prior` file is a trusted inventory. It does not reopen the earlier folders, validate their current contents or query Villa.
2. Stage new folders with the same namespace and every relevant `--prior` inventory. Verify the staged output. Check the orientation, shape and data type of any sidecars against the receiving tool's requirements.
3. Check the resulting UUIDs and channel content on an isolated project copy. Confirm every intended surface, including those imported before an error. The [upstream importer](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/ingestion.md#L44-L52) can leave partial results.

A test with 20 and 17 of the PHerc. 139 meshes and synthetic mark TIFFs found that changing an earlier mark broke that batch's verification. The later batch still passed with its prior manifest. An intentionally misaligned 3 × 2 mark also staged and verified. Matching digests demonstrate file preservation only.

## Updating an existing mark

Use the existing object's verified UUID and the [surface-channel editing workflow](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/editing.md#L65-L88). Review the expected revision, grid and relationships before an edit. Check the resulting revision and channel in Villa. The authoritative record may have changed since the last folder export. The staging command never opens the project's store.

## Limits of duplicate detection

The [file checks](evidence/alias-controls.csv) use the two real 800 and 814 pairs plus **synthetic** orientation, mark, nested provenance, UUID and frame changes. Reversed, repadded and rotated copies were refused. Two copies with different canonical IDs but the same XYZ samples were refused too. Repeated source-segment and contradictory target-volume hints caught synthetic coordinate shifts. **A translated copy with both clues removed passed as a different surface.** Staging cannot establish that two surfaces cover different material. Keep prior inventories and check registration provenance.

For a private replay, follow the [pair preparation instructions](survey/README.md#reproduction) through the `--fetch` step. Run the following command before or after the native import test. The comparison uses temporary folders and needs no native binaries.

```sh
python benchmark/alias_controls.py stage_tifxyz.py ../pair-check ../alias-controls.csv
```

Originals in these controls contained no marks. The accepted marked fixtures kept four synthetic mark TIFFs and four nested provenance records. Each one-byte change in a tested mark failed verification. These are file checks on [CC BY-NC 4.0 inputs](survey/README.md#source-credits), separate from the [native tests](NATIVE.md).
