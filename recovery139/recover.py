"""Stage only missing PHerc. 139 grids, using a trusted inventory of a closed copy.

This module never opens a store for writing and never runs an importer or linker.
The inventory digest must be the receipt from an independent native capture.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import tempfile
import uuid

import stage_tifxyz as stage
from source.fetch_meshes139 import read_manifest
from .surface_match import classify, local_signature
from . import verify


VOLUME = "20250728140407"
FRAME = {"volume_uuid": VOLUME, "scale_factor": 1}
LEGACY = "patch:output_tifxyz"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def check_hash(text):
    require(isinstance(text, str) and re.fullmatch(r"[a-f0-9]{64}", text),
            "expected a lowercase SHA-256 digest")
    return text


def dataset(staged, namespace):
    """Bind each staged document to its original publication, including metadata."""
    ns = stage.checked_uuid(namespace)
    expected = read_manifest()
    path = staged / stage.MANIFEST
    stage.check_kind(path, directory=False)
    raw = path.read_bytes()
    manifest = stage.parse(raw)
    require(manifest.get("schema_version") == 1 and manifest["namespace"] == namespace,
            "stage namespace or version differs")
    names = [row["folder"] for row in manifest["surfaces"]]
    require(names == sorted(expected), "expected all 37 pinned folders in order")
    stage.check_prior([], manifest)
    stage.check_tree(staged, manifest)
    result = {}
    for row in manifest["surfaces"]:
        name = row["folder"]
        files = expected[name]
        src = staged / name
        require(set(row["files"]) == set(files), "unsupported auxiliary files in "+name)
        wanted = str(uuid.uuid5(ns, "patch:" + name))
        require(row["uuid"] == wanted and row["source_uuid"] == "output_tifxyz"
                and row["action"] == "derived", "unexpected staged identity: "+name)
        for axis in "xyz":
            key = axis+".tif"
            require(row["files"][key] == files[key]["sha256"], "changed source grid: "+name)
        metadata = (src/"meta.json").read_bytes()
        require(stage.parse(metadata)["uuid"] == wanted, "changed metadata UUID: "+name)
        original = metadata.replace(wanted.encode("ascii"), b"output_tifxyz", 1)
        require(stage.sha(original) == files["meta.json"]["sha256"] == row["original_meta_sha256"],
                "metadata differs beyond the expected placeholder: "+name)
        sig = local_signature(src)
        require(sig["geometry_sha256"] == row["geometry_sha256"] and
                sig["shape_yx"] == row["shape_yx"] and not sig["channels"], "grid inventory differs")
        _, shape, count = stage.geometry(stage.entries(src, surfaces=False))
        require(row["shape_yx"] == shape and row["xyz_count"] == count, "stage count differs")
        result[name] = {"uuid": wanted, "signature": sig, "coordinates": FRAME.copy()}
    return result, manifest, stage.sha(raw)


def check_surface(obj, folder, ns, legacy):
    uid = obj["uuid"]
    record = obj["record"]
    require(record["name"] == Path(folder).stem, "surface name disagrees with payload")
    require(record.get("storage_kind") == "sqlite" and record.get("storage_ref")
            and record["storage_ref"] == obj["geometry_revision"],
            "missing or incorrect stored geometry revision")
    coordinates = obj["coordinates"]
    require(coordinates == record["meta"].get("coordinates") and
            coordinates.get("volume_uuid") == VOLUME and
            type(coordinates.get("scale_factor")) in (float, int) and coordinates["scale_factor"] == 1,
            "wrong or unobservable volume/scale")
    source = obj["source"]
    require(record["meta"].get("source", {}) == source, "inconsistent source evidence")
    provenance = source.get("uuid_derivation")
    if uid == legacy:
        require(provenance == {"namespace": str(ns), "name": LEGACY},
                "cannot establish the legacy UUID derivation")
    else:
        require(provenance is None, "expected the staged canonical identity")
    sig = obj["signature"]
    require(set(obj["arrays"]) == {"points"} and sig["channels"] == {},
            "unexpected mask, mark or other auxiliary payload")
    actual = obj["arrays"]["points"]
    h, w = sig["shape_yx"]
    require(actual["sha256"] == sig["ordered_xyz_sha256"] and actual["dtype"] == "<f4"
            and actual["shape"] == [h,w,3] and actual["byte_length"] == h*w*12,
            "stored point-array receipt mismatch")


def select(inventory, desired, namespace):
    """Return a complete partition. There is no fallback to name-only matching."""
    ns = stage.checked_uuid(namespace)
    legacy = str(uuid.uuid5(ns, LEGACY))
    require(len(desired) == 37, "require the full 37-surface set")
    keys = {legacy}
    signatures = {}
    for folder, spec in desired.items():
        uid = str(uuid.uuid5(ns, "patch:"+folder))
        require(spec["uuid"] == uid and uid not in keys and spec["coordinates"] == FRAME,
                "wrong desired UUID or volume")
        keys.add(uid)
        signatures[folder] = spec["signature"]
    require(len({s["geometry_sha256"] for s in signatures.values()}) == len(signatures),
            "duplicate target geometry")
    require(type(inventory["schema_version"]) is int and inventory["schema_version"] == 1,
            "unknown inventory format")
    reserved = inventory["reserved"]
    require(set(reserved) == keys, "incomplete namespace or tombstone coverage")
    found, seen, live = {}, set(), set()
    for obj in inventory["objects"]:
        uid = str(stage.checked_uuid(obj["uuid"]))
        record = obj["record"]
        require(uid not in seen and record["uuid"] == uid and record["kind"] == obj["kind"],
                "duplicate object or inconsistent identity")
        seen.add(uid)
        if obj["kind"] != "surface":
            require(uid not in keys, "reserved surface UUID belongs to a different kind")
            continue
        require(uid in keys, "unknown surface identity, cannot exclude an alias")
        require(obj["retired"] is False and record["retired"] is False,
                "retired surface requires project review")
        match = classify(obj["signature"], signatures)
        require(match["status"] == "exact", "surface payload is "+match["status"]+": "+uid)
        folder, = match["matches"]
        require(uid in (legacy, desired[folder]["uuid"]), "payload conflicts with stored identity")
        require(folder not in found, "one surface already has two stored identities: "+folder)
        check_surface(obj, folder, ns, legacy)
        found[folder] = uid
        live.add(uid)
    for uid, revision in reserved.items():
        if uid not in live:
            require(revision is None, "unlisted or deleted object occupies "+uid)
        else:
            require(isinstance(revision, dict) and revision.get("deleted") is False
                    and revision.get("object_uuid", revision.get("uuid")) == uid,
                    "missing, conflicting or deleted current revision")
    for edge in inventory["relationships"]:
        require(edge["a"] in seen and edge["b"] in seen, "unresolved relationship endpoint")
    retained = [dict(folder=name, uuid=found[name], staged_uuid=desired[name]["uuid"])
                for name in sorted(found)]
    additions = [dict(folder=name, **desired[name]) for name in sorted(desired) if name not in found]
    return retained, additions


def check_snapshot(path, expected):
    stage.check_kind(path, directory=False)
    require(path.stat().st_nlink == 1, "use an independent closed snapshot")
    for ext in ("-shm", "-wal", "-journal", "-owner"):
        require(not os.path.lexists(str(path)+ext), "database sidecar present, close and recapture")
    require(stage.file_hash(path) == check_hash(expected), "snapshot has changed since capture")


def check_result(root, plan, data, index):
    required = {"plan.json"}
    if plan["additions"]:
        required.add("missing")
    require({f.name for f in root.iterdir()} == required, "unexpected recovery tree")
    stage.check_kind(root/"plan.json", directory=False)
    require((root/"plan.json").read_bytes() == data, "recovery plan changed")
    if plan["additions"]:
        folder = root/"missing"
        stage.check_kind(folder, directory=True)
        members = stage.entries(folder, surfaces=True)
        require(set(members) == {r["folder"] for r in plan["additions"]}, "missing-set conflict")
        for name, mesh in members.items():
            files = stage.entries(mesh, surfaces=False)
            require(all(f.stat().st_nlink == 1 for f in files.values()), "linked output file")
            require({k:stage.file_hash(f) for k,f in files.items()} == index[name]["files"],
                    "missing copy changed: "+name)


def regular(path):
    path = stage.checked_path(path.parent)/path.name
    stage.check_kind(path, directory=False)
    return path


def recover(a):
    src = stage.checked_path(a.stage)
    dest = stage.checked_path(a.output, new=not a.verify_ready)
    require(not dest.is_relative_to(src) and not src.is_relative_to(dest), "use separate directories")
    receipt, snapshot = regular(a.inventory), regular(a.snapshot)
    require(not receipt.is_relative_to(dest) and not snapshot.is_relative_to(dest), "overlapping inputs")
    require(all(str(dest).casefold() != (str(snapshot)+suffix).casefold()
                for suffix in ("-shm","-wal","-journal","-owner")), "reserved database sidecar path")
    body = receipt.read_bytes()
    require(stage.sha(body) == check_hash(a.inventory_sha256), "inventory digest mismatch")
    inv = stage.parse(body)
    require(inv["namespace"] == a.namespace, "unexpected namespace")
    check_snapshot(snapshot, inv["snapshot_sha256"])
    desired, manifest, stage_hash = dataset(src, a.namespace)
    require(inv["stage_sha256"] == stage_hash, "stage differs from native inventory")
    retained, additions = select(inv, desired, a.namespace)
    plan = dict(schema_version=1, namespace=a.namespace, volume=VOLUME, position=inv["position"],
                snapshot_sha256=inv["snapshot_sha256"], before_sha256=a.inventory_sha256,
                stage_sha256=stage_hash, retained=retained, additions=additions)
    existing, edges = verify.inventory(inv)
    _, _, keys, _ = verify.index_plan(plan)
    verify.reservations(inv, existing, keys)
    for uid in existing.keys() & keys:
        rev = inv["reserved"][uid]
        obj = existing[uid]
        require(rev["geometry_revision"] == obj["geometry_revision"]
                and all(rev[k] == obj["reference"][k] for k in ("store","generation","version")),
                "reservation differs from the native object head")
    for obj in existing.values():
        if "geometry_descriptor" in obj:
            descriptor = obj["geometry_descriptor"]
            details = descriptor.get("manifest", descriptor)
            if isinstance(details, str):
                details = stage.parse(details.encode())
            require(descriptor["object_uuid"] == obj["uuid"] and details["kind"] == obj["kind"]
                    and descriptor["uuid"] == obj["geometry_revision"]
                    and details["attributes"] == obj["geometry_attributes"],
                    "unmatched geometry descriptor")
    require(not (keys & edges.keys()), "surface ID also used for a relationship")
    require(all(r["applicable"] is True for r in edges.values()),
            "unresolved links require review in Villa")
    data = stage.manifest_bytes(plan)
    index = {r["folder"]:r for r in manifest["surfaces"]}

    def unchanged():
        check_snapshot(snapshot, inv["snapshot_sha256"])
        require(stage.file_hash(receipt) == a.inventory_sha256, "inventory changed")
        stage.check_tree(src, manifest)

    if a.verify_ready:
        check_result(dest, plan, data, index)
        unchanged()
    else:
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".pending-") as tmp:
            tree = Path(tmp)/"result"
            tree.mkdir()
            for row in additions:
                folder = row["folder"]
                target = tree/"missing"/folder
                target.mkdir(parents=True)
                for name in index[folder]["files"]:
                    with (src/folder/name).open("rb") as inp, (target/name).open("xb") as out:
                        shutil.copyfileobj(inp, out, length=1024*1024)
            (tree/"plan.json").write_bytes(data)
            check_result(tree, plan, data, index)
            unchanged()
            require(not os.path.lexists(dest), "destination appeared during planning")
            tree.rename(dest)
    print(f"Preserve {len(retained)} surfaces. Missing {len(additions)}. No store modified.")
    print("Plan SHA-256", stage.sha(data))
    if not additions:
        print("Complete. No input directory created. Do not re-import.")


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("stage","inventory","output"):
        p.add_argument(key,type=Path)
    p.add_argument("--namespace",required=True)
    p.add_argument("--snapshot",required=True,type=Path, help="closed scratch copy, read only")
    p.add_argument("--inventory-sha256",required=True,help="trusted digest printed by native inventory")
    p.add_argument("--verify-ready",action="store_true", help="recheck a prepared output without writing")
    try:
        recover(p.parse_args())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        p.exit(1,f"Stopped: {exc}. Do not retry this batch. Use a verified pre-import copy if uncertain.\n")


if __name__ == "__main__":
    main()

