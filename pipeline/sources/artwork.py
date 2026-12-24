"""Keep screenshot ownership separate from component geometry."""

from anchorUICoder.common.geometry import _area, _intersection, union


def _inside(rect, crop):
    return bool(rect and _area(rect) > 0 and _intersection(rect, crop) == _area(rect))


def detached_anchor(node, siblings, boxes):
    """One isolated box aligned with a different card in a row/column."""
    ids = node["usable"]
    if node["children"] or len(ids) < 3 or node["kind"] != "container":
        return
    axis = {"column": 0, "row": 1}.get(node["layout"])
    if axis is None:
        return
    for key in ids:
        rect = boxes[key]
        keep = [k for k in ids if k != key]
        band = union([boxes[k] for k in keep])
        size = band[axis + 2] - band[axis]
        gap = max(rect[axis] - band[axis + 2], band[axis] - rect[axis + 2])
        if gap <= max(size, rect[axis + 2] - rect[axis]):
            continue
        # Only discount when a peer's measured content also explains the box.
        for peer in siblings:
            if (
                peer is node
                or peer["layout"] != node["layout"]
                or peer["kind"] != node["kind"]
            ):
                continue
            other = [
                boxes[k] for k in peer.get("anchors", []) if k in boxes and k != key
            ]
            if len(other) >= 2 and _intersection(rect, union(other)) >= 0.85 * _area(
                rect
            ):
                return key


def _covered(n, crop):
    # Never hide a branch on the strength of a single inner text/label box.
    rects = [
        n.get("evidence"),
        n.get("layer", {}).get("crop"),
        n.get("artwork", {}).get("crop"),
    ]
    known = [r for r in rects if r]
    return (
        bool(known)
        and all(_inside(r, crop) for r in known)
        and all(_covered(c, crop) for c in n["children"])
    )


def assign_paint(region, walk):
    """Annotate conditional coverage. Keep all fallback children and assets."""
    nodes = list(walk(region))
    owners = {n.get("node_id"): n for n in nodes if n.get("node_id")}
    for n in nodes:
        art = n.get("artwork", {})
        crop = art.get("crop")
        if not crop or art.get("origin") != "screenshot":
            continue
        # Walk through partially covered wrappers to test nested content.
        for child in walk(n):
            if child is not n and _covered(child, crop):
                child.setdefault("painted_by", n["id"])
        for uid in n.get("layer", {}).get("covers", []):
            peer = owners.get(uid)
            if (
                peer is not None
                and peer is not n
                and not peer["children"]
                and not peer.get("artwork")
                and not peer.get("painted_by")
                and _covered(peer, crop)
            ):
                peer["painted_by"] = n["id"]


def spare_crops(image, boxes, assets, nodes):
    """Offer unassigned photographic pixels without inferring any ownership."""
    from PIL import Image

    excluded = {tuple(b) for b in assets}
    for n in nodes:
        if n.get("skip_crop") or n.get("artwork", {}).get("origin") == "resource":
            excluded.update(tuple(boxes[k]) for k in n.get("anchors", []) if k in boxes)
    # Nearest sampling avoids inventing colors when downscaling text and rules.
    rich = []
    for key, b in boxes.items():
        x, y, r, bottom = b
        if min(r - x, bottom - y) < 48 or _area(b) >= 0.9 * image.width * image.height:
            continue
        sample = image.resize((16, 16), Image.Resampling.NEAREST, box=tuple(b))
        if sample.getcolors(128) is None:
            rich.append((key, b))
    for key, b in rich:
        # A strip or outer panel containing a smaller photo is not a spare.
        if tuple(b) in excluded or any(
            _area(c) < _area(b) and _inside(c, b) for _, c in rich
        ):
            continue
        excluded.add(tuple(b))
        yield key, b
