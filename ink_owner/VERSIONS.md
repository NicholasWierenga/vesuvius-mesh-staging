# Adding a channel does not bind an existing surface

**Check the stored volume and scale before adding channels.** A successful channel edit can leave both fields unknown.

We tested two Linux command-line builds on separate disposable stores using the public [PHerc. 841](https://scrollprize.org/data_browser/PHerc0841) w00 grid and synthetic uint8 images. The intended volume was `20250821151531` at scale 1. Each of the first two tests started from a fresh copy of a surface imported without a coordinate frame.

| Test | [f7756c7, schema 17](https://github.com/ScrollPrize/villa/blob/f7756c758c450880389ca0e48acc0d3a95b43099/vc_object_store/apps/vc_object_ingest.cpp#L18-L74) | [54e1f07, schema 22](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/apps/vc_object_ingest.cpp#L76-L122) |
|---|---|---|
| Add one channel with `--surface-channel UUID NAME TIFF` | Channel saved, frame unknown | Channel saved, frame unknown |
| Also pass `--volume-uuid 20250821151531 --scale-factor 1` during that edit | Exit 1, unknown volume flag, no channel added | Exit 0, channel saved, frame still unknown |
| Bind at initial `--surface` import | [Top-level coordinates](https://github.com/ScrollPrize/villa/blob/f7756c758c450880389ca0e48acc0d3a95b43099/vc_object_store/src/geometry/GeometryIngestBatch.cpp#L11-L19) in the input copy’s `meta.json` | Both volume and scale flags on initial import |

For the last row we imported a fresh three-channel folder. Both builds recorded the intended frame. The older build used `"coordinates": {"volume_uuid": "20250821151531", "scale_factor": 1}`. We checked stored metadata and decoded exported XYZ and channel samples. In the newer CLI the coordinate context reaches the source importer. The [channel edit](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/src/geometry/GeometryIngest.cpp#L402-L408) updates the existing geometry separately.

## Selecting an earlier export

With `vc_object_export --db DB --uuid SURFACE --output NEW_PATH`, the default is the current object. For historical checks we used [`--revision OBJECT_REVISION_UUID`](https://github.com/ScrollPrize/villa/blob/f7756c758c450880389ca0e48acc0d3a95b43099/vc_object_store/apps/vc_object_export.cpp#L15-L38) on schema 17 and [`--store STORE_UUID --generation GENERATION --version N`](https://github.com/ScrollPrize/villa/blob/54e1f07ad8097953035351f4b1db834ee1d59c99/vc_object_store/apps/vc_object_export.cpp#L18-L53) on schema 22. The geometry revision printed after a channel edit cannot substitute for either selector.

These checks cover the pinned CLIs only. They establish no schema-17 planner support, store migration, GUI behavior or spatial alignment of an ink prediction.
