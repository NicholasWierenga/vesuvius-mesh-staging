"""Illustrate actual surface records from the Villa import trial, without CT data."""

import argparse
from pathlib import Path
import csv
import hashlib
import json
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import numpy as np
import tifffile

ROOT = Path(__file__).resolve().parents[1]
TONE = "#1A3143"
MUTED = "#445F6F"
RUST = "#A34220"
TEAL = "#08786F"


def section(xyz, z):
    """Intersect a horizontal plane with complete, unfilled grid cells."""
    valid = np.isfinite(xyz).all(2) & (xyz[..., 2] > 0)
    cell = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, 1:] & valid[1:, :-1]
    q = np.stack(
        [p[cell] for p in (xyz[:-1, :-1], xyz[:-1, 1:], xyz[1:, 1:], xyz[1:, :-1])],
        axis=1,
    )
    q = q[(q[..., 2].min(1) <= z) & (q[..., 2].max(1) > z)]
    triangles = np.concatenate((q[:, [0, 1, 2]], q[:, [0, 2, 3]]))
    # A half-open test handles a plane crossing a vertex consistently.
    above = triangles[..., 2] > z
    opposite = np.roll(above, -1, axis=1) != above
    p = triangles[opposite].astype(float)
    end = np.roll(triangles, -1, axis=1)[opposite].astype(float)
    s = (z - p[:, 2]) / (end[:, 2] - p[:, 2])
    return (p[:, :2] + s[:, None] * (end - p)[:, :2]).reshape(-1, 2, 2)


def load_sections(root, table):
    pin = json.loads((ROOT / "source" / "mesh_sources139.json").read_bytes())
    with table.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    meshes = pin["meshes"]
    names = {r["folder"] for r in rows if r["arm"] == "staged"}
    first = [r["folder"] for r in rows if r["arm"] == "original"]
    if (
        len(rows) != 38
        or len(first) != 1
        or names != set(meshes)
        or first[0] not in names
    ):
        raise ValueError(
            "Expected 37 original meshes, one surviving initial record and 37 staged records"
        )
    mids = []
    for name in sorted(names):
        lo, hi = json.loads((root / name / "meta.json").read_bytes())["bbox"]
        mids.append((lo[2] + hi[2]) * 0.5)
    z = int(np.rint(np.median(mids)))
    paths = {}
    for name in sorted(names):
        for member, expected in meshes[name].items():
            if (
                hashlib.sha256((root / name / member).read_bytes()).hexdigest()
                != expected["sha256"]
            ):
                raise ValueError("Wrong original source " + name)
        raw = np.stack(
            [tifffile.imread(root / name / (c + ".tif")) for c in "xyz"], axis=2
        ).astype("<f4")
        sha = hashlib.sha256(raw.tobytes()).hexdigest()
        for r in rows:
            if r["folder"] == name and (
                r["xyz_sha256"] != sha
                or raw.shape[:2] != (int(r["rows"]), int(r["cols"]))
            ):
                raise ValueError("Native readback differs for " + name)
        lines = section(raw, z)
        if not len(lines):
            raise ValueError("Plane does not intersect " + name)
        paths[name] = lines
    title = re.search(r"-(w\d{3})_", meshes[first[0]]["meta.json"]["url"]).group(1)
    return z, float(pin["voxel_size_um"]), paths, first[0], title


def draw(z, pitch, traces, survivor, turn, output, dpi):
    data = np.concatenate(list(traces.values())).reshape(-1, 2)
    lo = data.min(0)
    hi = data.max(0)
    cx, cy = (lo + hi) * 0.5
    radius = 0.55 * float(np.max(hi - lo))
    plt.rcParams.update(
        {"font.family": "DejaVu Sans", "text.color": TONE, "figure.facecolor": "white"}
    )
    fig = plt.figure(figsize=(12, 7.75))
    fig.text(
        0.055,
        0.926,
        "One folder import, 37 different papyrus surfaces",
        size=21,
        weight="bold",
    )
    fig.text(
        0.055,
        0.875,
        f"PHerc. 139    /    XY section at Z = {z:,}    /    Same volume, source grids and Villa dataset namespace",
        size=11,
        color=MUTED,
    )
    for side in (0, 1):
        left = 0.055 + 0.47 * side
        xx = fig.add_axes([left, 0.177, 0.425, 0.59])
        xx.set_facecolor("#F2F6F7")
        xx.set(xlim=(cx - radius, cx + radius), ylim=(cy + radius, cy - radius))
        xx.set_aspect("equal", "box")
        xx.set_xticks([])
        xx.set_yticks([])
        for s in xx.spines.values():
            s.set_visible(False)
        if side:
            others = np.concatenate([v for k, v in traces.items() if k != survivor])
            xx.add_collection(
                LineCollection(
                    others,
                    colors=TEAL,
                    linewidths=0.57,
                    capstyle="round",
                    antialiased=True,
                )
            )
        xx.add_collection(
            LineCollection(
                traces[survivor],
                colors=RUST,
                linewidths=1.28,
                capstyle="round",
                antialiased=True,
            )
        )
        sx = cx - 0.89 * radius
        sy = cy + 0.85 * radius
        xx.plot(
            [sx, sx + 5000 / pitch], [sy, sy], color=TONE, lw=2.4, solid_capstyle="butt"
        )
        xx.text(sx, sy - 0.065 * radius, "5 mm", size=9)
        start = xx.get_position().x0
        fig.text(
            start,
            0.808,
            ["Original   ·   1 of 37 stored", "Staged   ·   37 of 37 stored"][side],
            size=14.2,
            weight="bold",
            color=[RUST, TEAL][side],
        )
        fig.text(
            start,
            0.143,
            [
                "36 ID conflicts   /   Import exited with errors",
                "37 distinct IDs   /   All XYZ arrays unchanged",
            ][side],
            size=10,
            color=MUTED,
        )
    fig.text(
        0.055,
        0.084,
        f"Orange is {turn}, the mesh retained by the partial import. Teal shows the other 36. Only the copied identifiers changed.",
        size=10.1,
    )
    fig.text(
        0.055,
        0.044,
        "Section through stored geometry, with holes left open. Data © Vesuvius Challenge, ESRF and Biblioteca Nazionale di Napoli. CC BY-NC 4.0.",
        size=8.4,
        color=MUTED,
    )
    with output.open("xb") as f:
        fig.savefig(f, dpi=dpi, format="png")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--table", type=Path, default=ROOT / "evidence" / "payloads.csv"
    )
    parser.add_argument("--dpi", type=int, default=225)
    args = parser.parse_args()
    z, pitch, lines, first, turn = load_sections(args.originals, args.table)
    print(
        f"{turn}, Z {z}, {len(lines)} surfaces, {sum(map(len, lines.values()))} line segments"
    )
    draw(z, pitch, lines, first, turn, args.output, args.dpi)
