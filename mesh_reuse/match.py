"""Reconcile complete, authenticated folder batches against unedited native exports."""
import re
import unicodedata
from uuid import UUID, uuid5

import stage_tifxyz as stage
from .common import approved_mark, check_file, pin, require
from .surface_witness import _folder, _surface, compare_export


def _source(folder, key, volume, marked=None):
    """Authenticate every incoming mesh, including ones absent from the store."""
    root = _folder(folder, marked is not None, set())
    meta, sig, _ = _surface(root, key, volume, False, marked)
    require(meta["uuid"] == key and "uuid_derivation" not in meta
            and meta.get("name", folder.stem) == folder.stem,
            "unsupported name or embedded identity in "+folder.name)
    normalized = unicodedata.normalize("NFKC", folder.name).casefold()
    hints = re.findall(r"-on-([0-9]{14})(?=$|[-_.])", normalized)
    require(normalized.count("-on-") == len(hints), "malformed target volume in "+folder.name)
    require(hints == [volume] or (not hints and "coordinates" in meta),
            "need a single matching target-volume suffix or explicit coordinates in "+folder.name)
    return meta, sig


def _read_prior(root, sha, namespace, volume, current, staged, mark_owner, mark_sha256, segment_parent):
    if root is None:
        require(sha is None and mark_owner is None and segment_parent is None, "a mark needs a pinned earlier canonical stage")
        return {}
    raw = check_file(root/"staging.json").read_bytes()
    require(stage.sha(raw) == pin(sha), "wrong prior manifest")
    doc = stage.parse(raw)
    require(set(doc) == {"namespace", "schema_version", "surfaces"}
            and doc["namespace"] == namespace and type(doc["schema_version"]) is int
            and doc["schema_version"] == 1 and doc["surfaces"],
            "different earlier namespace or format")
    stage.check_prior([], doc)
    result = {}
    for row in doc["surfaces"]:
        name, uid = row["folder"], row["uuid"]
        require(name in current and set(row) == set(current[name])
                and row["action"] == "preserved" and row["source_uuid"] == uid
                and row["original_meta_sha256"] == row["files"]["meta.json"],
                "earlier stage must declare the original canonical owners for this exact batch")
        requested = current[name]
        require(requested["action"] == "derived" or requested["uuid"] == uid,
                "two genuine canonical identities for "+name)
        require(all(row[k] == requested[k] for k in ("geometry_sha256", "shape_yx", "xyz_count"))
                and all(row["files"][k+".tif"] == requested["files"][k+".tif"] for k in "xyz"),
                "previous mesh bytes or orientation changed for "+name)
        result[name] = row
    stage.check_tree(root, doc)
    saw_segment = False
    for name, row in result.items():
        uid = row["uuid"]
        mark = mark_sha256 if uid == mark_owner else None
        _source(root/name, uid, volume, mark)
        now = stage.parse((staged/name/"meta.json").read_bytes())
        then = stage.parse((root/name/"meta.json").read_bytes())
        expected = dict(now, uuid=uid)
        if "segment_ink_source_uuid" in then:
            # Kwon, segment_ink.py at a82f795. Verify the earlier folder binding.
            src = current[name]["source_uuid"]
            require(segment_parent is not None and current[name]["action"] == "derived"
                    and re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,79}", segment_parent)
                    and uid == str(uuid5(UUID("6f0c1d52-3b1e-5e7a-9f43-5e9a1c0b7d21"),
                                         segment_parent+"/"+name+"/"+src)),
                    "cannot confirm segment_ink origin for "+name)
            expected["segment_ink_source_uuid"] = src
            result[name] = dict(row, segment_origin=src)
            saw_segment = True
        require(stage.manifest_bytes(then) == stage.manifest_bytes(expected),
                "earlier metadata differs beyond the registered owner for "+name)
    require(saw_segment == (segment_parent is not None), "unexpected segment parent")
    return result


def batches(originals, staged, namespace, volume, manifest_sha256, *, prior=None,
            prior_sha256=None, mark_owner=None, mark_sha256=None, segment_parent=None):
    """Rebuild the stage from the ordinary originals and verify independently kept pins."""
    approved_mark(mark_owner, mark_sha256)
    require(isinstance(volume, str) and re.fullmatch("[0-9]{14}", volume), "expected a level-zero volume ID")
    ns = stage.checked_uuid(namespace)
    require(stage.file_hash(check_file(staged/"staging.json")) == pin(manifest_sha256),
            "fresh stage manifest changed")
    doc, _ = stage.plan(originals, ns, ())
    stage.check_prior([], doc)
    stage.check_tree(staged, doc)
    require(stage.sha(stage.manifest_bytes(doc)) == manifest_sha256,
            "source/stage differs from the approved namespace or manifest")
    rows = {r["folder"]:r for r in doc["surfaces"]}
    require(any(r["action"] == "derived" for r in rows.values()),
            "all-canonical requests provide no independent namespace check")
    signatures = {}
    for name, row in rows.items():
        meta, sig = _source(staged/name, row["uuid"], volume)
        require("segment_ink_source_uuid" not in meta, "use earlier segment_ink copies as prior only")
        require(sig["geometry_sha256"] == row["geometry_sha256"] and sig["shape_yx"] == row["shape_yx"],
                "unconfirmed requested geometry "+name)
        signatures[name] = sig
    previous = _read_prior(prior, prior_sha256, namespace, volume, rows, staged, mark_owner, mark_sha256,
                           segment_parent)
    require(mark_owner is None or mark_owner in {r["uuid"] for r in previous.values()},
            "mark owner absent from the earlier canonical stage")
    return dict(doc=doc, prior=previous, rows=rows, signatures=signatures, namespace=namespace,
                volume=volume, originals=originals, staged=staged, prior_root=prior,
                mark_owner=mark_owner, mark_sha256=mark_sha256)


def identity(obj, row, prior, namespace):
    """A new canonical request may never silently replace an earlier owner."""
    uid, intended, source = obj["uuid"], row["uuid"], obj["source"]
    if row["action"] == "derived":
        require(row["source_uuid"] == stage.PLACEHOLDER
                and intended == str(uuid5(stage.checked_uuid(namespace), "patch:"+row["folder"])),
                "unexpected identity derivation")
    else:
        require(row["action"] == "preserved" and intended == row["source_uuid"],
                "unexpected canonical source")
    if prior is not None:
        require(prior["folder"] == row["folder"] and prior["action"] == "preserved"
                and uid == prior["uuid"] == prior["source_uuid"]
                and source == ({"segment_ink_source_uuid":stage.PLACEHOLDER} if
                               prior.get("segment_origin") == stage.PLACEHOLDER else {})
                and (row["action"] == "derived" or intended == uid), "earlier canonical identity is missing or changed")
        return "prior-canonical"
    if uid == intended and source == {}:
        return "staged"
    require(row["action"] == "derived", "unresolved canonical owner")
    key = "patch:"+row["folder"]
    derivation = dict(namespace=namespace, name=key)
    if source == {"uuid_derivation":derivation} and uid == intended:
        return "folder-key"
    if source.get("uuid_derivation", {}).get("name") == "patch:"+stage.PLACEHOLDER:
        raise ValueError("a shared placeholder cannot establish the original literal folder name")
    raise ValueError("owner lacks matching native derivation or prior canonical receipt")


def select(target, bundle, capture):
    rows, previous, ns = target["rows"], target["prior"], target["namespace"]
    reserved = {r["uuid"]:name for name,r in rows.items()}
    actual = {r["uuid"] for r in capture["objects"]}
    retained = {}
    for obj in capture["objects"]:
        uid, name = obj["uuid"], obj["name"]+".tifxyz"
        require(name in rows and name not in retained, "unaccounted or repeated native title "+name)
        row, earlier = rows[name], previous.get(name)
        try:
            reason = identity(obj, row, earlier, ns)
        except ValueError as e:
            raise ValueError(name+": "+str(e)) from e
        require(reserved.get(uid, name) == name and (uid == row["uuid"] or row["uuid"] not in actual),
                "duplicate or occupied planned identity for "+name)
        owner = target["mark_owner"]
        mark = target["mark_sha256"] if uid == owner else None
        require(obj["mark_sha256"] == mark and obj["channels"] == ([] if mark is None else ["mark"]),
                "unexpected stored channels on "+name)
        src = (target["prior_root"] if earlier else target["originals"])/name
        witness = src/"mark.tif" if mark else None
        sig = compare_export(bundle/(uid+".tifxyz"), src, expected_uuid=uid, volume_uuid=target["volume"],
                             synthetic_witness=witness, mark_sha256=mark)
        desired = target["signatures"][name]
        require(type(obj["coordinates"]["scale_factor"]) in (float, int)
                and obj["coordinates"] == dict(volume_uuid=target["volume"], scale_factor=1)
                and sig["uuid_derivation"] == obj["source"].get("uuid_derivation")
                and sig["name"] == obj["name"] and obj["signature"] == desired
                and {k:sig[k] for k in desired} == desired, "stored surface or provenance differs for "+name)
        retained[name] = dict(folder=name, owner=uid, proposed_uuid=row["uuid"], reason=reason,
                              object_revision=obj["object_revision"], geometry_revision=obj["geometry_revision"],
                              ordered_xyz_sha256=sig["ordered_xyz_sha256"], mark_sha256=mark,
                              mark_nonzero=sig["mark_nonzero"], source=obj["source"])
    require(set(previous) <= set(retained), "an earlier registered owner is absent from the complete capture")
    missing = [dict(folder=name, uuid=r["uuid"], files=r["files"]) for name,r in rows.items()
               if name not in retained]
    return [retained[k] for k in sorted(retained)], missing

