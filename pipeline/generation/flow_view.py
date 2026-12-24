"""Infer regular spacing from measured siblings."""

from statistics import median


def grid(rects):
    """Require a complete row-major lattice with aligned edges across rows."""
    if len(rects) < 4 or not all(rects):
        return None
    cols = next((i for i in range(1, len(rects)) if rects[i][0] < rects[i - 1][0]), 0)
    if cols < 2 or len(rects) % cols:
        return None
    rows = [rects[i : i + cols] for i in range(0, len(rects), cols)]

    def tracks(groups, axis):
        sizes, gaps = [], []
        end = None
        for group in groups:
            starts = [r[axis] for r in group]
            ends = [r[axis + 2] for r in group]
            size = median(ends) - median(starts)
            if size <= 0 or max(max(starts) - min(starts), max(ends) - min(ends)) > max(
                3, 0.05 * size
            ):
                return None
            if end is not None:
                gap = median(starts) - end
                if gap < 0:
                    return None
                gaps.append(gap)
            sizes.append(size)
            end = median(ends)
        if max(gaps) - min(gaps) > max(3, 0.1 * median(gaps)):
            return None
        return sizes, median(gaps)

    x, y = tracks(zip(*rows), 0), tracks(rows, 1)
    if x and y:
        return dict(start=rects[0][:2], columns=x[0], rows=y[0], gapXY=[x[1], y[1]])


def hybrid(node):
    """Keep absolute evidence. Refine existing sequences using their endpoints."""
    kids = node.get("children")
    if not kids or node.get("relation") == "overlay":
        return node
    result = dict(node, children=[hybrid(c) for c in kids])
    rects = [c.get("box") or c.get("contentBox") for c in kids]
    lattice = grid(rects)
    if lattice and not any(
        c.get("layer", {}).get("role") == "decoration" for c in kids
    ):
        result.update(relation="grid", grid=lattice)
        result.pop("runs", None)
        return result
    if not node.get("runs"):
        return result
    indices = {c["id"]: i for i, c in enumerate(kids)}
    runs = []
    for run in node["runs"]:
        a, b = (indices[k] for k in run["range"])
        axis = 0 if "pitchX" in run else 1
        key = ("pitchX", "pitchY")[axis]
        boxes = rects[a : b + 1]
        if len(boxes) < 3 or not all(boxes):
            continue
        start, end = boxes[0][axis], boxes[-1][axis]
        pitch = (end - start) / (b - a)
        if pitch <= 0 or any(
            abs(r[axis] - start - i * pitch) > max(3, 0.08 * pitch)
            for i, r in enumerate(boxes)
        ):
            continue
        runs.append({**run, key: round(pitch, 2), "first": start, "last": end})
    if runs:
        result["runs"] = runs
    else:
        result.pop("runs")
    return result


def framed(node):
    """Summarize regular sequences without introducing synthetic DOM or tree IDs."""

    def visit(item):
        if not item.get("children"):
            return item
        kids = [visit(c) for c in item["children"]]
        result = dict(item, children=kids)
        runs = result.pop("runs", [])
        if not runs or item.get("relation") == "overlay":
            return result
        index = {c["id"]: i for i, c in enumerate(kids)}
        repeats = []
        for run in runs:
            start, end = (index[k] for k in run["range"])
            members = kids[start : end + 1]
            boxes = [c.get("box") or c.get("contentBox") for c in members]
            axis = int("pitchY" in run)
            sizes = [r[axis + 2] - r[axis] for r in boxes]
            if max(sizes) - min(sizes) > max(5, 0.25 * median(sizes)) or any(
                a[axis + 2] > b[axis] for a, b in zip(boxes, boxes[1:])
            ):
                continue
            frame = [
                min(r[0] for r in boxes),
                min(r[1] for r in boxes),
                max(r[2] for r in boxes),
                max(r[3] for r in boxes),
            ]
            repeats.append(
                dict(
                    range=run["range"],
                    frame=frame,
                    direction=("row", "column")[axis],
                    pitch=run[("pitchX", "pitchY")[axis]],
                    count=len(members),
                )
            )
        if repeats:
            result["repeats"] = repeats
        return result

    return visit(hybrid(node))
