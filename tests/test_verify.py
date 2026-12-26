"""Synthetic continuity tests. No store, TIFFs or native runtime involved."""
import copy
import json
from pathlib import Path
import uuid

import pytest

from recovery139 import verify as gate


PACK = json.loads((Path(__file__).resolve().parents[1]/"source/mesh_sources139.json").read_bytes())
NAMES = sorted(PACK["meshes"])
NS = uuid.UUID("0baadf6e-881c-4d9b-b15a-ee1db050ba87")
FRAME = dict(volume_uuid=gate.VOLUME, scale_factor=1)
SCOPE = dict(store=str(uuid.uuid5(NS, "store")), generation="synthetic")


def uid(key):
    return str(uuid.uuid5(NS, key))


def digest(obj):
    return gate.sha(gate.canonical(obj))


def seal(row):
    row["record_sha256"] = digest(row["record"])
    row["meta_sha256"] = digest(row["record"]["meta"])
    return row


def make_object(index, folder=None, legacy=False):
    kind = "surface" if folder else "point_collection"
    key = "patch:output_tifxyz" if legacy else "patch:"+folder if folder else "pcl:"+str(index)
    ident = uid(key)
    geom = uid("geo:"+ident)
    source = {"uuid_derivation": {"namespace": str(NS), "name": key}} if legacy else {}
    coords = FRAME.copy()
    rec = dict(uuid=ident, kind=kind, name=Path(folder).stem if folder else "PCL",
               storage_ref=geom, storage_kind="sqlite", retired=False,
               meta=dict(coordinates=coords, source=source), version=1, tags=["control"])
    ref = dict(**SCOPE, object=ident, version=1)
    arr = dict(dtype="<f4", shape=[3, 2, 3], sha256=digest(key), byte_length=72)
    sig = None
    arrays = {"points": arr}
    if folder:
        channels = {}
        if index in (0, 20):
            mark = dict(dtype="|u1", shape=[3, 2], sha256=digest(["mark", index]))
            arrays["mark"] = dict(**mark, byte_length=6)
            channels["mark"] = mark
        sig = dict(ordered_xyz_sha256=arr["sha256"], geometry_sha256=digest(["xyz", index]),
                   channels=channels, scale=[.5,.5], shape_yx=[3,2])
        rec["surface"] = dict(grid_width=2, grid_height=3, scale=[.5,.5])
    else:
        arrays["points"] = dict(dtype="<f8", shape=[2,3], sha256=digest(key), byte_length=48)
        arrays["point_ids"] = dict(dtype="<i8", shape=[2], sha256=digest([1,2]), byte_length=16)
    return seal(dict(uuid=ident,kind=kind,retired=False,record=rec,reference=ref,
                     source=source,coordinates=coords,signature=sig,arrays=arrays,
                     geometry_revision=geom,geometry_attributes={"scale":[.5,.5]} if folder else {}))


def snapshot(objects, links):
    reserved = {uid("patch:"+name): None for name in [*NAMES, "output_tifxyz"]}
    for obj in objects:
        if obj["kind"] == "surface":
            key = obj["uuid"]
            reserved[key] = dict(uuid=uid("revision:"+key), object_uuid=key,
                                 deleted=False, **SCOPE, version=1, geometry_revision=obj["geometry_revision"])
    return dict(schema_version=1, namespace=str(NS), stage_sha256=digest("staged"),
                snapshot_sha256=digest(objects), position=dict(**SCOPE,commit_sequence=100+len(objects)),
                objects=copy.deepcopy(objects), relationships=copy.deepcopy(links), reserved=reserved)


def fixture(count=1, legacy=True):
    surfaces = [make_object(i, name, legacy=legacy and i==0) for i,name in enumerate(NAMES)]
    pcl = make_object(39)
    edge_id = uid("edge")
    x,y = sorted([surfaces[0],pcl], key=lambda o:o["uuid"])
    edge = dict(uuid=edge_id, kind="point-surface", a=x["uuid"], b=y["uuid"])
    edge["record"] = dict(**edge, a_anchor={"index":[0]}, b_anchor={"index":[1]},
                          approval="pending", meta={"detector":"synthetic"})
    edge["reference"] = dict(**SCOPE, relationship=edge_id, version=1)
    edge["a_reference"], edge["b_reference"] = x["reference"], y["reference"]
    edge["applicable"]=True
    links = [seal(edge)] if count else []
    before = snapshot([pcl, *surfaces[:count]], links)
    after = snapshot([pcl,*surfaces], links)
    retained = [dict(folder=name, uuid=s["uuid"], staged_uuid=uid("patch:"+name))
                for name,s in zip(NAMES[:count],surfaces[:count])]
    additions = [dict(folder=name, uuid=s["uuid"], signature=s["signature"], coordinates=FRAME)
                 for name,s in zip(NAMES[count:],surfaces[count:])]
    plan = dict(schema_version=1, volume=gate.VOLUME, namespace=str(NS),
                before_sha256=digest(before), snapshot_sha256=before["snapshot_sha256"],
                stage_sha256=before["stage_sha256"], position=before["position"].copy(),
                retained=retained, additions=additions)
    return before,after,plan


def check(trio):
    return gate.verify(*map(gate.canonical, trio), plan_sha256=digest(trio[2]))


@pytest.mark.parametrize("count,legacy", [(0,False),(1,True),(7,True),(8,False),(37,True),(37,False)])
def test_partial_and_repeat(count,legacy):
    data=fixture(count,legacy)
    info=check(data)
    assert info["added_surfaces"] == 37-count
    assert info["preserved_point_collections"] == 1
    assert info["preserved_point_surface_links"] == int(count>0)
    assert info["preserved_mark_arrays"] == int(count>0)+int(count>20)
    assert info["legacy_retained"] == legacy


@pytest.mark.parametrize("change", [
    "drop_pcl", "replace_pcl_payload", "edit_id_payload", "change_mark", "lost_mark",
    "wrong_new_mark", "old_revision", "new_frame", "new_name", "new_sample_order",
    "new_scale", "missing", "extra", "duplicate_id", "hidden_reservation",
    "edge_removed", "edge_added", "edge_approval", "moved_anchor", "edge_meta", "edge_pin",
    "other_store", "rewind", "wrong_snapshot", "wrong_stage", "wrong_before",
    "wrong_slot", "repeat_folder", "wrong_target", "stale_record_hash", "bad_position",
    "bad_scale_metadata", "bad_new_version", "bad_native_revision", "other_storage",
    "wrong_new_reservation", "changed_applicability", "marked_payload", "retire_survivor"])
def test_reject_change(change):
    before,post,plan=fixture()
    rows=post["objects"]
    pcl,legacy,new=rows[:3]
    edge=post["relationships"][0]
    if change=="drop_pcl": rows.pop(0)
    elif change=="replace_pcl_payload": pcl["arrays"]["points"]["sha256"]=digest("x")
    elif change=="edit_id_payload": pcl["arrays"]["point_ids"]["sha256"]=digest([5,6])
    elif change=="change_mark":
        legacy["arrays"]["mark"]["sha256"]=digest("alternatives")
        legacy["signature"]["channels"]["mark"]["sha256"]=digest("alternatives")
    elif change=="lost_mark":
        del legacy["arrays"]["mark"]
        del legacy["signature"]["channels"]["mark"]
    elif change=="wrong_new_mark":
        row=rows[21]
        row["arrays"]["mark"]["sha256"]=row["signature"]["channels"]["mark"]["sha256"]=digest("new")
    elif change=="old_revision": legacy["reference"]["version"]+=1
    elif change=="new_frame": new["coordinates"]["scale_factor"]=2; seal(new)
    elif change=="new_name": new["record"]["name"]="wrong"; seal(new)
    elif change=="new_sample_order":
        new["arrays"]["points"]["sha256"]=new["signature"]["ordered_xyz_sha256"]=digest("flip")
    elif change=="new_scale": new["signature"]["scale"]=[2.,2.]
    elif change=="missing": rows.pop()
    elif change=="extra": rows.append(make_object(99))
    elif change=="duplicate_id": rows.append(copy.deepcopy(legacy))
    elif change=="hidden_reservation":
        before["reserved"][new["uuid"]]={"deleted":True}
        plan["before_sha256"]=digest(before)
    elif change=="edge_removed": post["relationships"]=[]
    elif change=="edge_added": post["relationships"].append(copy.deepcopy(edge))
    elif change=="edge_approval": edge["record"]["approval"]="approved"; seal(edge)
    elif change=="moved_anchor": edge["record"]["a_anchor"]["index"]=[7]; seal(edge)
    elif change=="edge_meta": edge["record"]["meta"]["rejected"]=True; seal(edge)
    elif change=="edge_pin": edge["a_reference"]["version"]+=1
    elif change=="other_store": post["position"]["store"]=uid("unrelated")
    elif change=="rewind": post["position"]["commit_sequence"]=1
    elif change=="wrong_snapshot": plan["snapshot_sha256"]=digest("wrong")
    elif change=="wrong_stage": post["stage_sha256"]=digest("other")
    elif change=="wrong_before": plan["before_sha256"]=digest("other")
    elif change=="wrong_slot": plan["additions"][0]["uuid"]=uid("unplanned")
    elif change=="repeat_folder": plan["retained"][0]["folder"]=NAMES[1]
    elif change=="wrong_target": plan["volume"]="unrecognized"
    elif change=="stale_record_hash": new["record"]["tags"]=[]
    elif change=="bad_position": plan["position"]["commit_sequence"]+=1
    elif change=="bad_scale_metadata": new["geometry_attributes"]["scale"]=[.25,.25]
    elif change=="bad_new_version": new["record"]["version"]+=1; seal(new)
    elif change=="bad_native_revision": new["record"]["storage_ref"]=uid("other"); seal(new)
    elif change=="other_storage": new["record"]["storage_kind"]="file"; seal(new)
    elif change=="wrong_new_reservation": post["reserved"][new["uuid"]]["version"]+=1
    elif change=="changed_applicability": edge["applicable"]=False
    elif change=="marked_payload":
        new["signature"]["channels"]["mark"]={"dtype":"|u1","shape":[3,2],"sha256":digest("m")}
        new["arrays"]["mark"]=dict(**new["signature"]["channels"]["mark"],byte_length=6)
    elif change=="retire_survivor":
        legacy["retired"]=True
        legacy["record"]["retired"]=True
        seal(legacy)
    with pytest.raises(ValueError):
        check((before, post, plan))


def test_duplicate_json_keys_and_wrong_plan_digest():
    with pytest.raises(ValueError):
        gate.decode(b'{"schema_version":1,"schema_version":1}')
    with pytest.raises(ValueError):
        gate.verify(*map(gate.canonical, fixture()), plan_sha256="0"*64)


def test_cli_reads_only(tmp_path, capsys):
    docs=list(map(gate.canonical,fixture()))
    files=[tmp_path/name for name in ("before.json","after.json","plan.json")]
    for path,raw in zip(files,docs):
        path.write_bytes(raw)
    assert gate.main([*map(str, files),"--plan-sha256",gate.sha(docs[-1])])==0
    assert json.loads(capsys.readouterr().out)["status"]=="verified"
    assert {p.name:p.read_bytes() for p in tmp_path.iterdir()}==dict(zip((p.name for p in files),docs))
