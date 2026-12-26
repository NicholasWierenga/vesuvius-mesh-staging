"""Predict Villa surface identities for the 37 pinned PHerc. 139 metadata files.

    python benchmark/identity_controls.py ORIGINALS STAGED OUT.csv

Only metadata are read. No geometry or store is opened. Copy edits are simulated.
"""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid5

# SHA-256 of the canonical folder -> original meta.json SHA-256 mapping.
PIN = "0394a464dec4a03cf9d924b7c6f2d0f63bbfc1d115d01c2319a6161007848280"
PLACEHOLDER = "output_tifxyz"


def predict(meta, folder, namespace):
    """Villa 54e1f07 SurfaceInput.cpp and GeometryInput.cpp on this corpus."""
    key = meta.get("uuid") or folder
    if len(key) == 36 and str(UUID(key)) == key:
        return UUID(key)
    return uuid5(namespace, "patch:" + key)


def controls(originals, staged):
    doc = json.loads((staged / "staging.json").read_bytes())
    ns = UUID(doc["namespace"])
    records = {r["folder"]: r for r in doc["surfaces"]}
    raw = {p.name: (p / "meta.json").read_bytes() for p in originals.glob("*.tifxyz")}
    hashes = {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()}
    canonical = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(canonical).hexdigest() != PIN or len(raw) != 37:
        raise ValueError("expected the 37 original PHerc. 139 metadata files")
    if (doc["schema_version"] != 1 or not ns.int or len(doc["surfaces"]) != 37
            or records.keys() != raw.keys()
            or {p.name for p in staged.glob("*.tifxyz")} != set(raw)):
        raise ValueError("unexpected staged surface list or namespace")
    ids = defaultdict(list)
    for i, name in enumerate(sorted(raw)):
        record = records[name]
        src = json.loads(raw[name])
        data = (staged / name / "meta.json").read_bytes()
        dest = json.loads(data)
        target = uuid5(ns, "patch:" + name)
        if (src.get("uuid") != PLACEHOLDER or record["source_uuid"] != PLACEHOLDER
                or record["original_meta_sha256"] != hashes[name]
                or record["files"]["meta.json"] != hashlib.sha256(data).hexdigest()
                or record["uuid"] != str(target) or dest != dict(src, uuid=str(target))):
            raise ValueError("staged metadata disagree with source or declared namespace")
        deleted = src.copy()
        del deleted["uuid"]
        ids["original"].append(predict(src, name, ns))
        ids["rename_only"].append(predict(src, f"renamed-{i}.tifxyz", ns))
        ids["delete_placeholder"].append(predict(deleted, name, ns))
        ids["replace_with_basename"].append(predict(dict(src, uuid=name), name, ns))
        ids["per_folder_namespace"].append(predict(src, name, uuid5(ns, name)))
        ids["staged"].append(predict(dest, name, ns))
    return [(method, len(seq), len(set(seq)), sum(x == y for x, y in zip(seq, ids["staged"])))
            for method, seq in ids.items()]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("originals", "staged", "out"):
        p.add_argument(arg, type=Path)
    args = p.parse_args()
    if args.out.suffix != ".csv" or any(args.out.resolve().is_relative_to(d.resolve())
                                        for d in (args.originals, args.staged)):
        p.error("choose a new CSV outside both input directories")
    rows = controls(args.originals, args.staged)
    with args.out.open("x", encoding="utf8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["method", "surfaces", "predicted_unique", "matches_staged"])
        writer.writerows(rows)


if __name__ == "__main__":
    main()
