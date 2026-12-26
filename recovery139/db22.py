"""Checked object readback for the PHerc. 139 schema-22 study stores only.

The caller supplies a query-only connection to a closed, isolated snapshot.
No source path in metadata is opened. Only unedited single-grid surfaces and
unannotated two-point collections from this study are supported.
"""

from collections import defaultdict
from hashlib import sha256
import json
import math
import re
from uuid import UUID

import numpy as np

from .inventory import canonical, digest, require, unique
from .surface_match import stored_signature


VOLUME = "20250728140407"
TILE = 128


def uid(raw):
    require(type(raw) is bytes and len(raw) == 16, "invalid stored UUID")
    return str(UUID(bytes=raw))


def parsed(raw):
    value = json.loads(raw, object_pairs_hook=unique)
    canonical(value)  # also reject nonfinite metadata
    return value


def stored(row):
    """Preserve opaque persisted columns, including nulls, on the private receipt."""
    return {name: (uid(v) if name.endswith("uuid") or name == "version_generation"
                   else v.hex()) if isinstance(v, bytes) else v for name, v in dict(row).items()}


def chunk(con, key, expected=None):
    require(isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key),
            "invalid chunk key")
    result = con.execute("SELECT data FROM geometry_chunks WHERE hash=?",
                         (bytes.fromhex(key),)).fetchone()
    require(result is not None, "geometry chunk missing")
    payload = result[0]
    require(isinstance(payload, bytes) and (expected is None or len(payload) == expected)
            and sha256(payload).hexdigest() == key, "geometry chunk length or SHA-256 mismatch")
    return payload


def grid(read, desc):
    require(set(desc) == {"shape", "byte_length", "dtype", "storage", "chunks"}
            and desc["storage"] == {"layout": "tiles", "version": 1, "tile_size": TILE}
            and desc["dtype"] == "<f4", "unexpected surface layout")
    h, w, d = desc["shape"]
    require(all(type(v) is int and v > 0 for v in (h,w,d)) and d == 3
            and h*w <= 2_000_000 and desc["byte_length"] == h*w*12, "unsupported XYZ grid")
    chunks = desc["chunks"]
    require(len(chunks) == ((h+TILE-1)//TILE)*((w+TILE-1)//TILE), "unexpected tile count")
    points = np.empty((h, w, 3), dtype="<f4")
    keys = iter(chunks)
    for y in range(0, h, TILE):
        rows = min(TILE, h-y)
        for x in range(0, w, TILE):
            cols = min(TILE, w-x)
            raw = read(next(keys), rows*cols*12)
            points[y:y+rows, x:x+cols] = np.frombuffer(raw, "<f4").reshape(rows,cols,3)
    return points


def flat(read, desc, dtype, shape):
    size = np.dtype(dtype).itemsize * math.prod(shape)
    require(set(desc) == {"shape", "byte_length", "dtype", "chunks"}
            and desc["shape"] == shape and desc["dtype"] == dtype
            and desc["byte_length"] == size and len(desc["chunks"]) == 1,
            "unsupported point-collection array")
    raw = read(desc["chunks"][0], size)
    return np.frombuffer(raw, dtype).reshape(shape)


def check_sequence(read, refs, ids):
    """Sequence-map leaf indices are relative to fixed blocks of 128 IDs."""
    require(set(refs) == {"allocated", "identities"}, "unexpected point sequence maps")
    for name, key in refs.items():
        table = parsed(read(key))
        expected = defaultdict(dict)
        for i, number in enumerate(ids.tolist()):
            page, offset = divmod(number, 128)
            expected[str(page)][str(offset)] = (
                True if name == "allocated" else
                {"row": i, "annotation": {"inline": {"wind_a": None}}})
        require(set(table) == set(expected), "unexpected point-ID page set")
        for page, leaf in table.items():
            require(canonical(parsed(read(leaf))) == canonical(expected[page]),
                    "point ID, order or annotation mismatch")


def check_collection(con, row, geom, src, read):
    arrays = geom["arrays"]
    require(set(arrays) == {"points", "point_ids"} and geom["attributes"] == {}
            and set(geom["sequences"]) == {"points"}, "unexpected point-collection payload")
    points = flat(read, arrays["points"], "<f8", [2, 3])
    ids = flat(read, arrays["point_ids"], "<i8", [2])
    require(np.isfinite(points).all() and (points >= 0).all()
            and np.all(ids >= 0) and ids[0] != ids[1], "invalid point data")
    check_sequence(read, geom["sequences"]["points"], ids)
    require(src.get("winding_is_absolute") is False
            and src.get("metadata", {}).get("winding_is_absolute") is False,
            "unexpected winding annotations")
    key = row["uuid"]
    binding = con.execute("SELECT * FROM source_collections WHERE object_uuid=?", (key,)).fetchone()
    require(binding is not None and binding["origin"] == src["origin"]
            and binding["collection_id"] == src["source_collection_id"]
            and uid(binding["revision_uuid"]) == row["storage_ref"],
            "source collection identity mismatch")
    pts = [tuple(r) for r in con.execute(
        "SELECT point_id, point_offset, origin FROM source_points WHERE object_uuid=? "
        "ORDER BY point_offset", (key,))]
    require(pts == [(n, i, src["origin"]) for i,n in enumerate(ids.tolist())],
            "source point registration mismatch")
    return {"points": points, "point_ids": ids}


def check_surface(con, row, geom, read):
    require(set(geom["arrays"]) == {"points"} and set(geom["attributes"]) == {"scale"},
            "unexpected mask, mark or extra channel")
    points = grid(read, geom["arrays"]["points"])
    signature = stored_signature(points, geom["attributes"]["scale"], {})
    detail = con.execute("SELECT * FROM surfaces WHERE object_id=?", (row["id"],)).fetchone()
    require(detail is not None, "missing surface details")
    scale = [detail["scale"],detail["scale_y"]]
    require(signature["scale"] == scale and signature["shape_yx"] ==
            [detail["grid_height"],detail["grid_width"]], "surface dimensions or scale mismatch")
    bbox = [detail["bbox_"+end+"_"+axis] for end in ("min","max") for axis in "xyz"]
    surface = dict(grid_height=detail["grid_height"], grid_width=detail["grid_width"],
                   scale=scale, area=detail["area"], bbox=bbox)
    return signature, surface, {"points":points}, stored(detail)


def geometry(con, obj):
    revision = obj["storage_ref"]
    require(str(UUID(revision)) == revision, "invalid geometry reference")
    key = UUID(revision).bytes
    rows = con.execute("SELECT * FROM geometry_revisions WHERE object_uuid=?",
                       (obj["uuid"],)).fetchall()
    require(len(rows) == 1, "missing geometry or edited geometry history")
    head = rows[0]
    require(head["uuid"] == key and head["parent_uuid"] is None and head["object_version"] == 1
            and head["manifest"] == obj["geometry_manifest"] and isinstance(head["manifest"], str)
            and sha256(head["manifest"].encode()).digest() == head["content_hash"]
            and head["content_hash"].hex() == obj["data_checksum"], "geometry head checksum mismatch")
    geom = parsed(head["manifest"])
    expected = {"arrays","attributes","coordinate_system","format_version","kind"}
    if obj["kind"] == "point_collection":
        expected.add("sequences")
    require(set(geom) == expected and geom["kind"] == obj["kind"]
            and geom["format_version"] == 1 and geom["coordinate_system"] == "source_xyz",
            "unexpected geometry descriptor")
    declared = [(name,i,k) for name in sorted(geom["arrays"])
                for i,k in enumerate(geom["arrays"][name]["chunks"])]
    indexed = [(row[0],row[1],row[2].hex()) for row in con.execute(
        "SELECT array_name,chunk_index,hash FROM geometry_revision_chunks "
        "WHERE revision_uuid=? ORDER BY array_name,chunk_index", (key,))]
    require(declared == indexed, "geometry chunk index disagrees with manifest")
    return geom, stored(head)


def history(con, row, record, position):
    """Allow link-only version bumps, validating the complete original record."""
    revisions = con.execute(
        "SELECT v.version,v.generation,v.commit_seq,r.* FROM object_versions v "
        "JOIN object_revisions r ON r.uuid=v.revision_uuid AND r.object_uuid=v.object_uuid "
        "WHERE v.object_uuid=? ORDER BY v.version", (row["uuid"],)).fetchall()
    require(len(revisions) == row["version"] > 0, "incomplete object revision chain")
    parent, last, state = None, 0, None
    for number,rev in enumerate(revisions,1):
        require(rev["version"] == number and uid(rev["generation"]) == position["generation"]
                and last < rev["commit_seq"] <= position["commit_sequence"]
                and rev["metadata_complete"] == 1 and rev["deleted"] == 0
                and rev["parent_uuid"] == parent and uid(rev["geometry_uuid"]) == row["storage_ref"],
                "inconsistent object revision, geometry or lifecycle")
        delta = parsed(rev["metadata_delta"])
        if number == 1:
            state = delta
            require(isinstance(state,dict), "invalid baseline metadata")
        else:
            require(isinstance(delta,list) and len(delta) == 2 and
                    {d["path"] for d in delta} == {"/commit_sequence","/version"}
                    and all(set(d) == {"op","path","value"} and d["op"] == "replace" for d in delta),
                    "object metadata edit requires separate review")
            for op in delta:
                state[op["path"][1:]] = op["value"]
        require(state["commit_sequence"] == rev["commit_seq"] and state["version"] == number,
                "recorded version or commit differs from the publication")
        parent, last = rev["uuid"], rev["commit_seq"]
    current = {k:v for k,v in record.items() if k != "version_store"}
    require(canonical(current) == canonical(state), "object metadata differs from history")
    head = con.execute("SELECT * FROM object_head_records WHERE object_uuid=?",
                       (row["uuid"],)).fetchone()
    require((head is not None) == (row["version"] > 1), "unexpected materialized head state")
    if head is not None:
        require(head["revision_uuid"] == parent and canonical(parsed(head["record"])) == canonical(current),
                "materialized head record mismatch")
    return uid(parent)


def check_source_index(con, n_pairs):
    """Villa creates the entire point source index lazily, even on schema 22."""
    tables = ("source_collections", "source_points", "source_identity_dirty")
    entries = list(con.execute(
        "SELECT name,type FROM sqlite_master WHERE lower(name) IN (?,?,?)", tables))
    if not entries and n_pairs == 0:
        return False
    require({(row[0],row[1]) for row in entries} == {(t,"table") for t in tables},
            "missing or inconsistent point-collection source index")
    for table, count in zip(tables, (n_pairs,2*n_pairs,0)):
        require(con.execute("SELECT count(*) FROM "+table).fetchone()[0] == count,
                "unexpected or dirty source index: "+table)
    return True


def objects(con, position):
    """Return checked object rows. Caller validates the snapshot scope and head set."""
    for table in ("geometry_deltas","geometry_current_chunks","geometry_materializations",
                  "object_tags","tracks","fibers"):
        require(con.execute("SELECT 1 FROM "+table+" LIMIT 1").fetchone() is None,
                "unsupported rows in "+table)
    manifest = con.execute("SELECT initial_generation FROM store_manifest WHERE singleton=1").fetchone()
    initial = uid(manifest[0])
    require(initial == position["generation"], "unsupported generation change")
    pair_count = con.execute("SELECT count(*) FROM objects WHERE kind='point_collection'").fetchone()[0]
    check_source_index(con, pair_count)
    verified = set()

    def read(key, expected=None):
        payload = chunk(con, key, expected)
        verified.add(key)
        return payload

    result = []
    index_count = 0
    for row in con.execute("SELECT * FROM objects ORDER BY uuid"):
        kind = row["kind"]
        require(kind in ("point_collection","surface") and row["state"] == 0
                and row["approval_state"] == "pending" and row["lifecycle_epoch"] == ""
                and row["storage_kind"] == "sqlite", "unsupported kind, lifecycle or storage")
        ident = uid(row["uuid"])
        generation = initial if row["version_generation"] is None else uid(row["version_generation"])
        require(generation == initial, "object generation mismatch")
        meta = parsed(row["meta"])
        coord = meta["coordinates"]
        source = meta.get("source", {})
        require(row["coordinate_volume"] == VOLUME and row["coordinate_scale"] == 1
                and coord["volume_uuid"] == VOLUME and type(coord["scale_factor"]) in (int,float)
                and coord["scale_factor"] == 1 and isinstance(source,dict), "invalid volume or scale")
        raw = stored(row)
        record = {k:v for k,v in raw.items() if k not in
                  {"id","state","geometry_manifest","coordinate_volume","coordinate_scale"}}
        record.update(retired=False, version_generation=generation, version_store=position["store"],
                      meta=meta,tags=[])
        geom, descriptor = geometry(con, row)
        index_count += sum(len(a["chunks"]) for a in geom["arrays"].values())
        info = {}
        if kind == "surface":
            sig, detail, arrays, raw_detail = check_surface(con, row, geom, read)
            record["surface"] = detail
            info.update(geometry_sha256=sig["geometry_sha256"], shape_yx=sig["shape_yx"],
                        xyz_count=int(np.count_nonzero(arrays["points"][...,2]>0)),
                        scale=sig["scale"], persisted_surface=raw_detail)
        else:
            sig = None
            arrays = check_collection(con, row, geom, source, read)
        summary = {k:dict(dtype=v.dtype.str,shape=list(v.shape),byte_length=v.nbytes,
                          sha256=sha256(v.tobytes()).hexdigest()) for k,v in arrays.items()}
        head = history(con,row,record,position)
        result.append(dict(uuid=ident,kind=kind,retired=False,record=record,
                           record_sha256=digest(record),meta_sha256=digest(meta),source=source,
                           coordinates=coord,geometry_revision=row["storage_ref"],arrays=summary,
                           geometry_attributes=geom["attributes"],signature=sig,object_revision=head,
                           persisted=raw,geometry_descriptor=descriptor,
                           reference=dict(store=position["store"],generation=generation,
                                          object=ident,version=row["version"]), **info))
    n_surfaces = sum(r["kind"] == "surface" for r in result)
    require(len(result)-n_surfaces == pair_count, "collection inventory changed")
    versions = [r["record"]["version"] for r in result]
    counts = {
        "surfaces": n_surfaces, "geometry_revisions": len(result),
        "geometry_chunks": len(verified), "geometry_revision_chunks": index_count,
        "object_versions": sum(versions), "object_revisions": sum(versions),
        "object_head_records": sum(v > 1 for v in versions),
    }
    for table, expected in counts.items():
        require(con.execute("SELECT count(*) FROM "+table).fetchone()[0] == expected,
                "extra or missing rows in "+table)
    return result
