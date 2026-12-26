"""Read only a single synthetic --surface-channel edit on the PHerc.139 pilot.

Call after recovery139.heads22.position and heads on the same isolated snapshot.
A separate trusted v1 pre-edit capture supplies the owner row. No input path
from a stored record is opened. A matching chain proves the stored transition,
not that a user supplied an expected-version argument to vc_object_ingest.
"""
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID, uuid5

import numpy as np

from recovery139 import db22 as base
from recovery139.inventory import canonical, digest, require
from recovery139.surface_match import stored_signature


OWNER = "7a305006-d468-5464-ac90-f703c92709a7"
NAME = "20250108000000-on-20250728140407-9.362um-t2"
XYZ = "091b4a8648658527f7720a65f8813fd71b16fe2d18debad739b5c579b88e5257"
MARK = "68d2ac436d9832a7c4e6e1df8d9453bb27767e8a6ad068ab317116b106660f30"
SHAPE = (354, 331)
MARK_ARRAY = dict(shape=list(SHAPE), dtype="|u1", byte_length=354*331, sha256=MARK)
POINT_ARRAY = dict(shape=[*SHAPE, 3], dtype="<f4", byte_length=354*331*12, sha256=XYZ)


def same(a, b, why):
    require(canonical(a) == canonical(b), why)


def _owner(before, position):
    ref = before["reference"]
    rec = before["record"]
    require(before["kind"] == rec["kind"] == "surface" and before["retired"] is False
            and rec["retired"] is False and before["uuid"] == rec["uuid"] == OWNER
            and rec["name"] == NAME and rec["storage_kind"] == "sqlite"
            and rec["storage_ref"] == before["geometry_revision"]
            and rec["approval_state"] == "pending" and rec["lifecycle_epoch"] == ""
            and rec["tags"] == [] and rec["format_version"] == 1
            and rec["version"] == 2 and type(rec["version"]) is int
            and type(rec["commit_sequence"]) is int and rec["commit_sequence"] > 1
            and rec["version_store"] == position["store"]
            and rec["version_generation"] == position["generation"]
            and digest(rec) == before["record_sha256"] and digest(rec["meta"]) == before["meta_sha256"],
            "untrusted or incompatible pre-mark owner")
    same(ref, dict(store=position["store"], generation=position["generation"], object=OWNER, version=2),
         "prior object reference is foreign or incomplete")
    derivation = rec["meta"]["source"]["uuid_derivation"]
    ns = UUID(derivation["namespace"])
    require(str(ns) == derivation["namespace"] and str(uuid5(ns, "patch:output_tifxyz")) == OWNER
            and derivation["name"] == "patch:output_tifxyz", "legacy source owner differs")
    same(before["source"], {"uuid_derivation": derivation}, "unexpected legacy source")
    same(before["coordinates"], rec["meta"]["coordinates"], "prior frame differs")
    same(before["arrays"], {"points": POINT_ARRAY}, "expected original bare XYZ")
    require(before["signature"]["channels"] == {} and before["signature"]["ordered_xyz_sha256"] == XYZ,
            "unexpected initial channels or XYZ")


def _mark_layout(descriptor):
    h, w = SHAPE
    keys = descriptor["chunks"]
    t = base.TILE
    require(type(keys) is list and len(keys) == ((h+t-1)//t)*((w+t-1)//t), "wrong mark tile count")
    expected = dict(dtype="|u1", shape=[h,w], byte_length=h*w, chunks=keys,
                    storage=dict(layout="tiles", tile_size=t, version=1))
    same(descriptor, expected, "unsupported mark layout")
    return keys


def _mark_array(read, descriptor):
    keys = _mark_layout(descriptor)
    h, w = SHAPE
    t = base.TILE
    data = np.empty((h,w), dtype="|u1")
    tiles = iter(keys)
    for y in range(0, h, t):
        for x in range(0, w, t):
            part = data[y:y+t, x:x+t]
            part[:] = np.frombuffer(read(next(tiles), part.size), "|u1").reshape(part.shape)
    require(sha256(data.tobytes()).hexdigest() == MARK, "wrong raw mark SHA-256")
    return data


def _index(con, key, array, chunks):
    index = [(r[0],r[1],r[2].hex()) for r in con.execute(
        "SELECT array_name,chunk_index,hash FROM geometry_revision_chunks "
        "WHERE revision_uuid=? ORDER BY array_name,chunk_index", (key,))]
    require(index == [(array,i,k) for i,k in enumerate(chunks)], "wrong local or inherited chunk index")


def _checked_manifest(row):
    require(sha256(row["manifest"].encode()).digest() == row["content_hash"],
            "incorrect geometry manifest checksum")
    return base.parsed(row["manifest"])


def _geometry(con, row, before, read):
    pair = list(con.execute("SELECT * FROM geometry_revisions WHERE object_uuid=? "
                            "ORDER BY object_version", (row["uuid"],)))
    require(len(pair) == 2, "need exactly one bare and one marked geometry")
    parent, child = pair
    same(base.stored(parent), before["geometry_descriptor"], "original geometry record changed")
    require(parent["object_version"] == 1 and parent["parent_uuid"] is None
            and base.uid(parent["uuid"]) == before["geometry_revision"]
            and parent["content_hash"].hex() == before["record"]["data_checksum"]
            and child["parent_uuid"] == parent["uuid"] and child["object_version"] == 3
            and base.uid(child["uuid"]) == row["storage_ref"] != before["geometry_revision"]
            and child["manifest"] == row["geometry_manifest"]
            and child["content_hash"].hex() == row["data_checksum"]
            and child["created_by"] == row["changed_by"] and child["created_host"] == row["changed_host"],
            "incorrect mark geometry ownership, history or stamps")
    bare, marked = _checked_manifest(parent), _checked_manifest(child)
    require(set(bare) == {"arrays","attributes","coordinate_system","format_version","kind"}
            and bare["kind"] == "surface" and bare["coordinate_system"] == "source_xyz"
            and bare["format_version"] == 1 and set(bare["arrays"]) == {"points"}
            and set(marked["arrays"]) == {"points", "mark"}, "unexpected geometry revisions")
    xyz = bare["arrays"]["points"]
    mark = marked["arrays"]["mark"]
    same(marked, dict(bare, arrays=dict(points=dict(xyz, source_revision=before["geometry_revision"]),
                                        mark=mark)), "unexpected XYZ or geometry descriptor change")
    _index(con, parent["uuid"], "points", xyz["chunks"])
    _index(con, child["uuid"], "mark", mark["chunks"])
    sig, details, arrays, raw = base.check_surface(con, row, bare, read)
    same(sig, before["signature"], "original XYZ or scale differs from pre-mark inventory")
    same(raw, before["persisted_surface"], "original stored surface detail changed")
    arrays["mark"] = _mark_array(read, mark)
    sig = stored_signature(arrays["points"], bare["attributes"]["scale"], {"mark": arrays["mark"]})
    return marked, base.stored(child), (sig, details, arrays, raw)


def _transition(before, after):
    return [dict(op="replace", path="/"+k, value=after[k]) for k in sorted(after)
            if canonical(before[k]) != canonical(after[k])]


def _history(con, row, record, position, before):
    prior = before["record"]["commit_sequence"]
    require(record["version"] == 3 and prior+1 == record["commit_sequence"] <= position["commit_sequence"],
            "the single mark edit must immediately follow the pre-mark capture")
    previous = {k:v for k,v in before["record"].items() if k != "version_store"}
    current = {k:v for k,v in record.items() if k != "version_store"}
    revisions = list(con.execute(
        "SELECT v.version,v.generation,v.commit_seq,r.* FROM object_versions v "
        "JOIN object_revisions r ON r.uuid=v.revision_uuid AND r.object_uuid=v.object_uuid "
        "WHERE v.object_uuid=? ORDER BY v.version", (row["uuid"],)))
    require(len(revisions) == 3, "unexpected object revision count")
    changes = list(con.execute(
        "SELECT c.*,s.version,s.record_kind,s.deleted,s.position FROM store_changes s "
        "JOIN store_commits c ON c.seq=s.seq WHERE record_uuid=? ORDER BY s.seq", (row["uuid"],)))
    require(len(changes) == 3, "unexpected publication count")
    initial = dict(previous, version=1, commit_sequence=revisions[0]["commit_seq"])
    require(0 < initial["commit_sequence"] < prior, "nonchronological owner creation")
    deltas = (initial, _transition(initial, previous), _transition(previous, current))
    parent, seq, time = None, 0, 0
    for n, (rev, change, delta) in enumerate(zip(revisions, changes, deltas), 1):
        geom = row["storage_ref"] if n == 3 else before["geometry_revision"]
        require(change["version"] == rev["version"] == n and change["record_kind"] == "object"
                and rev["parent_uuid"] == parent and change["deleted"] == rev["deleted"] == 0
                and rev["metadata_complete"] == 1 and base.uid(rev["geometry_uuid"]) == geom
                and rev["generation"] == change["generation"]
                and base.uid(rev["generation"]) == position["generation"]
                and rev["commit_seq"] == change["seq"] == (initial["commit_sequence"] if n == 1 else prior+n-2)
                and rev["seq"] > seq and rev["published_at_us"] == change["published_at_us"] > time,
                "mark object chronology, ancestry, frame or publication differs")
        same(base.parsed(rev["metadata_delta"]), delta, "unexpected mark object history delta")
        parent, seq, time = rev["uuid"], rev["seq"], rev["published_at_us"]
    require(base.uid(revisions[1]["uuid"]) == before["object_revision"],
            "pre-mark object revision does not match the trusted parent")
    final = changes[-1]
    require(final["request_uuid"] is None and final["position"] == 0
            and final["author"] == record["changed_by"] and final["host"] == record["changed_host"]
            and con.execute("SELECT count(*) FROM store_changes WHERE seq=?", (prior+1,)).fetchone()[0] == 1,
            "expected one standalone channel publication")
    journal = list(con.execute("SELECT * FROM journal WHERE record_uuid=? ORDER BY seq", (row["uuid"],)))
    first = initial["commit_sequence"]
    require([(j["commit_sequence"],j["change_kind"]) for j in journal] ==
            [(first,"upsert"), (first,"geometry"), (prior+1,"geometry")]
            and all(j["record_kind"] == "surface" and j["approval_state"] == "pending"
                    and all(j[k] is None for k in ("approved_by","approved_at","approved_host","approved_version"))
                    for j in journal)
            and journal[-1]["author"] == final["author"] and journal[-1]["hostname"] == final["host"]
            and con.execute("SELECT count(*) FROM journal WHERE commit_sequence=?", (prior+1,)).fetchone()[0] == 1,
            "unexpected owner journal or other edit at mark publication")
    published = datetime.fromtimestamp(time//1_000_000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    require(record["changed_at"] <= journal[-1]["timestamp"] <= published,
            "mark journal timestamp inconsistent with publication")
    head = con.execute("SELECT * FROM object_head_records WHERE object_uuid=?", (row["uuid"],)).fetchone()
    require(head is not None and head["revision_uuid"] == parent, "missing marked head")
    same(base.parsed(head["record"]), current, "marked head does not match current record")
    return base.uid(parent)


def _evidence(before, after):
    return dict(before_reference=before["reference"], before_geometry_revision=before["geometry_revision"],
                before_object_revision=before["object_revision"], before_record_sha256=before["record_sha256"],
                before_commit_sequence=before["record"]["commit_sequence"], mark_version=after["record"]["version"],
                mark_commit_sequence=after["record"]["commit_sequence"],
                mark_object_revision=after["object_revision"], mark_geometry_revision=after["geometry_revision"])


def _row_manifests(before, after):
    """Check serialized evidence. The actual tile payloads are checked by objects()."""
    initial, marked = before["geometry_descriptor"], after["geometry_descriptor"]
    require(set(initial) == set(marked) == {"uuid","object_uuid","parent_uuid","content_hash",
                                           "manifest","object_version","created_by","created_at","created_host"},
            "invalid geometry descriptor fields")
    for row, expected in ((before, 1), (after, 3)):
        desc = row["geometry_descriptor"]
        rec = row["record"]
        require(desc["object_uuid"] == OWNER and desc["uuid"] == row["geometry_revision"]
                and str(UUID(desc["uuid"])) == desc["uuid"]
                and str(UUID(row["object_revision"])) == row["object_revision"]
                and type(desc["object_version"]) is int and desc["object_version"] == expected
                and sha256(desc["manifest"].encode()).hexdigest() == desc["content_hash"] == rec["data_checksum"]
                and row["persisted"]["geometry_manifest"] == desc["manifest"],
                "manifest hash, version or owner differs")
    require(initial["parent_uuid"] is None and marked["parent_uuid"] == initial["uuid"]
            and marked["created_by"] == after["record"]["changed_by"]
            and marked["created_host"] == after["record"]["changed_host"]
            and before["record"]["changed_at"] <= marked["created_at"] <= after["record"]["changed_at"],
            "wrong mark parent, authorship or chronology")
    bare = base.parsed(initial["manifest"])
    child = base.parsed(marked["manifest"])
    require(set(bare["arrays"]) == {"points"} and set(child["arrays"]) == {"points","mark"},
            "unexpected extra channel evidence")
    points = dict(bare["arrays"]["points"], source_revision=initial["uuid"])
    mark = child["arrays"]["mark"]
    same(child, dict(bare, arrays=dict(points=points, mark=mark)), "mark alters the XYZ descriptor")
    keys = _mark_layout(mark)
    require(all(type(k) is str and len(k) == 64 and bytes.fromhex(k).hex() == k for k in keys),
            "invalid mark chunk hash")


def validate_transition(before, after):
    """Check the logical changes on one verified row pair. No proof of SQL history alone."""
    _owner(before, after["reference"])
    _row_manifests(before, after)
    require(set(after) == set(before) | {"mark_history"}, "unexpected marked row shape")
    same(after["mark_history"], _evidence(before, after), "history evidence disagrees with owner rows")
    same(after["reference"], dict(before["reference"], version=3), "wrong marked object version")
    same(after["arrays"], dict(points=POINT_ARRAY, mark=MARK_ARRAY), "unexpected marked arrays")
    channel = {k:v for k,v in MARK_ARRAY.items() if k != "byte_length"}
    same(after["signature"], dict(before["signature"], channels={"mark": channel}), "unexpected mark signature")
    rec = after["record"]
    require(type(rec["version"]) is int and type(rec["commit_sequence"]) is int
            and after["record_sha256"] == digest(rec) and rec["version"] == 3
            and rec["commit_sequence"] == before["record"]["commit_sequence"]+1
            and after["geometry_revision"] == rec["storage_ref"] != before["geometry_revision"]
            and after["object_revision"] != before["object_revision"]
            and rec["data_checksum"] != before["record"]["data_checksum"], "wrong marked revision")
    allowed = {"changed_by","changed_at","changed_host","version","commit_sequence","storage_ref","data_checksum"}
    same(rec, dict(before["record"], **{k:rec[k] for k in allowed}), "extra record change during mark edit")
    changed = {"record","record_sha256","object_revision","geometry_revision","geometry_descriptor",
               "persisted","arrays","signature","reference","mark_history"}
    same({k:v for k,v in before.items() if k not in changed},
         {k:v for k,v in after.items() if k not in changed}, "non-mark object change")
    raw = after["persisted"]
    expected = dict(before["persisted"], geometry_manifest=after["geometry_descriptor"]["manifest"],
                    **{k:rec[k] for k in allowed})
    same(raw, expected, "unexpected persisted-column change")


def objects(con, position, proof):
    """Return checked object rows. Caller validates the snapshot scope and head set."""
    require(set(proof) == {"before", "mark_sha256"} and proof["mark_sha256"] == MARK,
            "expected independently trusted prior owner and fixture hash")
    before = proof["before"]
    _owner(before, position)
    for table in ("geometry_deltas","geometry_current_chunks","geometry_materializations",
                  "object_tags","tracks","fibers"):
        require(con.execute("SELECT 1 FROM "+table+" LIMIT 1").fetchone() is None,
                "unsupported rows in "+table)
    manifest = con.execute("SELECT initial_generation FROM store_manifest WHERE singleton=1").fetchone()
    initial = base.uid(manifest[0])
    require(initial == position["generation"], "unsupported generation change")
    pair_count = con.execute("SELECT count(*) FROM objects WHERE kind='point_collection'").fetchone()[0]
    base.check_source_index(con, pair_count)
    verified = set()

    def read(key, expected=None):
        payload = base.chunk(con, key, expected)
        verified.add(key)
        return payload

    result = []
    index_count = 0
    for row in con.execute("SELECT * FROM objects ORDER BY uuid"):
        kind = row["kind"]
        require(kind in ("point_collection","surface") and row["state"] == 0
                and row["approval_state"] == "pending" and row["lifecycle_epoch"] == ""
                and row["storage_kind"] == "sqlite", "unsupported kind, lifecycle or storage")
        ident = base.uid(row["uuid"])
        generation = initial if row["version_generation"] is None else base.uid(row["version_generation"])
        require(generation == initial, "object generation mismatch")
        meta = base.parsed(row["meta"])
        coord = meta["coordinates"]
        source = meta.get("source", {})
        require(row["coordinate_volume"] == base.VOLUME and row["coordinate_scale"] == 1
                and coord["volume_uuid"] == base.VOLUME and type(coord["scale_factor"]) in (int,float)
                and coord["scale_factor"] == 1 and isinstance(source,dict), "invalid volume or scale")
        raw = base.stored(row)
        record = {k:v for k,v in raw.items() if k not in
                  {"id","state","geometry_manifest","coordinate_volume","coordinate_scale"}}
        record.update(retired=False, version_generation=generation, version_store=position["store"],
                      meta=meta,tags=[])
        if ident == OWNER:
            require(kind == "surface", "reserved legacy key is not a surface")
            geom, descriptor, checked = _geometry(con, row, before, read)
        else:
            geom, descriptor = base.geometry(con, row)
        index_count += sum(len(a["chunks"]) for a in geom["arrays"].values())
        info = {}
        if kind == "surface":
            sig, detail, arrays, raw_detail = (checked if ident == OWNER else
                                               base.check_surface(con, row, geom, read))
            record["surface"] = detail
            info.update(geometry_sha256=sig["geometry_sha256"], shape_yx=sig["shape_yx"],
                        xyz_count=int(np.count_nonzero(arrays["points"][...,2]>0)),
                        scale=sig["scale"], persisted_surface=raw_detail)
        else:
            sig = None
            arrays = base.check_collection(con, row, geom, source, read)
        summary = {k:dict(dtype=v.dtype.str,shape=list(v.shape),byte_length=v.nbytes,
                          sha256=sha256(v.tobytes()).hexdigest()) for k,v in arrays.items()}
        head = (_history(con, row, record, position, before) if ident == OWNER else
                base.history(con, row, record, position))
        result.append(dict(uuid=ident,kind=kind,retired=False,record=record,
                           record_sha256=digest(record),meta_sha256=digest(meta),source=source,
                           coordinates=coord,geometry_revision=row["storage_ref"],arrays=summary,
                           geometry_attributes=geom["attributes"],signature=sig,object_revision=head,
                           persisted=raw,geometry_descriptor=descriptor,
                           reference=dict(store=position["store"],generation=generation,
                                          object=ident,version=row["version"]), **info))
        if ident == OWNER:
            result[-1]["mark_history"] = _evidence(before, result[-1])
            validate_transition(before, result[-1])
    require(sum(r["uuid"] == OWNER for r in result) == 1, "missing or ambiguous marked owner")
    n_surfaces = sum(r["kind"] == "surface" for r in result)
    require(len(result)-n_surfaces == pair_count, "collection inventory changed")
    versions = [r["record"]["version"] for r in result]
    counts = {
        "surfaces": n_surfaces, "geometry_revisions": len(result)+1,
        "geometry_chunks": len(verified), "geometry_revision_chunks": index_count,
        "object_versions": sum(versions), "object_revisions": sum(versions),
        "object_head_records": sum(v > 1 for v in versions),
    }
    for table, expected in counts.items():
        require(con.execute("SELECT count(*) FROM "+table).fetchone()[0] == expected,
                "extra or missing rows in "+table)
    return result
