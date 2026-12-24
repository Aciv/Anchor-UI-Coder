"""Read-only screenshot registration. Report displacements from reference to render.
No HTML, OCR, detector output, or method-specific inputs.
"""

from functools import lru_cache

import cv2
import numpy as np

WIDTH = 960
CELL = 80
RADIUS = 160
MAX_SHIFT = RADIUS * 2**0.5


def resize(gray):
    h, w = gray.shape
    return cv2.resize(
        gray, (WIDTH, max(2, round(h * WIDTH / w))), interpolation=cv2.INTER_AREA
    )


def grid(ref):
    """One vote per textured reference cell, including the last row."""
    h, w = ref.shape
    edges = cv2.Canny(ref, 40, 110)
    centers = []
    bounds = np.linspace(0, h, max(1, round(h / CELL)) + 1, dtype=int)
    for row, (y, b) in enumerate(zip(bounds, bounds[1:])):
        for x in range(0, w, CELL):
            yy, xx = np.nonzero(edges[y:b, x : x + CELL])
            if len(xx) < 0.012 * (b - y) * CELL:
                continue
            centers.append(
                (
                    x + round(float(np.mean(xx))),
                    y + round(float(np.mean(yy))),
                    x // CELL,
                    row,
                )
            )
    return centers


@lru_cache(maxsize=64)
def window(w, h):
    return cv2.createHanningWindow((w, h), cv2.CV_32F)


def phase(a, b):
    h, w = a.shape
    # Odd optimal FFT sizes move OpenCV's nominal origin by half a pixel.
    dx0 = (cv2.getOptimalDFTSize(w) % 2) * 0.5
    dy0 = (cv2.getOptimalDFTSize(h) % 2) * 0.5
    if a.std() < 1 or b.std() < 1:
        return None
    (dx, dy), response = cv2.phaseCorrelate(a.astype("f"), b.astype("f"), window(w, h))
    return (dx - dx0, dy - dy0, float(response)) if response > 0.04 else None


def patch(x, y, r, w, h):
    return max(0, x - r), max(0, y - r), min(w, x + r), min(h, y + r)


def consensus(points, tiles):
    """Require one agreeing neighbour for strong peaks, two otherwise."""
    by_cell = {(col, row): v for (_, _, col, row), v in zip(points, tiles)}
    result = []
    for (_, _, col, row), v in zip(points, tiles):
        if v is None:
            result.append(None)
            continue
        votes = 0
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                other = by_cell.get((col + i, row + j))
                if (i or j) and other is not None:
                    delta = max(abs(v[0] - other[0]), abs(v[1] - other[1]))
                    votes += delta <= 0.015 * WIDTH
        result.append(v if votes >= (1 if v[2] > 0.5 else 2) else None)
    return result


def estimate(reference, render):
    """Match on a fixed width and return reference-pixel positions and shifts."""
    if reference.shape != render.shape:
        raise ValueError("Use a common viewport")
    a, b = resize(reference), resize(render)
    h, w = a.shape
    points = grid(a)
    tiles = []
    for x, y, *_ in points:
        l, t, r, d = patch(x, y, RADIUS, w, h)
        tiles.append(phase(a[t:d, l:r], b[t:d, l:r]))
    checked = supported(points, consensus(points, tiles), b)
    scale = reference.shape[1] / WIDTH
    original = [[x * scale, y * scale, i, j] for x, y, i, j in points]
    vectors = [None if v is None else [v[0] * scale, v[1] * scale, v[2]] for v in checked]
    return original, {"checked": vectors}


def supported(points, vectors, target):
    """Reject inherited shifts if the destination patch has no local structure."""
    edges = cv2.Canny(target, 40, 110)
    h, w = edges.shape
    out = []
    for (x, y, *_), v in zip(points, vectors):
        out.append(None)
        if v is None:
            continue
        u, t = round(x + v[0]), round(y + v[1])
        if not 0 <= u < w or not 0 <= t < h:
            continue
        l, a, r, b = patch(u, t, 20, w, h)
        if np.count_nonzero(edges[a:b, l:r]) >= 0.01 * (b - a) * (r - l):
            out[-1] = v
    return out


def summarize(points, vectors, width, height):
    """Conditional offset, coverage and robust vertical drift. No missing-as-zero."""
    active = [
        (x, y, row, v[0], v[1])
        for (x, y, _, row), v in zip(points, vectors, strict=True)
        if v is not None
    ]
    result = dict(
        cells=len(points),
        accepted=len(active),
        coverage=len(active) / len(points) if points else None,
        norm="l2",
        version="phase320-v1",
        normalized_displacement=None,
        cumulative=[],
        mean_abs_x_px=None,
        mean_abs_y_px=None,
        mean_abs_x_pct=None,
        mean_abs_y_pct=None,
        linf_pct=None,
        mean_px=None,
        mean_pct=None,
        p90_px=None,
        dx=None,
        dy=None,
        drift=None,
        curve=[],
    )
    if not active:
        return result
    a = np.asarray(active, float)
    ax, ay = np.abs(a[:, 3:]).T
    mag = np.hypot(ax, ay)
    # The nominal full window is shared even where the viewport clips a tile.
    # Use a fixed count for every depth, never a running mean.
    scores = np.minimum(mag * (WIDTH / width) / MAX_SHIFT, 1.0)
    bins = np.clip(np.ceil(100 * a[:, 1] / height), 1, 100).astype(int)
    cumulative = np.bincount(bins, weights=scores, minlength=101).cumsum() / len(a)
    result.update(
        normalized_displacement=float(cumulative[-1]),
        cumulative=cumulative.tolist(),
        mean_abs_x_px=float(ax.mean()),
        mean_abs_y_px=float(ay.mean()),
        mean_abs_x_pct=float(ax.mean() * 100 / width),
        mean_abs_y_pct=float(ay.mean() * 100 / width),
        linf_pct=float(np.maximum(ax, ay).mean() * 100 / width),
        mean_px=float(mag.mean()),
        mean_pct=float(mag.mean() * 100 / width),
        p90_px=float(np.percentile(mag, 90)),
        dx=float(np.median(a[:, 3])),
        dy=float(np.median(a[:, 4])),
    )
    curve = result["curve"]
    for row in np.unique(a[:, 2]):
        group = a[a[:, 2] == row]
        if len(group) >= 2:
            curve.append(
                [float(np.median(group[:, k])) for k in (1, 3, 4)] + [len(group)]
            )
    if len(curve) >= 4 and curve[-1][0] - curve[0][0] >= height / 2:
        slopes = [
            (v[2] - u[2]) / (v[0] - u[0])
            for u in curve
            for v in curve
            if v[0] - u[0] >= 0.2 * height
        ]
        result["drift"] = float(np.median(slopes) * 1000)
    return result
