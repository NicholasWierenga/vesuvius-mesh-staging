"""Synthetic geometry rows for the three-map w00 storage profile.

Only the array names and sizes model the earlier public report. Every sample
is a generated constant. No SQLite files, original XYZ or ink images are read.
"""
from hashlib import sha256
import json
from struct import pack, unpack
from uuid import UUID

import pytest

from ink_owner import ink_history as reader


A = "ink_ink9um_s43"
REV = "ink_ink9um_s43_reverse"
B = "ink_reader_v3"
TWO = (A, B)
THREE = (A, REV, B)


class Rows(list):
    def fetchmany(self, n):
        return self[:n]


class Stored:
    """Return separate manifest, declared local index and content-addressed bytes."""

    def __init__(self):
        self.chunks, self.arrays, self.pins = {}, {}, {}
        for name, sample in (("points", pack("<fff", 1, 2, 3)), (A,b"A"), (REV,b"R"), (B,b"B")):
            xyz = name == "points"
            h,w = (211,238) if xyz else (4220,4760)
            self.pins[name] = sha256(sample * (h*w)).hexdigest()
            keys = []
            for y in range(0,h,128):
                for x in range(0,w,128):
                    raw = sample * (min(128,h-y)*min(128,w-x))
                    key = sha256(raw).digest()
                    self.chunks[key] = raw
                    keys.append(key.hex())
            self.arrays[name] = dict(chunks=keys, shape=[h,w,3] if xyz else [h,w],
                                     dtype="<f4" if xyz else "|u1", byte_length=h*w*len(sample),
                                     storage=dict(version=1, layout="tiles", tile_size=128))

    def present(self, names, indexed):
        key = UUID(reader.W00_OWNER).bytes
        ref = UUID("00000000-0000-4000-8000-000000000001")
        arrays = {name:self.arrays[name] for name in ("points", *names)}
        text = json.dumps(dict(kind="surface", coordinate_system="source_xyz", format_version=1,
                               attributes=dict(scale=[.05,.05]), arrays=arrays), sort_keys=True)
        # Recompute both stored hashes, even when the declared roster changes.
        digest = sha256(text.encode())
        self.head = dict(uuid=ref.bytes, object_uuid=key, object_version=1, parent_uuid=None,
                         manifest=text, content_hash=digest.digest())
        self.index = [(name,i,bytes.fromhex(k)) for name in sorted(("points", *indexed))
                      for i,k in enumerate(self.arrays[name]["chunks"])]
        return dict(uuid=key, name=reader.TITLES[reader.W00_OWNER], storage_ref=str(ref),
                    meta='{"source":{"segment_ink_source_uuid":"output_tifxyz"}}',
                    geometry_manifest=text, data_checksum=digest.hexdigest())

    def execute(self, sql, params):
        if "FROM geometry_revisions WHERE" in sql:
            assert params == (self.head["object_uuid"],)
            return Rows([self.head])
        if "FROM geometry_revision_chunks WHERE" in sql:
            assert params == (self.head["uuid"],)
            return Rows(self.index)
        assert "FROM geometry_chunks WHERE" in sql
        return Rows([(self.chunks[params[0]],)])


def test_unchanged_owner_and_recomputed_manifest_hashes_are_not_channel_evidence(monkeypatch):
    db = Stored()
    monkeypatch.setattr(reader, "XYZ_SHA256", db.pins["points"])
    scale = unpack("<f", pack("<f", .05))[0]
    detail = dict(grid_height=211, grid_width=238, scale=scale, scale_y=scale)
    pins = {name:db.pins[name] for name in TWO}
    approved = db.present(TWO, TWO)
    assert reader._ink_geometry(db, approved, detail, {}, pins)[1] == 4 + 2*1254

    for named, indexed, reason in (
        (THREE, THREE, "wrong channel set"),
        ((A, REV), (A, REV), "wrong channel set"),  # still two channels
        (TWO, THREE, "does not index exactly"),     # absent from the manifest
    ):
        current = db.present(named, indexed)
        for key in ("uuid","name","meta","storage_ref"):
            assert current[key] == approved[key]
        assert current["data_checksum"] == db.head["content_hash"].hex()
        with pytest.raises(ValueError, match=reason):
            reader._ink_geometry(db, current, detail, {}, pins)

    # Even a new receipt authenticating all three names stays outside this scope.
    with pytest.raises(ValueError, match="one or two"):
        reader.check_expected({reader.W00_OWNER:{name:db.pins[name] for name in THREE}})
