"""Describe existing geometry for read-only audit records."""

from anchorUICoder.common.tree import walk


def geometry(n):
    if n.get("bbox"):
        return "region", n["bbox"]
    if n.get("usable") and n.get("evidence"):
        return "direct", n["evidence"]
    if n.get("evidence"):
        return "content" if n["children"] else "estimate", n["evidence"]
    return "unknown", None


def _hints(parent):
    """Measure relationships in the tree, independent of the eventual CSS."""
    frame = parent["constraint"]["target"]
    previous = None
    for child in parent["children"]:
        state = child["constraint"]
        box = state["target"]
        if not box:
            previous = None
            continue
        x, y, r, b = box
        hints = {"size": [r - x, b - y]}
        if frame:
            left, top, right, bottom = frame
            hints["edges"] = [x - left, y - top, right - r, bottom - b]
            hints["dc"] = [(x + r - left - right) / 2, (y + b - top - bottom) / 2]
        if (
            previous
            and parent.get("strategy", {}).get("mode", parent.get("layout"))
            != "overlay"
        ):
            left, t, u, v = previous
            if x >= u and min(b, v) > max(y, t):
                hints["gapX"] = x - u
            elif y >= v and min(r, u) > max(x, left):
                hints["gapY"] = y - v
        state["hints"] = hints
        previous = box


def bind(root):
    for node in walk(root):
        source, rect = geometry(node)
        node["constraint"] = dict(source=source, target=rect)
    for node in walk(root):
        if node["children"]:
            _hints(node)
