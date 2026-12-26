"""Check the one PHerc. 841 w00 case and prepare its two missing neighbors.

Use a closed, independent surface-only study copy. All SQLite and native export
operations use temporary replicas. No importer, editor or project writer runs.
"""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import re
import shutil
import subprocess
import sqlite3
from uuid import UUID
from tempfile import TemporaryDirectory

import stage_tifxyz as stage
from mesh_reuse import capture, match, plan
from mesh_reuse.common import check_file, independent, pin, publish, require, write_new
from . import channel_checks as cc
from . import contract, ink_history, later

NAMESPACE = "212d67e5-823b-5a4f-978e-c8d42180cc89"
MANIFEST = "3eee4b25d0e0af98578a09e1bd151953d0539f367e3417274c1f6ac2cf0cdde7"
SIDECARS = ("-wal","-shm","-journal","-owner")


def replica(src, digest, dst):
    first = capture.snapshot(src, digest)
    with src.open("rb") as r, dst.open("xb") as w:
        shutil.copyfileobj(r, w, 1024*1024)
    require(first == capture.snapshot(src, digest) and stage.file_hash(dst) == digest, "copy changed")
    return dst


def export(binary, db, row, target):
    """No overwrite or filtering. Request the already validated exact native version."""
    ref = row["reference"]
    command = [binary, "--db", str(db), "--uuid", row["uuid"], "--store", ref["store"],
               "--generation", ref["generation"], "--version", str(ref["version"]), "--output", str(target)]
    r = subprocess.run(command, capture_output=True, timeout=300, text=True, errors="replace")
    msg = f"Exported version {ref['version']} (generation {ref['generation']}) to "
    require(r.returncode == 0 and any(s.startswith(msg) for s in r.stdout.splitlines()),
            "unconfirmed export. Check the pinned binary and native Linux storage")


def history_sha(db, row):
    """Pin all of the earlier owner's published rows across the two independent captures."""
    uid = UUID(row["uuid"]).bytes
    version = row["reference"]["version"]
    counts = {
        "objects": ("uuid=?", uid), "surfaces": ("object_id=?", row["id"]),
        "object_heads": ("object_uuid=?", uid), "object_head_records": ("object_uuid=?", uid),
        "object_revisions": ("object_uuid=?", uid), "object_versions": ("object_uuid=?", uid),
        "geometry_revisions": ("object_uuid=?", uid),
        "geometry_revision_chunks": ("revision_uuid IN (SELECT uuid FROM geometry_revisions WHERE object_uuid=?)", uid),
        "journal": ("record_uuid=?", uid), "store_changes": ("record_uuid=?", uid),
        "store_commits": ("seq<=?", version), "transaction_receipts": ("commit_seq<=?", version),
    }
    report = {}
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1", uri=True)) as con:
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("PRAGMA query_only=ON")
        for table, (where, key) in counts.items():
            rows = con.execute("SELECT * FROM "+table+" WHERE "+where, (key,))
            # Typed rows, sorted independently of physical index or storage order.
            report[table] = sorted(stage.sha(stage.manifest_bytes([
                {"bytes":v.hex()} if isinstance(v, bytes) else v for v in record
            ])) for record in rows)
    return stage.sha(stage.manifest_bytes(report))


def readback(copy, sha, bare, bare_sha, earlier, proof, expected, request, root, complete):
    with TemporaryDirectory(dir=root, prefix="readback-") as t:
        work = Path(t)
        db = replica(copy, sha, work/"selected.vcobj")
        if bare is None:
            report = ink_history.verify_initial_ink(db, expected)
        else:
            parent = replica(bare, bare_sha, work/"baseline.vcobj")
            report = later.verify_additive(parent, db, expected, before_sha256=bare_sha, after_sha256=sha)
        uid = proof["owner"]
        rows = report["objects"]
        neighbors = {r["uuid"]:r["folder"] for r in request["rows"].values() if r["folder"] != cc.SOURCE}
        ids = {uid, *neighbors} if complete else {uid}
        require(report["snapshot_sha256"] == sha and rows[0]["uuid"] == uid and len(rows) == len(ids)
                and {o["uuid"] for o in rows} == ids, "expected w00 alone before, all three grids after")
        binary = shutil.which("vc_object_export")
        require(binary, "missing trusted vc_object_export on PATH")
        owner = rows[0]
        owner["history_sha256"] = history_sha(db, owner)
        require(owner["channels"] == sorted(proof["channels"])
                and owner["geometry_manifest"]["attributes"]["scale"] == [0.05, 0.05],
                "unexpected channels or registration")
        for row in rows:
            path = work/(row["uuid"]+".tifxyz")
            export(binary, db, row, path)
            if row is owner:
                array = row["geometry_manifest"]["arrays"]
                receipt = cc.verify_channels(earlier, path, proof["channels"], array,
                                             file_sha256=proof["files"], expected_uuid=uid,
                                             allow_inherited=bare is not None)
                require(receipt["ordered_xyz_sha256"] == request["signatures"][cc.SOURCE]["ordered_xyz_sha256"],
                        "w00 differs from the requested original grid")
                row["export"] = receipt
            else:
                name = neighbors[row["uuid"]]
                capture.check_export(path, row, None)
                require(row["source"] == {} and row["name"] == Path(name).stem and not row["channels"]
                        and row["signature"] == request["signatures"][name]
                        and row["coordinates"] == {"volume_uuid":cc.VOLUME, "scale_factor":1},
                        "unexpected neighbor or frame")
        require(stage.file_hash(db) == sha, "export changed the replica")
    return report


def preview_name(proposed, existing):
    """Check one literal forward --name with the pinned helper convention."""
    require(type(proposed) is str and proposed.isascii() and proposed.isprintable(),
            "supply a literal printable ASCII name")
    stem = re.sub("[^a-z0-9_]+", "_", proposed.lower()).strip("_")
    key = stem if stem == "ink" or stem.startswith("ink_") else "ink_"+stem
    require(stem and len(key) <= 64, "unsupported proposed name")
    require(key not in existing, "channel name collision with "+key)
    return key


def run(originals, staged, earlier, receipt, copy, output, *, receipt_sha256, snapshot_sha256,
        bare=None, bare_sha256=None, plan_sha256=None, after=None, after_sha256=None, check_name=None):
    verify = plan_sha256 is not None
    require((bare is None) == (bare_sha256 is None) and (after is None) == (after_sha256 is None)
            and (after is None or verify), "supply all relevant independent digests")
    if verify:
        pin(plan_sha256)
    originals, staged, earlier = [stage.checked_path(p) for p in (originals, staged, earlier)]
    output = stage.checked_path(output, new=not verify)
    receipt = check_file(receipt)
    copy = check_file(copy)
    inputs = [(copy, snapshot_sha256)]
    if bare is not None:
        bare = check_file(bare)
        inputs.append((bare,bare_sha256))
    if after is not None:
        after = check_file(after)
        inputs.append((after,after_sha256))
    independent(output, originals, staged, earlier, receipt, *(p for p,_ in inputs))
    for p,_ in inputs:
        require(all(str(output).casefold() != (str(p)+s).casefold() for s in SIDECARS),
                "output must not be a database sidecar")
    seals = [(p, sha, capture.snapshot(p,sha)) for p,sha in inputs]
    raw = receipt.read_bytes()
    require(stage.sha(raw) == pin(receipt_sha256), "untrusted source receipt")
    proof = stage.parse(raw)
    expected = contract.validate(earlier, proof)
    requested = match.batches(originals, staged, NAMESPACE, cc.VOLUME, MANIFEST)
    require(stage.parse((earlier/"meta.json").read_bytes()) == dict(
        stage.parse((originals/cc.SOURCE/"meta.json").read_bytes()), uuid=proof["owner"],
        segment_ink_source_uuid=stage.PLACEHOLDER), "earlier provenance differs from the public original")
    with TemporaryDirectory(dir=output.parent, prefix=".ink-check-") as t:
        root = Path(t)
        first = readback(copy, snapshot_sha256, bare, bare_sha256, earlier, proof, expected, requested, root, False)
        obj = first["objects"][0]
        if check_name is not None:
            preview_name(check_name, obj["channels"])
        owner = dict(folder=cc.SOURCE, retained_uuid=obj["uuid"], native_reference=obj["reference"],
                     proposed_uuid=requested["rows"][cc.SOURCE]["uuid"], object_revision=obj["object_revision"],
                     geometry_revision=obj["geometry_revision"], source=obj["source"], export=obj["export"],
                     history_sha256=obj["history_sha256"])
        # This exercise requires one confirmed old grid and both remaining grids absent.
        additions = [dict(folder=name,uuid=row["uuid"],files=row["files"])
                     for name,row in requested["rows"].items() if name != cc.SOURCE]
        doc = dict(format="pherc841-w00-v1", namespace=NAMESPACE, volume=cc.VOLUME,
                   profile="initial" if bare is None else "additive", retained=[owner], additions=additions,
                   receipt_sha256=receipt_sha256, snapshot_sha256=snapshot_sha256, bare_sha256=bare_sha256,
                   manifest_sha256=MANIFEST, position=first["position"],
                   inventory_sha256=stage.sha(stage.manifest_bytes(first)))
        data = stage.manifest_bytes(doc)
        result = dict(plan_sha256=stage.sha(data), retained=1, missing=len(additions),
                      channel_count=len(obj["channels"]), owner_version=obj["reference"]["version"])
        if verify:
            require(result["plan_sha256"] == plan_sha256, "different plan, source or store")
            tree = output
        else:
            tree = root/"new"
            for row in additions:
                name = row["folder"]
                target = tree/"missing"/name
                target.mkdir(parents=True)
                for file in row["files"]:
                    with (staged/name/file).open("rb") as src, (target/file).open("xb") as dst:
                        shutil.copyfileobj(src, dst, length=1024*1024)
            write_new(tree/"plan.json", data)
        plan.check_output(tree, data, additions)
        if after is not None:
            final = readback(after, after_sha256, bare, bare_sha256, earlier, proof, expected, requested, root, True)
            require(final["position"] == dict(first["position"],commit_sequence=first["position"]["commit_sequence"]+2)
                    and stage.manifest_bytes(final["objects"][0]) == stage.manifest_bytes(obj),
                    "retained identity, revision, history, coordinate frame or channel changed")
            result.update(verified_surfaces=3, remaining=0, same_revision=True,
                          preserved_bytes=sum(c["byte_length"] for c in obj["export"]["channels"].values()))
        for p, sha, initial in seals:
            require(capture.snapshot(p,sha) == initial, "closed input changed")
        require(check_file(receipt).read_bytes() == raw, "prior receipt changed")
        contract.validate(earlier, proof)
        stage.check_tree(originals, requested["doc"], original=True)
        stage.check_tree(staged, requested["doc"])
        plan.check_output(tree, data, additions)
        if not verify:
            publish(tree, output)
    return result


def main():
    p = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("originals","staged","earlier","receipt","copy","output"):
        p.add_argument(key,type=Path)
    for key in ("receipt-sha256","snapshot-sha256"):
        p.add_argument("--"+key, required=True)
    for key in ("bare","after"):
        p.add_argument("--"+key, type=Path)
        p.add_argument("--"+key+"-sha256")
    p.add_argument("--plan-sha256")
    p.add_argument("--check-name", help="also stop on a conflicting forward helper --name")
    try:
        print(stage.manifest_bytes(run(**vars(p.parse_args()))).decode(), end="")
    except (ValueError, TypeError, KeyError, IndexError, OSError, RuntimeError,
            AttributeError, subprocess.TimeoutExpired) as e:
        p.exit(1, f"Stopped. {e}. Do not import. Verify the earlier owner and independent receipts.\n")


if __name__ == "__main__":
    main()

