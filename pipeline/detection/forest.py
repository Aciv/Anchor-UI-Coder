"""Build a geometric seed forest with stable source-box IDs."""

from bisect import bisect_left

from anchorUICoder.common.geometry import _area, _box
from anchorUICoder.common.geometry import _intersection as _overlap

CONTAINMENT_TOLERANCE_PX = 1
DUPLICATE_IOU = 0.95


class DisjointSets:
    def __init__(self, keys):
        self.parents = {key: key for key in keys}

    def find(self, key):
        while self.parents[key] != key:
            self.parents[key] = self.parents[self.parents[key]]
            key = self.parents[key]
        return key

    def union(self, first, second):
        self.parents[self.find(second)] = self.find(first)

    def components(self):
        groups = {}
        for key in self.parents:
            groups.setdefault(self.find(key), []).append(key)
        return groups.values()


def _reading_order(node):
    return node["bbox"][1], node["bbox"][0], node["id"]


def _iou(first, second):
    overlap = _overlap(first, second)
    union = _area(first) + _area(second) - overlap
    return overlap / union if union > 0 else 0.0


def seed_forest(boxes):
    areas = {key: _area(node["bbox"]) for key, node in boxes.items()}
    containment_bounds = {}
    for key, node in boxes.items():
        x1, y1, x2, y2 = node["bbox"]
        pad = CONTAINMENT_TOLERANCE_PX
        containment_bounds[key] = (x1 - pad, y1 - pad, x2 + pad, y2 + pad)
    candidates = sorted(
        boxes,
        key=lambda key: (areas[key], key),
    )
    sorted_areas = [areas[key] for key in candidates]
    sets = DisjointSets(candidates)
    parents = {}
    for key in candidates:
        bounds = boxes[key]["bbox"]
        first_parent = bisect_left(sorted_areas, 1.2 * areas[key])
        parents[key] = next(
            (
                candidates[index]
                for index in range(first_parent, len(candidates))
                if _overlap(containment_bounds[candidates[index]], bounds)
                >= 0.95 * areas[key]
            ),
            None,
        )
        if parents[key] is not None:
            sets.union(parents[key], key)

    nodes = dict(boxes)
    children = {key: [] for key in boxes}
    roots = []
    for component in sets.components():
        for key in component:
            parent = parents[key]
            (roots if parent is None else children[parent]).append(key)
    forest = {
        "root_children": sorted(roots, key=lambda key: _reading_order(nodes[key])),
        "nodes": [
            {
                **box,
                "children": sorted(
                    children[key], key=lambda child: _reading_order(nodes[child])
                ),
            }
            for key, box in nodes.items()
        ],
    }
    return forest


def conflict(a, b):
    if _iou(a, b) >= DUPLICATE_IOU:
        return "duplicate"
    small, large = sorted((a, b), key=_area)
    x, y, r, s = large
    pad = CONTAINMENT_TOLERANCE_PX
    if _overlap(small, (x - pad, y - pad, r + pad, s + pad)) >= 0.95 * _area(small):
        return None
    # Only competing extents, never a small fragment crossing a large panel.
    if _overlap(a, b) >= 0.50 * _area(large):
        return "crossing"
    return None


def unified_forest(raw, size):
    """Deduplicate before containment, so suppressed parents cannot hide children."""
    kept = {}
    dropped = []
    for i, det in sorted(
        enumerate(raw["detections"], 1), key=lambda item: -item[1]["score"]
    ):
        if det["score"] < 0.25:
            continue
        rect = _box(det["bbox"], size)
        rounded = [round(x) for x in det["bbox"]]
        if rounded[2] > rounded[0] and rounded[3] > rounded[1]:
            rect = _box(rounded, size)
        item = dict(
            id=str(i),
            bbox=rect,
            score=det["score"],
            kind=det["kind"],
            source_id=det.get("id", i),
        )
        for other in kept.values():
            reason = conflict(rect, other["bbox"])
            if reason:
                dropped.append(dict(**item, reason=reason, kept=other["id"]))
                break
        else:
            kept[str(i)] = item
    forest = seed_forest(kept)
    nodes = {v["id"]: v for v in forest["nodes"]}

    def visible(ids):
        result = []
        for k in ids:
            if nodes[k]["score"] >= 0.30:
                result.append(k)
            else:
                result.extend(visible(nodes[k]["children"]))
        return sorted(result, key=lambda k: _reading_order(nodes[k]))

    primary_roots = visible(forest["root_children"])
    primary_children = {
        k: visible(n["children"]) for k, n in nodes.items() if n["score"] >= 0.30
    }

    def walk(ids, primary):
        for k in ids:
            yield k
            yield from walk(
                primary_children[k] if primary else nodes[k]["children"], primary
            )

    main = list(walk(primary_roots, True))
    extra = [
        k for k in walk(forest["root_children"], False) if k not in primary_children
    ]
    ids = {k: str(i) for i, k in enumerate(main + extra, 1)}

    def view(keys, roots, primary):
        rows = []
        for k in keys:
            kids = primary_children[k] if primary else nodes[k]["children"]
            rows.append(dict(nodes[k], id=ids[k], children=[ids[c] for c in kids]))
        return dict(
            nodes=rows,
            root_children=[ids[k] for k in roots],
            original_ids={ids[k]: k for k in keys},
        )

    for row in dropped:
        row["kept"] = ids[row["kept"]]
    full = view(main + extra, forest["root_children"], False)
    full["removed"] = dropped
    return full, view(main, primary_roots, True)
