"""Register independent w00 source evidence before testing a disposable import.

No database argument. Use only the two documented, literal helper layouts.
Supply each earlier decoded hash separately, in original publication order.
"""
from argparse import ArgumentParser
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import stage_tifxyz as stage
from mesh_reuse.common import hashes, independent, pin, require, write_new
from . import channel_checks as cc
from .ink_history import OWNER, W00_OWNER, check_expected

ROUTES = {OWNER:("mesh", cc.SOURCE), W00_OWNER:("PHerc0841_w00", "20260220213127-w00")}


def check_receipt(receipt):
    fields = {"version","owner","parent","source","volume","channel_order","channels","files"}
    require(type(receipt) is dict and set(receipt) == fields
            and type(receipt["version"]) is int and receipt["version"] == 1,
            "expected the complete channel receipt")
    uid = receipt["owner"]
    require(type(uid) is str and uid in ROUTES and (receipt["parent"], receipt["source"]) == ROUTES[uid]
            and receipt["volume"] == cc.VOLUME, "unknown w00 identity, parent or volume")
    order, channels, files = (receipt[k] for k in ("channel_order","channels","files"))
    require(type(order) is list and 1 <= len(order) <= 2 and all(type(k) is str for k in order)
            and type(channels) is dict and len(order) == len(channels) and set(order) == set(channels),
            "missing, duplicate or unexpected channel")
    pins = {}
    for name in order:
        desc = channels[name]
        require(type(desc) is dict and set(desc) == {"shape","dtype","sha256"}
                and desc["dtype"] == "|u1" and desc["shape"] == list(cc.SHAPE)
                and all(type(i) is int for i in desc["shape"]), "expected a 4220 by 4760 uint8 plane")
        pins[name] = pin(desc["sha256"])
    check_expected({uid:pins})
    require(len(set(pins.values())) == len(pins), "each registered channel needs distinct samples")
    required = set(cc.XYZ_SHA256) | {"meta.json"} | {n+".tif" for n in pins}
    require(type(files) is dict and set(files) == required
            and all(files[k] == v for k,v in cc.XYZ_SHA256.items()), "wrong source files or w00 XYZ")
    require(len({pin(v) for v in files.values()}) == len(files), "duplicate earlier file digest")
    return {uid:pins}


def validate(earlier, receipt):
    approved = check_receipt(receipt)
    root = stage.checked_path(earlier)
    uid = receipt["owner"]
    require(root.name in cc.OWNERS[uid][0], "wrong helper output folder")
    require(hashes(root) == receipt["files"], "earlier file roster or bytes changed")
    meta = cc._meta(root, uid, False)
    require(meta["scale"] == [0.05,0.05], "wrong w00 scale")
    for key, digest in approved[uid].items():
        a = cc._plane(root/(key+".tif"), cc.SHAPE, "|u1")
        require(stage.sha(a.tobytes()) == digest, "changed or exchanged channel "+key)
    return approved


def create(earlier, owner, declarations):
    require(owner in ROUTES, "expected an explicit registered w00 UUID")
    parent, source = ROUTES[owner]
    names, wanted = [], {}
    for item in declarations:
        name, sep, digest = item.partition("=")
        require(sep and name not in wanted, "use a unique NAME=DECODED_SHA256 for each channel")
        names.append(name)
        wanted[name] = dict(dtype="|u1", shape=list(cc.SHAPE), sha256=pin(digest))
    data = dict(version=1, owner=owner, parent=parent, source=source, volume=cc.VOLUME,
                channel_order=names, channels=wanted, files=hashes(stage.checked_path(earlier)))
    validate(earlier, data)
    return data


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("earlier", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--owner", required=True)
    p.add_argument("--channel", action="append", required=True, help="exact NAME=DECODED_SHA256")
    a = p.parse_args()
    try:
        root, out = stage.checked_path(a.earlier), stage.checked_path(a.out, new=True)
        independent(root, out)
        require(out.suffix == ".json", "use a new private JSON path")
        raw = stage.manifest_bytes(create(root, a.owner, a.channel))
        with TemporaryDirectory(dir=out.parent, prefix=".w00-") as tmp:
            prepared = Path(tmp)/"channels.json"
            write_new(prepared, raw)
            os.link(prepared, out)
        print(stage.sha(raw))
    except (ValueError, KeyError, TypeError, OSError, IndexError, RuntimeError) as e:
        p.exit(1, f"Registration refused. {e}\n")


if __name__ == "__main__":
    main()

