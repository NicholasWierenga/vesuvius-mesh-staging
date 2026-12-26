# Surface identity controls

Run from the checkout after staging the 37 original PHerc. 139 folders. Supply a new CSV path outside both trees.

```sh
python benchmark/identity_controls.py ../originals ../staged ../identity-controls.csv
```

The [aggregate table](evidence/identity-controls.csv) counts predicted unique IDs and per-folder matches with the staged IDs. Removing the placeholder from a metadata copy or replacing it with the full directory name, including `.tifxyz`, matches all 37. Renaming folders alone still gives one ID. Giving each original its own namespace, `uuid5(dataset_namespace, folder.name)`, also yields 37 IDs but none matches the staged convention.

[Villa’s surface importer](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/SurfaceInput.cpp#L81-L91) takes the nonempty metadata key before the folder name. [UUID derivation](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/formats/GeometryInput.cpp#L17-L27) keeps canonical IDs. Otherwise it applies UUIDv5 with the supplied namespace and `patch:` prefix. [Villa recommends one namespace per dataset](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/docs/ingestion.md#L104-L127).

The script pins the original metadata hashes and checks the staged records and copies against the declared namespace. It simulates alternative keys in memory. It performs no geometry checks or native import. Identical predicted IDs do not imply identical provenance fields. Keep the staging manifest for the original identities and file digests.

## Separate batches and marks

The 37 pinned folders have no mark files. We put **synthetic** `mark.tif` sidecars into private copies and staged 18 and 19 surfaces independently, passing the first manifest through `--prior`. We then exchanged the batch order. Both orders preserved all 37 full-batch UUIDs and all 37 synthetic mark files byte-for-byte. Removing only the added file digests from the combined records gave the original full-batch manifest digest. A separate renamed, rotated copy passed on its own and was rejected against the earlier manifest in both orders.

These are file-preservation tests. They say nothing about how a particular application displays marks or handles an existing store. To recreate the [two rows](evidence/split-batches.csv), supply the 37 originals, the staged reference batch with the documented namespace, and a new CSV outside the inputs.

```sh
python benchmark/split_batches.py ../originals ../staged ../split-batches.csv
```
