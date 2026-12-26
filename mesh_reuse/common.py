"""Utilities for closed, private, quiescent trees. No overwrite fallback."""
import ctypes
import os
import re
import sys

import stage_tifxyz as stage


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pin(s):
    require(type(s) is str and re.fullmatch("[a-f0-9]{64}", s), "expected lowercase SHA-256")
    return s


def check_file(p):
    p = stage.checked_path(p.parent)/p.name
    stage.check_kind(p, directory=False)
    require(p.stat().st_nlink == 1, "expected an independent file")
    return p


def independent(*paths):
    for i, p in enumerate(paths):
        for q in paths[i+1:]:
            require(not p.is_relative_to(q) and not q.is_relative_to(p), "overlapping input or output paths")


def publish(src, dest):
    """Require an atomic, no-replace directory move on the same filesystem."""
    require(not os.path.lexists(dest), "destination appeared during preparation")
    if sys.platform == "win32":
        src.rename(dest)
        return
    require(sys.platform == "linux", "use native Linux storage for atomic publication")
    move = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    require(move is not None, "atomic no-replace rename unavailable")
    move.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    move.restype = ctypes.c_int
    # AT_FDCWD and RENAME_NOREPLACE, with no unsafe fallback.
    if move(-100, os.fsencode(src), -100, os.fsencode(dest), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(dest))


def write_new(path, raw):
    with path.open("xb") as f:
        f.write(raw)


def hashes(folder):
    return {name:stage.file_hash(check_file(path))
            for name,path in stage.entries(folder, surfaces=False).items()}


def approved_mark(owner, digest):
    if owner is None and digest is None:
        return
    require(owner is not None and digest is not None, "supply both mark owner and decoded SHA-256")
    stage.checked_uuid(owner)
    pin(digest)


def checked_bundle(root, receipt_sha, snapshot_sha):
    """Authenticate via an independently retained capture digest, never a local listing."""
    root = stage.checked_path(root)
    raw = check_file(root/"capture.json").read_bytes()
    require(stage.sha(raw) == pin(receipt_sha), "changed or untrusted capture receipt")
    doc = stage.parse(raw)
    require(doc["format"] == "surface-v1-villa-54e1f07" and doc["snapshot_sha256"] == pin(snapshot_sha),
            "unexpected snapshot or capture format")
    names = {"capture.json"}
    require(type(doc["position"]["commit_sequence"]) is int and 0 < len(doc["objects"]) == doc["position"]["commit_sequence"], "incomplete capture")
    for index, obj in enumerate(doc["objects"], 1):
        uid = str(stage.checked_uuid(obj["uuid"]))
        expected = dict(store=doc["position"]["store"], generation=doc["position"]["generation"],
                        object=uid, version=1)
        require(type(obj["id"]) is int and obj["id"] == index
                and stage.manifest_bytes(obj["reference"]) == stage.manifest_bytes(expected),
                "capture version reference or sequence differs")
        name = uid+".tifxyz"
        require(name not in names, "repeated owner in export")
        names.add(name)
        require(hashes(stage.checked_path(root/name)) == obj["export_files"], "changed native export "+uid)
    require({f.name for f in root.iterdir()} == names, "unaccounted or missing native exports")
    return doc

