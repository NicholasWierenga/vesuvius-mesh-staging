"""Offline synthetic negative controls for recovery139.db22. No database or files."""
from hashlib import sha256
import json

import numpy as np
import pytest

from recovery139 import db22


class BlobReader:
    def __init__(self):
        self.payloads = {}

    def put(self, payload):
        key = sha256(payload).hexdigest()
        self.payloads[bytes.fromhex(key)] = payload
        return key

    def encode(self, obj):
        return self.put(json.dumps(obj).encode())

    def execute(self, sql, args):
        assert sql == "SELECT data FROM geometry_chunks WHERE hash=?"
        key, = args
        value = self.payloads.get(key)
        class Row:
            def fetchone(self):
                return None if value is None else (value,)
        return Row()

    def read(self, key, expected=None):
        return db22.chunk(self, key, expected)


def test_tile_order_and_invalid_payloads():
    chunks = BlobReader()
    grid = np.arange(129 * 131 * 3, dtype="<f4").reshape(129, 131, 3)
    keys = [chunks.put(grid[y:y+128, x:x+128].tobytes())
            for y in (0, 128) for x in (0, 128)]
    desc = {"dtype": "<f4", "shape": [129, 131, 3], "byte_length": grid.nbytes,
            "storage": {"layout": "tiles", "version": 1, "tile_size": 128},
            "chunks": keys}
    assert np.array_equal(db22.grid(chunks.read, desc), grid)
    with pytest.raises(ValueError, match="tile count"):
        db22.grid(chunks.read, dict(desc, chunks=keys[:-1]))
    key = bytes.fromhex(keys[-1])
    original = chunks.payloads[key]
    chunks.payloads[key] = bytes([original[0] ^ 1]) + original[1:]
    with pytest.raises(ValueError, match="SHA-256"):
        db22.grid(chunks.read, desc)
    del chunks.payloads[key]
    with pytest.raises(ValueError, match="missing"):
        db22.grid(chunks.read, desc)


@pytest.mark.parametrize("extra", ["valid", "mark", "mask"])
def test_channel_refusal_before_read(extra):
    geom = {"arrays": {"points": {}, extra: {}}, "attributes": {"scale": [1, 1]}}
    with pytest.raises(ValueError, match="extra channel"):
        db22.check_surface(None, None, geom, None)


def test_point_registration_and_annotations():
    chunks = BlobReader()
    ids = np.array([127, 128], dtype="<i8")
    leaves = [{"127": {"row": 0, "annotation": {"inline": {"wind_a": None}}}},
              {"0": {"row": 1, "annotation": {"inline": {"wind_a": None}}}}]
    allocated = chunks.encode({"0": chunks.encode({"127": True}),
                               "1": chunks.encode({"0": True})})

    def verify():
        refs = {"allocated": allocated, "identities": chunks.encode(
            {"0": chunks.encode(leaves[0]), "1": chunks.encode(leaves[1])})}
        db22.check_sequence(chunks.read, refs, ids)

    verify()
    entry = leaves[0]["127"]
    entry["row"] = 1
    with pytest.raises(ValueError, match="order or annotation"):
        verify()
    entry["row"] = 0
    entry["annotation"]["inline"]["wind_a"] = 0.1
    with pytest.raises(ValueError, match="order or annotation"):
        verify()


def test_invalid_metadata():
    with pytest.raises(ValueError, match="duplicate JSON key"):
        db22.parsed('{"name":"A","name":"B"}')
    with pytest.raises(ValueError):
        db22.parsed('{"value":NaN}')
