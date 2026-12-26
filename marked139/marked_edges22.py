"""Point-only pins across the single marked edit in the PHerc. 139 replay.

Use only after marked_db22.objects has checked all chunks, object revisions,
grid descriptors and mark provenance on this same sealed schema-22 connection.
No database is opened here. Keep the original unmarked receipt for check_original.
No graph refresh, mask, metadata dependency or other edit is supported.
"""
from collections import Counter
from hashlib import sha256
from uuid import UUID

from recovery139 import edges22 as base
from recovery139.verify import canonical, inventory, require, surface


def _same(a, b):
    return canonical(a) == canonical(b)


def _marked(objects):
    targets = [r for r in objects if "mark" in r["arrays"]]
    counts = Counter(r["kind"] for r in objects)
    require(counts["surface"] in (1, 37) and counts["point_collection"] == 2423
            and len(counts) == 2 and len(targets) == 1 and targets[0]["kind"] == "surface",
            "expected one marked legacy grid and 2423 original point collections")
    obj = targets[0]
    sig = surface(obj)
    mark = obj["arrays"]["mark"]
    require(set(sig["channels"]) == {"mark"} and mark["dtype"] == "|u1"
            and mark["shape"] == sig["shape_yx"]
            and mark["byte_length"] == mark["shape"][0] * mark["shape"][1],
            "requires a single grayscale uint8 mark and no separate validity mask")
    return obj


def _pin_head(con, pos, obj):
    """Resolve the real pre-edit object head, proving its point dependencies first."""
    h = obj["mark_history"]
    ref = h["before_reference"]
    key = UUID(obj["uuid"]).bytes
    require(_same(ref, dict(store=pos["store"], generation=pos["generation"],
                            object=obj["uuid"], version=2))
            and _same(obj["reference"], dict(ref, version=3))
            and obj["object_revision"] == h["mark_object_revision"]
            and h["mark_version"] == 3 and h["mark_geometry_revision"] == obj["geometry_revision"]
            and h["before_commit_sequence"] + 1 == h["mark_commit_sequence"]
            == obj["record"]["commit_sequence"] <= pos["commit_sequence"],
            "requires the initial link commit and a single subsequent mark edit")
    rows = list(con.execute(
        "SELECT v.version,v.commit_seq,v.generation,r.* FROM object_versions v "
        "JOIN object_revisions r ON r.uuid=v.revision_uuid AND r.object_uuid=v.object_uuid "
        "WHERE v.object_uuid=? ORDER BY v.version", (key,)))
    require(len(rows) == 3 and [r["version"] for r in rows] == [1, 2, 3]
            and rows[0]["parent_uuid"] is None
            and rows[0]["geometry_uuid"] == rows[1]["geometry_uuid"]
            and rows[0]["commit_seq"] < rows[1]["commit_seq"]
            and all(base._id(r["generation"]) == pos["generation"]
                    and r["metadata_complete"] == 1 and r["deleted"] == 0 for r in rows),
            "unsupported surface revision chain")
    for i, prefix in ((1, "before"), (2, "mark")):
        r = rows[i]
        require(r["parent_uuid"] == rows[i-1]["uuid"]
                and base._id(r["uuid"]) == h[prefix+"_object_revision"]
                and base._id(r["geometry_uuid"]) == h[prefix+"_geometry_revision"]
                and r["commit_seq"] == h[prefix+"_commit_sequence"],
                "historical pin and marked revision disagree")
    geom = list(con.execute(
        "SELECT * FROM geometry_revisions WHERE object_uuid=? ORDER BY object_version", (key,)))
    require(len(geom) == 2 and geom[0]["parent_uuid"] is None
            and geom[1]["parent_uuid"] == geom[0]["uuid"]
            and [g["object_version"] for g in geom] == [1, 3]
            and [g["uuid"] for g in geom] == [rows[1]["geometry_uuid"], rows[2]["geometry_uuid"]]
            and all(sha256(g["manifest"].encode()).digest() == g["content_hash"] for g in geom),
            "missing or mismatched parent and child geometries")
    old, now = (base._json(g["manifest"]) for g in geom)
    require(set(old) == {"kind", "format_version", "coordinate_system", "attributes", "arrays"}
            and old["kind"] == "surface" and set(old["arrays"]) == {"points"}
            and set(now["arrays"]) == {"points", "mark"}
            and "source_revision" not in old["arrays"]["points"]
            and "source_revision" not in now["arrays"]["mark"],
            "unsupported grid, mask or unrelated channel")
    # Villa 54e1f07 Dependencies.hpp 217-271. For these explicit point anchors,
    # no metadata keys or channels are named. Matching attributes, origin,
    # validity and the entire points fingerprint suffice. source_revision is
    # excluded by Villa, but here must identify the exact parent.
    pts = dict(old["arrays"]["points"], source_revision=h["before_geometry_revision"])
    require(_same(now, dict(old, arrays={"points": pts, "mark": now["arrays"]["mark"]}))
            and pts["shape"] == [*obj["signature"]["shape_yx"], 3]
            and pts["dtype"] == "<f4"
            and _same(now["attributes"], obj["geometry_attributes"]),
            "mark edit changed geometry, validity, origin or point dependencies")
    # Return only fields needed by the ordinary reader to validate historical
    # pins. Never modify or replace an object in the actual inventory.
    return dict(uuid=obj["uuid"], retired=False, kind="surface", reference=ref,
                geometry_revision=h["before_geometry_revision"],
                signature=dict(shape_yx=pts["shape"][:2]))


def _contacts(links, selected, pcls, commit):
    require(len(links) == 51, "expected the original 51 pending contacts")
    occupied = Counter()
    for row in links:
        record = row["record"]
        require(selected["uuid"] in (row["a"], row["b"])
                and row["applicable"] is True and record["approval_state"] == "pending"
                and row["kind"] == "point-surface" and record["version"] == 1
                and record["commit_sequence"] == commit,
                "unexpected contact owner, state or revision")
        for side in ("a", "b"):
            obj = selected if row[side] == selected["uuid"] else pcls[row[side]]
            anchor = record[side+"_anchor"]
            require(set(anchor) == {"points", "position"}
                    and _same(row[side+"_reference"], obj["reference"])
                    and row[side+"_geometry_revision"] == obj["geometry_revision"]
                    and obj["reference"]["version"] == 2,
                    "unsupported dependency or changed contact pin")
            if obj["kind"] == "point_collection":
                occupied[obj["uuid"]] += 1
    require(Counter(occupied.values()) == {1: 25, 2: 13}
            and set(occupied) == {k for k, r in pcls.items() if r["reference"]["version"] == 2}
            and all(r["reference"]["version"] in (1, 2) for r in pcls.values()),
            "unexpected point collection coverage")


def edges(con, position, objects):
    """Validate applicability and return unchanged SQL evidence for the old graph."""
    obj = _marked(objects)
    selected = _pin_head(con, position, obj)
    for table, count in (("edges", 51), ("relationship_versions", 51),
                         ("relationship_revisions", 51), ("object_relationship_heads", 102)):
        require(con.execute("SELECT count(*) FROM "+table).fetchone()[0] == count,
                "unexpected extra or missing contact history")
    # Validate the unchanged graph at its original endpoint cut. The sole
    # subsequent endpoint edit is already proven point-equivalent above.
    heads = [selected if r is obj else r for r in objects]
    links = base.edges(con, position, heads)
    pcls = {r["uuid"]: r for r in objects if r["kind"] == "point_collection"}
    _contacts(links, selected, pcls, obj["mark_history"]["before_commit_sequence"])
    return links


def check_original(unmarked, marked):
    """Compare trusted v1 pre-mark and marked pre-retry inventories, never a refresh.

    This separate check binds the graph to the original. Ordinary verify.verify
    still compares the marked pre-retry and post-retry receipts in full.
    """
    old, prior = inventory(unmarked)
    new, links = inventory(marked)
    require(len(old) == len(new) == 2424 and old.keys() == new.keys()
            and unmarked["namespace"] == marked["namespace"]
            and unmarked["stage_sha256"] == marked["stage_sha256"]
            and unmarked["snapshot_sha256"] != marked["snapshot_sha256"],
            "not the same fixture immediately before and after the single edit")
    obj = _marked(new.values())
    prev = old[obj["uuid"]]
    h = obj["mark_history"]
    require(_same(unmarked["position"], dict(marked["position"],
                                            commit_sequence=h["before_commit_sequence"]))
            and marked["position"]["commit_sequence"] == h["mark_commit_sequence"]
            == h["before_commit_sequence"] + 1
            and prev["record"]["commit_sequence"] == h["before_commit_sequence"]
            and _same(prev["reference"], h["before_reference"])
            and prev["object_revision"] == h["before_object_revision"]
            and prev["record_sha256"] == h["before_record_sha256"]
            and prev["geometry_revision"] == h["before_geometry_revision"]
            and _same(prev["signature"], dict(obj["signature"], channels={}))
            and _same(prev["arrays"], {"points": obj["arrays"]["points"]}),
            "marked history differs from trusted pre-mark surface")
    pcls = {k:r for k,r in old.items() if r["kind"] == "point_collection"}
    require(len(pcls) == 2423 and all(_same(r, new[k]) for k,r in pcls.items()),
            "collection changed while marking")
    _contacts(list(links.values()), prev, pcls, h["before_commit_sequence"])
    require(_same(prior, links), "raw pre-mark contacts, pins or revisions changed")
    return dict(preserved_point_collections=len(pcls), preserved_relationships=len(links),
                preserved_original_surface_pins=len(links))
