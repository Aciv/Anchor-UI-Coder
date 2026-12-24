"""Offline controls for phase320-v1. No generation, tuning or network calls."""

import argparse
import csv
import hashlib
import inspect
import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from . import displacement as metric


def cases(a, decoy, index, color):
    h, w = a.shape
    y, x = np.indices(a.shape, dtype=np.float32)
    yield "identity", a, 0, 0, False
    for d in (2, 5, 10, 20, 40, 60, 80, 100, 120, 140, 160, 180, 200, 240, -80):
        yield f"y{d}", cv2.remap(a, x, y - d, 0, borderValue=255), 0, d, False
    for dx, dy in [(80, 0), (-48, 64), (80, 80)]:
        yield (
            f"xy{dx}_{dy}",
            cv2.remap(a, x - dx, y - dy, 0, borderValue=255),
            dx,
            dy,
            False,
        )
    dy = np.where(x < w // 2, -40, 40).astype("f")
    yield "split", cv2.remap(a, x, y - dy, 0, borderValue=255), 0, dy, False
    # Eight equal-height bands move rigidly. No stretching or wraparound.
    for gap in (2, 4, 8, 12, 20):
        b = np.full_like(a, 255)
        dy = np.zeros_like(a, dtype=int)
        bounds = np.linspace(0, h, 9, dtype=int)
        for k, (lo, hi) in enumerate(itertools.pairwise(bounds)):
            d = k * gap
            dy[lo:hi] = d
            n = min(hi, h - d) - lo
            if n > 0:
                b[lo + d : lo + d + n] = a[lo : lo + n]
        yield f"gap{gap}", b, 0, dy, False
    for pct in (10, 25, 50, 100):
        mask = abs(y - h / 2) < h * pct / 200 if pct < 100 else np.ones_like(a, bool)
        yield f"delete{pct}", np.where(mask, 255, a), 0, 0, mask
    # Combined control: the lower half moves 60 px, then disappears.
    mask = y >= h // 2
    for erase in (False, True):
        b = np.full_like(a, 255)
        b[: h // 2] = a[: h // 2]
        if not erase:
            b[h // 2 + 60 :] = a[h // 2 : -60]
        yield ("hidden" if erase else "partial"), b, 0, 60 * mask, mask & erase
    yield "color", cv2.cvtColor(color[:, :, ::-1], cv2.COLOR_BGR2GRAY), 0, 0, False
    yield "dim", cv2.convertScaleAbs(a, alpha=0.6, beta=25), 0, 0, False
    yield "invert", 255 - a, 0, 0, False
    noise = np.random.default_rng(20261221 + index).standard_normal(a.shape)
    for sigma in (5, 15, 30):
        yield (
            f"noise{sigma}",
            np.clip(np.rint(a + sigma * noise), 0, 255).astype("uint8"),
            0,
            0,
            False,
        )
    for label, changed in [
        ("color", cv2.cvtColor(color[:, :, ::-1], cv2.COLOR_BGR2GRAY)),
        ("noise30", np.clip(np.rint(a + 30 * noise), 0, 255).astype("uint8")),
    ]:
        yield (
            label + "80",
            cv2.remap(changed, x, y - 80, 0, borderValue=255),
            0,
            80,
            False,
        )
    yield "unrelated", cv2.resize(decoy, (w, h)), 0, 0, True


def variant(floor):
    if floor == 0.04:
        return metric.estimate
    # Isolate the experimental threshold from the production module.
    space = vars(metric).copy()
    src = inspect.getsource(metric.phase)
    assert src.count("response > 0.04") == 1
    exec(src.replace("response > 0.04", f"response > {floor}"), space)  # noqa: S102 - local metric source only
    exec(inspect.getsource(metric.estimate), space)  # noqa: S102 - local metric source only
    return space["estimate"]


def measure(a, b, dx, dy, missing):
    pts, field = metric.estimate(a, b)
    v = field["checked"]
    h, w = a.shape
    s = metric.summarize(pts, v, w, h)
    x, y = np.array(pts, dtype=int).T[:2]

    def at(t):
        return np.broadcast_to(t, a.shape)[y, x]

    gt = np.stack([at(dx), at(dy)], axis=1)
    tx, ty = gt.T + [x, y]
    valid = ~at(missing) & (tx >= 0) & (tx < w) & (ty >= 0) & (ty < h)
    pred = np.array([p[:2] if p else [np.nan] * 2 for p in v])
    kept = np.isfinite(pred[:, 0])
    matched = valid & kept
    error = np.abs(pred - gt)
    hit = (error.max(axis=1) <= 5) & matched

    def avg(arr):
        return float(np.mean(arr)) if len(arr) else None

    truth = np.minimum(1, np.linalg.norm(gt, axis=1) / metric.MAX_SHIFT)
    loss = np.linalg.norm(error[matched], axis=1)
    if kept.any():
        c = np.array(s["cumulative"])
        assert (np.diff(c) >= 0).all() and c[-1] == s["normalized_displacement"]
        assert np.isclose(
            c[-1],
            np.minimum(1, np.linalg.norm(pred[kept], axis=1) / metric.MAX_SHIFT).mean(),
        )
    else:
        assert s["normalized_displacement"] is None
    return {
        "M": len(x),
        "N": int(kept.sum()),
        "visible": int(valid.sum()),
        "correct": int(hit.sum()),
        "R": s["coverage"],
        "D": s["normalized_displacement"],
        "gt_visible": avg(truth[valid]),
        "gt_matched": avg(truth[matched]),
        "hit": avg(hit[valid]),
        "wrong_accepted": avg(~hit[kept]),
        "false_accept": avg(kept[~valid]),
        "epe": avg(loss),
        "matched": int(matched.sum()),
    }, np.column_stack([x, y, gt, valid, pred])


def evaluate(job):
    cv2.setNumThreads(1)
    i, ref, other, pair, out = job
    name = ref.parent.name
    raw = cv2.imread(str(ref), 0)
    a = metric.resize(raw)
    color = cv2.resize(
        cv2.imread(str(ref)), a.shape[::-1], interpolation=cv2.INTER_AREA
    )
    decoy = metric.resize(cv2.imread(str(other), 0))
    # Periodic texture can preserve edges even when row identity is lost.
    repeated = np.tile(a[len(a) // 2 : len(a) // 2 + 40], (len(a) // 40 + 1, 1))[
        : len(a)
    ]
    rows = []
    fields = {}
    for case, b, dx, dy, gone in cases(a, decoy, i, color):
        row, fields[case] = measure(a, b, dx, dy, gone)
        rows.append(dict(page=name, case=case, **row))
    b = np.full_like(repeated, 255)
    b[80:] = repeated[:-80]
    row, fields["periodic"] = measure(repeated, b, 0, 80, False)
    rows.append(dict(page=name, case="periodic", **row))
    # Exercise original-resolution scaling independently of the synthetic grid.
    d = int(40 * raw.shape[1] / metric.WIDTH)
    target = np.full_like(raw, 255)
    target[d:] = raw[:-d]
    pts, v = metric.estimate(raw, target)
    score = metric.summarize(pts, v["checked"], raw.shape[1], len(raw))
    scale = {
        "page": name,
        "px": d,
        "dy": score["dy"],
        "D": score["normalized_displacement"],
        "R": score["coverage"],
    }
    paired = []
    if pair:
        paths = [pair / r / name / "render.png" for r in ("A1", "A2")]
        renders = [cv2.imread(str(p), 0) for p in paths]
        for t in (0.02, 0.04, 0.08):
            estimate = variant(t)
            maps = []
            for b in renders:
                p, v = estimate(raw, b)
                assert p == pts
                maps.append(
                    [
                        np.nan
                        if q is None
                        else min(
                            1, np.hypot(*q[:2]) * 960 / raw.shape[1] / metric.MAX_SHIFT
                        )
                        for q in v["checked"]
                    ]
                )
            u, v = np.array(maps)
            both = np.isfinite(u + v)
            fields[f"pair{t}"] = np.column_stack([np.array(pts)[:, :2], u, v])

            def mean(x):
                return float(np.nanmean(x)) if np.isfinite(x).any() else None

            paired.append(
                {
                    "page": name,
                    "floor": t,
                    "M": len(u),
                    "N": int(both.sum()),
                    "R": both.mean(),
                    "A1": mean(u),
                    "A2": mean(v),
                    "common1": mean(u[both]),
                    "common2": mean(v[both]),
                }
            )
    np.savez_compressed(out / (name + ".npz"), **fields)
    return rows, scale, paired


def save(path, rows):
    with path.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pair", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    refs = sorted(args.root.glob("*/reference.png"))
    assert len(refs) > 1
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    sources = refs + [Path(metric.__file__), Path(__file__)]
    if args.pair:
        sources += [
            args.pair / r / f.parent.name / "render.png"
            for r in ("A1", "A2")
            for f in refs
        ]
    (out / "manifest.json").write_text(
        json.dumps(
            {
                "opencv": cv2.__version__,
                "numpy": np.__version__,
                "hashes": {
                    str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in sources
                },
            },
            indent=2,
        )
    )
    jobs = [
        (i, f, refs[(i + 1) % len(refs)], args.pair, out) for i, f in enumerate(refs)
    ]
    with ProcessPoolExecutor(args.jobs) as pool:
        data = list(pool.map(evaluate, jobs))
    rows = [r for page, _, _ in data for r in page]
    save(out / "pages.csv", rows)
    save(out / "scale.csv", [s for _, s, _ in data])
    if args.pair:
        save(out / "pairs.csv", [r for _, _, page in data for r in page])
    summary = []
    for case in dict.fromkeys(r["case"] for r in rows):
        group = [r for r in rows if r["case"] == case]
        row = {
            "case": case,
            "pages": len(group),
            "scored": sum(r["N"] > 0 for r in group),
        }
        for k in [
            "R",
            "D",
            "gt_visible",
            "gt_matched",
            "hit",
            "wrong_accepted",
            "false_accept",
            "epe",
        ]:
            vals = [r[k] for r in group if r[k] is not None]
            row[k] = np.mean(vals) if vals else None
        summary.append(row)
    save(out / "summary.csv", summary)


if __name__ == "__main__":
    main()
