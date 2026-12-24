"""Screenshot rectangles in viewport pixels."""

from math import ceil, floor, isfinite


def _box(value, size):
    if (
        not isinstance(value, list)
        or len(value) != 4
        or any(type(edge) not in (int, float) or not isfinite(edge) for edge in value)
    ):
        raise ValueError("Expected four finite screenshot coordinates")
    width, height = size
    x1, y1, x2, y2 = value
    box = [
        max(0, floor(x1)),
        max(0, floor(y1)),
        min(width, ceil(x2)),
        min(height, ceil(y2)),
    ]
    if box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError("A region or asset has no visible area")
    return box


def _area(box):
    return (box[2] - box[0]) * (box[3] - box[1])


def _intersection(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1])
    )


def union(rects):
    return [op(r[i] for r in rects) for i, op in enumerate([min, min, max, max])]
