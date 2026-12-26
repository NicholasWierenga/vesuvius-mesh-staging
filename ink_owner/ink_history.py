"""Read the initial PHerc.841 w00 ink owner on a closed Villa 54e1f07 copy.

The earlier helper's UUID depends on the *original* mesh directory. The native
object title is the stem of the helper output. This validator accepts no later
channel publications, annotations, links, masks, replacements or hidden owners.
An independent source/XYZ comparison and a native export check are still needed.
"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
import struct
from uuid import UUID, uuid5

from mesh_reuse import exact_coverage as base


VOLUME = "20250821151531"
MESH = "20260220213127-on-20250821151531-9.366um.tifxyz"
HELPER_NAMESPACE = UUID("6f0c1d52-3b1e-5e7a-9f43-5e9a1c0b7d21")
OWNER = str(uuid5(HELPER_NAMESPACE, "mesh/"+MESH+"/output_tifxyz"))
W00_OWNER = str(uuid5(HELPER_NAMESPACE, "PHerc0841_w00/20260220213127-w00/output_tifxyz"))
TITLE = Path(MESH).stem
TITLES = {OWNER: TITLE, W00_OWNER: "20260220213127-w00-store"}
XYZ_SHA256 = "31eb2514548e0ef91f610bca909e951f59b7155722b822530d34d39d827b6943"
GRID = (211, 238)
SHAPE = (4220, 4760)
TILE = 128
_require, _one = base._require, base._one


def check_expected(expected):
    _require(type(expected) is dict and len(expected) == 1 and set(expected) <= TITLES.keys(),
             "expected one registered w00 helper owner")
    owner, names = next(iter(expected.items()))
    _require(type(names) is dict and 1 <= len(names) <= 2, "require one or two earlier channels")
    for name, value in names.items():
        _require(type(name) is str and len(name) <= 64 and
                 re.fullmatch(r"ink(?:_[a-z0-9_]*[a-z0-9])?", name), "unsupported ink channel name")
        _require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value), "bad decoded uint8 digest")
    return owner, dict(names)


def _tiles(c, desc, shape, dtype, stride, seen, expected):
    """Read original storage tiles and hash logical rows without materializing the full plane."""
    h,w = shape[:2]
    keys = desc["chunks"]
    _require(type(keys) is list and len(keys) == ((h+127)//128)*((w+127)//128), "wrong tile count")
    base._same(desc, dict(shape=list(shape), dtype=dtype, byte_length=h*w*stride,
                          storage=dict(version=1, layout="tiles", tile_size=TILE), chunks=keys),
               "unexpected storage layout, shape or dtype")
    result = []
    decoded = sha256()
    for y in range(0,h,TILE):
        rows = min(TILE,h-y)
        stripe = bytearray(rows*w*stride)
        for x in range(0,w,TILE):
            key = keys[len(result)]
            _require(type(key) is str and re.fullmatch("[0-9a-f]{64}",key), "bad tile hash")
            hashed = bytes.fromhex(key)
            width = min(TILE,w-x)*stride
            raw = _one(c, "SELECT data FROM geometry_chunks WHERE hash=?", (hashed,))[0]
            _require(type(raw) is bytes and len(raw) == rows*width and sha256(raw).digest() == hashed,
                     "missing, truncated or corrupt tile")
            seen[hashed] = len(raw)
            result.append(hashed)
            for row in range(rows):
                start = (row*w+x)*stride
                stripe[start:start+width] = raw[row*width:(row+1)*width]
        decoded.update(stripe)
    _require(decoded.hexdigest() == expected, "stored array does not match its decoded digest")
    return result


def check_plane(c, desc, digest, seen):
    _require(type(digest) is str and re.fullmatch("[0-9a-f]{64}",digest), "bad plane digest")
    return _tiles(c, desc, SHAPE, "|u1", 1, seen, digest)


def _ink_geometry(c, row, detail, seen, channels):
    _require((detail["grid_height"],detail["grid_width"]) == GRID, "wrong w00 XYZ grid")
    g = _one(c, "SELECT * FROM geometry_revisions WHERE object_uuid=?", (row["uuid"],))
    text = g["manifest"]
    _require(g["parent_uuid"] is None and g["object_version"] == 1 and
             base._id(g["uuid"]) == row["storage_ref"] and text == row["geometry_manifest"] and
             sha256(text.encode()).digest() == g["content_hash"] and
             g["content_hash"].hex() == row["data_checksum"], "wrong geometry head")
    manifest = base._json(text)
    arrays = manifest["arrays"]
    scale = manifest["attributes"]["scale"]
    base._same(manifest, dict(format_version=1, coordinate_system="source_xyz", kind="surface",
                              attributes=dict(scale=scale), arrays=arrays), "unexpected manifest")
    _require(scale == [0.05, 0.05] and struct.unpack("<ff", struct.pack("<ff", *scale)) == (detail["scale"],detail["scale_y"]),
             "wrong scale")
    _require(type(arrays) is dict and set(arrays) == {"points",*channels}, "wrong channel set")
    declared = []
    for name, desc in sorted(arrays.items()):
        keys = (_tiles(c, desc, (*GRID,3), "<f4", 12, seen, XYZ_SHA256) if name == "points"
                else check_plane(c, desc, channels[name], seen))
        declared.extend((name,i,k) for i,k in enumerate(keys))
    actual = [tuple(r) for r in c.execute(
        "SELECT array_name,chunk_index,hash FROM geometry_revision_chunks "
        "WHERE revision_uuid=? ORDER BY array_name,chunk_index", (g["uuid"],))]
    _require(declared == actual, "geometry revision does not index exactly the declared tiles")
    return manifest, len(declared)


def _read(c, owner, channels):
    pos = base._position(c)
    seen, names, result = {}, set(), []
    time = slots = 0
    for seq, row in enumerate(c.execute("SELECT * FROM objects ORDER BY commit_sequence"), 1):
        _require(row["id"] == seq == row["commit_sequence"], "missing or repeated object or commit ID")
        detail = _one(c, "SELECT * FROM surfaces WHERE object_id=?", (seq,))
        rec = base._record(row, detail, pos)
        title = rec["name"]
        _require(title.casefold() not in names, "ambiguous native title")
        names.add(title.casefold())
        meta = rec["meta"]
        frame, source = meta["coordinates"], meta["source"]
        _require(frame == dict(volume_uuid=VOLUME, scale_factor=1), "expected the original PHerc.841 frame")
        ref, rev, time = base._publication(c, row, pos, rec, time)
        if rec["uuid"] == owner:
            # source.stem() drops the whole .tifxyz-store extension. For the
            # extensionless w00 input, the literal -store suffix survives.
            _require(seq == 1 and title == TITLES[owner] and source == {"segment_ink_source_uuid":"output_tifxyz"},
                     "wrong initial helper owner, title or source")
            geom, count = _ink_geometry(c, row, detail, seen, channels)
        else:
            geom, count = base._geometry(c, row, detail, seen)
            _require(rec["uuid"] not in TITLES and source == {} and set(geom["arrays"]) == {"points"},
                     "unexpected additional owner or channel")
        slots += count
        rec["version_store"] = pos["store"]
        result.append(dict(id=seq, uuid=rec["uuid"], kind="surface", name=title, record=rec,
                           reference=ref, object_revision=rev, geometry_revision=row["storage_ref"],
                           geometry_manifest=geom, manifest_sha256=row["data_checksum"],
                           source=source, coordinates=frame, channels=sorted(set(geom["arrays"])-{"points"})))
    _require(len(result) == pos["commit_sequence"] and result[0]["uuid"] == owner, "missing initial owner")
    base._count(c, "geometry_revision_chunks", slots)
    base._count(c, "geometry_chunks", len(seen))
    return dict(position=pos, objects=result)


def verify_initial_ink(db, expected):
    """Require {owner_uuid: {exact_channel_name: trusted_decoded_uint8_sha256}}.

    Pin snapshot_sha256 separately. Other objects must be bare creations and
    their exact identities and XYZ must also be checked against the batch.
    """
    owner, channels = check_expected(expected)
    path = Path.cwd() / Path(db)
    try:
        initial = base._stat(path)
        checksum = base._hash(path)
        _require(base._stat(path) == initial, "copy changed during hashing")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as c:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("PRAGMA query_only=ON")
            c.execute("PRAGMA temp_store=MEMORY")
            report = _read(c, owner, channels)
        _require(base._stat(path) == initial and base._hash(path) == checksum and base._stat(path) == initial,
                 "copy changed during inventory")
        return dict(snapshot_sha256=checksum, **report)
    except (sqlite3.DatabaseError, OSError, KeyError, TypeError, IndexError, AttributeError,
            OverflowError, RecursionError, struct.error) as exc:
        raise ValueError("unsupported closed w00 surface snapshot") from exc
