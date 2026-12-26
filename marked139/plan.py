"""Missing-only planner for the synthetic PHerc. 139 w025 mark experiment.

Only independent closed copies of the fixed study are eligible. All native
exports go through temporary replicas. Never import or edit a supplied store.
"""
from contextlib import closing
from pathlib import Path
import os
import shutil
import sqlite3
import tempfile

import stage_tifxyz as stage
from recovery139 import heads22, inventory, recover, verify
from . import ledger, mark_check, marked_db22, marked_edges22
from .guard import FOLDER, MARK, NAMESPACE, OWNER, STAGE, approved, require, select_marked


def publish(tree, out):
    """Linux only. Never replace a path, even if a new empty directory appears."""
    import ctypes
    import sys
    require(sys.platform == "linux", "native Linux publication required")
    move = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    require(move is not None, "atomic no-replace rename unavailable")
    move.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    move.restype = ctypes.c_int
    # AT_FDCWD and RENAME_NOREPLACE
    if move(-100, os.fsencode(tree), -100, os.fsencode(out), 1) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(out))


def records(replica, parent):
    """Validate all materialized records, both geometry revisions and every old pin."""
    ledger.check_schema(replica)
    inventory.standalone(replica)
    with closing(sqlite3.connect(replica.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("PRAGMA query_only=ON")
        position = heads22.position(con)
        heads = heads22.heads(con, position)
        items = marked_db22.objects(con, position, {"before":parent, "mark_sha256":MARK})
        require(len(items)==len(heads) and {o["uuid"] for o in items}==heads.keys(),
                "incomplete marked object set")
        for obj in items:
            head = heads[obj["uuid"]]
            require(head["uuid"]==obj["object_revision"] and
                    head["geometry_revision"]==obj["geometry_revision"] and
                    all(head[k]==obj["reference"][k] for k in ("store","generation","version")),
                    "inconsistent marked store heads")
        links = marked_edges22.edges(con, position, items)
        ledger.check_history(con)
        ledger.additions(con, position, items)
    return position, heads, items, links


def sealed(path, sha):
    inventory.snapshot_stat(path)
    require(inventory.filesystem_sha256(path)==recover.check_hash(sha), "snapshot digest changed")


def capture(source, sha, parent, fixture, tmp):
    sealed(source, sha)
    with tempfile.TemporaryDirectory(dir=tmp, prefix="export-") as t:
        area = Path(t)
        replica = area/"copy.vcobj"
        with source.open("rb") as src, replica.open("xb") as dst:
            shutil.copyfileobj(src,dst,length=1024*1024)
        require(inventory.filesystem_sha256(replica)==sha, "snapshot changed during copy")
        owner = next(r for r in parent["objects"] if r["uuid"]==OWNER)
        position, heads, items, links = records(replica, owner)
        marked = next(r for r in items if r["uuid"]==OWNER)
        receipt = mark_check.export_owner(replica, marked, fixture, area)
        require(inventory.filesystem_sha256(replica)==sha, "native export altered the replica")
    sealed(source, sha)
    return dict(schema_version=1, reader="cli", namespace=NAMESPACE, stage_sha256=STAGE,
                snapshot_sha256=sha, position=position, objects=items, relationships=links,
                reserved={k:heads.get(k) for k in parent["reserved"]}, export=receipt)


def encoded(doc):
    return inventory.canonical(doc)+b"\n"


def proposal(parent, current, desired, owner, digest):
    marked_edges22.check_original(parent,current)
    keep, add = select_marked(parent,current,desired,owner=owner,mark_sha256=digest)
    require(len(keep)==1 and len(add)==36, "expected the pre-retry marked survivor only")
    mark = next(r for r in current["objects"] if r["uuid"]==OWNER)
    return dict(schema_version=1, volume=recover.VOLUME, namespace=NAMESPACE, position=current["position"],
                before_sha256=verify.sha(encoded(current)),snapshot_sha256=current["snapshot_sha256"],
                stage_sha256=STAGE, retained=keep,additions=add, premark_sha256=verify.sha(encoded(parent)),
                premark_snapshot=parent["snapshot_sha256"], mode="synthetic-w025-mark-only",
                approved_owner=owner, expected_mark_sha256=digest,
                marked_reference=mark["reference"], marked_geometry=mark["geometry_revision"],
                marked_object_revision=mark["object_revision"], native_export=current["export"])


def validate_result(parent, current, completed, desired, plan_bytes, expected_sha):
    require(verify.sha(plan_bytes)==recover.check_hash(expected_sha), "wrong recorded plan")
    plan = verify.decode(plan_bytes)
    require(stage.manifest_bytes(proposal(parent,current,desired,OWNER,MARK))==plan_bytes,
            "stale plan or different marked capture")
    kept, remaining = select_marked(parent,completed,desired,owner=OWNER,mark_sha256=MARK)
    require(len(kept)==37 and not remaining, "retry incomplete or not idempotent")
    require(completed["export"] == current["export"] == plan["native_export"],
            "different native channel receipt")
    report = verify.verify(encoded(current),encoded(completed),plan_bytes,expected_sha)
    require(report["preserved_mark_arrays"]==1 and report["preserved_point_collections"]==2423
            and report["preserved_relationships"]==report["preserved_point_surface_links"]==51,
            "unexpected changes before detector refresh")
    return dict(retained_surfaces=1, added_surfaces=36,total_surfaces=len(kept),
                unchanged_pcl=report["preserved_point_collections"],
                unchanged_pending=report["preserved_relationships"],
                mark_nonzero=completed["export"]["mark_nonzero"], mark_sha256=MARK,
                ordered_xyz_sha256=completed["export"]["ordered_xyz_sha256"],
                same_owner=True, same_object_revision=True,same_geometry_revision=True,
                second_plan_additions=len(remaining))


def run(args):
    approved(args.owner,args.mark_sha256)
    require(args.channel=="mark","only the named synthetic mark is eligible")
    verify_only = args.after is not None
    require(verify_only == (args.plan_sha256 is not None) == (args.after_sha256 is not None),
            "verification requires the after snapshot, its digest and the recorded plan digest")
    staged = stage.checked_path(args.stage)
    out = stage.checked_path(args.output,new=not verify_only)
    require(not staged.is_relative_to(out) and not out.is_relative_to(staged), "overlapping stage or output")
    fixture = recover.regular(args.fixture)
    inputs = [(recover.regular(args.bare),args.bare_sha256),
              (recover.regular(args.marked),args.marked_sha256)]
    if verify_only:
        recover.check_hash(args.plan_sha256)
        inputs.append((recover.regular(args.after),recover.check_hash(args.after_sha256)))
    require(len({fixture, *(p for p,_ in inputs)}) == len(inputs)+1
            and not fixture.is_relative_to(out) and not fixture.is_relative_to(staged),
            "use separate inputs and output")
    for path, checksum in inputs:
        require(not path.is_relative_to(out) and not path.is_relative_to(staged)
                and all(str(out).casefold()!=(str(path)+suffix).casefold() for suffix in inventory.SIDECARS),
                "input overlaps output or active sidecar")
        sealed(path,checksum)
    fixture_sha = stage.file_hash(fixture)
    desired, manifest, stage_sha = recover.dataset(staged,NAMESPACE)
    require(stage_sha==STAGE,"the complete pinned 37-surface stage is required")
    index = {row["folder"]:row for row in manifest["surfaces"]}
    with tempfile.TemporaryDirectory(dir=out.parent,prefix=".mark-plan-") as t:
        tmp = Path(t)
        receipt = tmp/"bare.json"
        ledger.check_schema(inputs[0][0])
        raw_sha = inventory.inventory(inputs[0][0],staged,NAMESPACE,receipt,inputs[0][1],reader="cli")
        raw = receipt.read_bytes()
        require(verify.sha(raw)==raw_sha,"bare receipt changed")
        parent = verify.decode(raw)
        ledger.check_points(parent["objects"])
        current = capture(*inputs[1],parent,fixture,tmp)
        record = proposal(parent,current,desired,args.owner,args.mark_sha256)
        plan_bytes = stage.manifest_bytes(record)
        plan_sha = verify.sha(plan_bytes)
        if verify_only:
            require(plan_sha==args.plan_sha256,"wrong marked plan or inputs")
            recover.check_result(out,record,plan_bytes,index)
            completed = capture(*inputs[2],parent,fixture,tmp)
            result = validate_result(parent,current,completed,desired,plan_bytes,args.plan_sha256)
            recover.check_result(out,record,plan_bytes,index)
        else:
            tree = tmp/"checked"
            for addition in record["additions"]:
                name = addition["folder"]
                target = tree/"missing"/name
                target.mkdir(parents=True)
                for file in index[name]["files"]:
                    with (staged/name/file).open("rb") as src, (target/file).open("xb") as dst:
                        shutil.copyfileobj(src,dst,length=1024*1024)
            (tree/"plan.json").write_bytes(plan_bytes)
            recover.check_result(tree,record,plan_bytes,index)
            result = dict(plan_sha256=plan_sha, retained=1, missing=36)
        for path, checksum in inputs:
            sealed(path,checksum)
        require(stage.file_hash(fixture)==fixture_sha,"synthetic mark input changed")
        stage.check_tree(staged,manifest)
        if not verify_only:
            require(not os.path.lexists(out), "output appeared during planning")
            publish(tree, out)
        return result
