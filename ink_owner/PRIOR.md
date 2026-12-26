# Which w00 surface does this replay use?

The replay uses the public PHerc. 841 w00 grid from scan `20250821151531` with **synthetic grayscale patterns**. It runs Hyojun Kwon’s [pinned segment_ink helper](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py#L287-L325) with existing TIFF inputs. No checkpoint, published ink map or screenshot is used.

## Two identities for the same grid

For `output_tifxyz`, [Kwon’s UUID rule](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/segment_ink.py#L212-L236) depends on the parent and folder names. The replay uses these literal input paths.

| Route | Input path suffix | Derived UUID |
|---|---|---|
| Catalog | `mesh/20260220213127-on-20250821151531-9.366um.tifxyz` | `f60c5fdf-4d87-5df2-ab3f-7f71b40ce342` |
| Roundtrip | `PHerc0841_w00/20260220213127-w00` | `31d4619f-0769-54cd-bd5d-712dc055b195` |

The [placement test](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/runs/ink_sdk_channel/placement_test.py#L21) documents the second path. Its derived UUID agrees with the [folder report](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/runs/segment_ink/v2_store_folder_roundtrip.json) and [store-target report](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/runs/segment_ink/v2_store_target_roundtrip.json). Neither report records the original invocation or establishes which object appeared in the GUI.

## What the channel names mean

[Villa PR #3147](https://github.com/ScrollPrize/villa/pull/3147) shows `ink_ink9um_s43` and `ink_reader_v3`. The two-channel replay uses these keys and full-canvas dimensions of 4,220 rows by 4,760 columns, 20 pixels per grid step. The earlier folder report also included `ink_ink9um_s43_reverse.tif`. This three-map state is outside the planner's two-map limit. Keep all channels intact. The one-channel replay uses the store-target example’s `ink_reader_v3` key.

The check covers stored identity, revisions and decoded bytes. The additive replay retains a separate source folder and a pre-edit snapshot for verification. A store-only invocation does not create those records automatically. The [panel code](https://github.com/khj1222/villa/blob/2169120adc6341a0e17b2c0c4bc56c9e485eaebd/volume-cartographer/apps/VC3D/overlays/InkDetectionOverlayController.cpp#L379-L398) scales the image over the grid. Equal dimensions alone cannot prove alignment. This replay does not test the GUI, model provenance, ink accuracy or adoption.

The [earlier panel recheck](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/runs/vc3d_ink_channel/store_recheck.sh#L18-L38) uses local copies called `seg` and `surf` and no explicit initial frame flags. This check requires one of the literal helper titles above and a proven volume and coordinate scale at initial ingestion. It deliberately does not accept an unregistered earlier store. Neither the public hash prefixes nor matching dimensions can supply the missing evidence.

Kwon's [SDK channel utility](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/tools/ink_sdk_channel.py#L140-L215) already addresses mesh receipts, crop placement, flips and pooling. This tool checks storage identity only. It does not expand, align or crop predictions.

## Credits

Hyojun Kwon’s [software license](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/LICENSE) is MIT, © 2026 Hyojun Kwon. See his [workflow and credits](https://github.com/khj1222/vesuvius-challenge/blob/a82f795d05faa2b1ee514383486d91333851ab89/docs/37_ink_maps_as_vc3d_channels.md#credits). The [PHerc. 841 dataset](https://scrollprize.org/data_browser/PHerc0841) is available under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Credit Giorgio Angelotti et al., [Vesuvius Challenge – CT Scans of Herculaneum Papyri](https://scrollprize.org/data#how-to-cite).
