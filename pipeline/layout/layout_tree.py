"""Resolve reviewed anchors and attach measured visual evidence."""

from collections import Counter
from copy import deepcopy
from itertools import pairwise
from statistics import median

from anchorUICoder.common.geometry import _area, _intersection, union
from anchorUICoder.common.structures import BoxIndex
from anchorUICoder.common.tree import lines, walk
from anchorUICoder.pipeline.sources import artwork
from anchorUICoder.pipeline.sources.typography import source_properties, surface_hint

from . import parent_review


def reconcile_rows(node):
    """Keep source boxes unchanged. Derive a container hint from coherent child rows."""
    kids = node["children"]
    if len(kids) < 4 or any(c["children"] or not c.get("usable") for c in kids):
        return
    boxes = [c["evidence"] for c in kids]
    heights = [b[3] - b[1] for b in boxes]
    h = median(heights)
    if min(heights) < 0.65 * h or max(heights) > 1.45 * h:
        return
    rows = lines(boxes)
    if len(rows) < 2 or max(rows) < 2:
        return
    start = 0
    gaps, pitches = [], []
    previous = None
    for count in rows:
        line = boxes[start : start + count]
        gaps.extend(b[0] - a[2] for a, b in pairwise(line))
        y = median(b[1] for b in line)
        if previous is not None:
            pitches.append(y - previous)
        previous = y
        start += count
    if min(gaps) < -0.25 * h or min(pitches) < 0.8 * h or max(pitches) > 2.5 * h:
        return
    node["row_hint"] = rows
    if all(c.get("kind") == "control" for c in kids):
        style = {"height": round(h), "pitch": round(median(pitches))}
        if min(gaps) >= -2 and max(gaps) - min(gaps) <= 8:
            style["gap"] = max(0, round(median(gaps)))
        fills = {c.get("fill") for c in kids}
        if len(fills) == 1 and None not in fills:
            style["fill"] = fills.pop()
        inks = [c["ink"] for c in kids if c.get("ink")]
        if (
            len(inks) >= 0.75 * len(kids)
            and len({v[0] for v in inks}) == 1
            and max(v[1] for v in inks) - min(v[1] for v in inks) <= 3
        ):
            style["ink"] = inks[0][0] + "/" + str(round(median(v[1] for v in inks)))
        spaces = [c["inset_x"] for c in kids if c.get("inset_x")]
        if (
            len(spaces) >= 0.75 * len(kids)
            and max(max(v) - min(v) for v in zip(*spaces)) <= 8
        ):
            style["insetX"] = ",".join(str(round(median(v))) for v in zip(*spaces))
        node["repeat_style"] = style
    if node.get("usable"):
        outer = node["evidence"]
        hull = union(boxes)
        if (
            sum(_intersection(outer, b) < 0.5 * _area(b) for b in boxes) >= 2
            and _intersection(outer, hull) > 0.5 * _area(outer)
            and _area(hull) < 2.5 * _area(outer)
        ):
            node["detector_evidence"] = outer
            node["evidence"] = union([hull, outer])


def resolve(tree, boxes: BoxIndex, image):
    """Turn reviewed bindings into a grounded page plan. Preserve the input tree."""
    root = deepcopy(tree["root"])

    # A box claimed in two different regions is ambiguous in both. Count
    # candidates across the whole page before resolving any single region.
    conflicts = _conflicts_by_node(root, boxes, image.size)
    counts, siblings = _count_candidates(root, conflicts)
    slots = [
        _resolve_region(region, boxes, counts, siblings, image)
        for region in root["children"]
    ]

    # Paint ownership depends on the final geometry of every descendant.
    assets = _register_artwork(root, boxes, tree["images"])
    plan = dict(base=tree["base"], slots=slots, images=assets, root=root)
    _add_spare_crops(plan, boxes, image)
    return plan


def _conflicts_by_node(root, boxes, size):
    """Recheck the reviewed tree. A conflict applies to one claim, not the entire box."""
    conflicts = {}
    for issue in parent_review.detect_conflicts(root, boxes, size):
        key = issue["box"].removeprefix("b")
        conflicts.setdefault(issue.get("node_path"), {})[key] = issue
    return conflicts


def _count_candidates(root, conflicts):
    """Give descendants priority over wrappers, then count independent claims."""
    counts = Counter()
    siblings = {}

    def visit(node):
        descendant_ids = set()
        for child in node["children"]:
            siblings[child["id"]] = node["children"]
            descendant_ids.update(visit(child))

        path = node.get("id") or node.get("node_id") or str(id(node))
        bad = conflicts.get(path, {})
        _record_conflicts(node, bad)
        candidates = []
        for key in node.get("anchors", []):
            if key in bad:
                continue
            if key in descendant_ids:
                node["ignored"][key] = "claimed by descendant"
            else:
                candidates.append(key)

        counts.update(candidates)
        # The synthetic page root never becomes a region or a rendered node.
        if node is not root:
            node["candidates"] = candidates
        return descendant_ids.union(candidates)

    visit(root)
    return counts, siblings


def _record_conflicts(node, conflicts):
    """Retain rejection reasons, but never sample a label from a conflicting box."""
    node["ignored"] = {key: "not in forest" for key in node.get("unknown", [])}
    if not conflicts:
        return
    node["geometry_conflicts"] = [
        {k: v for k, v in issue.items() if k not in ("node_path", "name")}
        for issue in conflicts.values()
    ]
    for key, issue in conflicts.items():
        node["ignored"][key] = "conflicting geometry: " + issue["reason"]
        if node.get("label_source") == key:
            node.pop("label_bbox", None)
            node.pop("label_source", None)


def _resolve_region(region, boxes, counts, siblings, image):
    """Resolve children first so their measured extents are available to the parent."""
    selected = []
    frame = region["bbox"]
    for node in reversed(list(walk(region))):
        _select_anchors(node, frame, boxes, counts, siblings)
        selected.extend(node["usable"])
        own = [boxes[key] for key in node["usable"]]
        _resolve_evidence(node, own)
        _measure_appearance(node, own, image)

    return dict(
        name=region["name"],
        layout=region["layout"],
        bbox=frame,
        anchors=selected,
        selected=selected,
        branches=[region],
    )


def _select_anchors(node, frame, boxes, counts, siblings):
    """Separate usable coordinates from weaker references retained for inspection."""
    node["usable"] = []
    for key in node.pop("candidates"):
        rect = boxes[key]
        # Only legacy nodes without a semantic ID use the region boundary gate.
        if "node_id" not in node and _intersection(rect, frame) < 0.4 * _area(rect):
            node["ignored"][key] = "outside region"
        elif counts[key] > 1:
            node["ignored"][key] = "ambiguous"
        else:
            node["usable"].append(key)

    if "node_id" in node:
        stray = artwork.detached_anchor(node, siblings[node["id"]], boxes)
        if stray:
            node["usable"].remove(stray)
            node["ignored"][stray] = "isolated anchor inside peer extent"

    # Descendant claims already appear lower in the tree. Do not repeat them here.
    node["soft_anchors"] = {
        key: node["ignored"].get(key, "not selected")
        for key in node.get("anchors", [])
        if key in boxes
        and key not in node["usable"]
        and node["ignored"].get(key) != "claimed by descendant"
    }


def _resolve_evidence(node, own):
    """Prefer direct measurements, then child bounds, then an uncontested hint."""
    children = [
        child["evidence"] for child in node["children"] if child.get("evidence")
    ]
    if own or children:
        node["evidence"] = union(own or children)
    elif node.get("geometry_conflicts"):
        node["evidence"] = None
    else:
        node["evidence"] = node.get("hint")
    reconcile_rows(node)


def _measure_appearance(node, own, image):
    """Label pixels may inform typography but cannot establish a container fill."""
    if "node_id" in node:
        surface_hint(node, own, image)
    if node.get("label_bbox") and not own:
        source_properties(node, [node["label_bbox"]], image)
        node.pop("fill", None)
    else:
        source_properties(node, own, image)


def _register_artwork(root, boxes, existing_images):
    """Decide what each screenshot paints before assigning stable asset numbers."""
    for node in walk(root):
        _choose_screenshot_crop(node, boxes)
    for region in root["children"]:
        artwork.assign_paint(region, walk)

    # Candidate crops already have positions in the original image list.
    # Append new crops in tree order so earlier asset references stay valid.
    assets = list(existing_images)
    indices = {}
    for i, rect in enumerate(assets):
        indices.setdefault(tuple(rect), i)

    def register(rect):
        key = tuple(rect)
        if key not in indices:
            indices[key] = len(assets)
            assets.append(rect)
        return f"assets/{indices[key]}.png"

    for node in walk(root):
        if node.get("candidate_crops"):
            node["candidates_art"] = [
                dict(asset=register(rect), crop=rect)
                for rect in node["candidate_crops"]
            ]
        art = node.get("artwork", {})
        if art.get("origin") == "screenshot":
            art["asset"] = register(art["crop"])
    return assets


def _choose_screenshot_crop(node, boxes):
    """Preserve external resources. Prefer reviewed crops over single-box inference."""
    existing = node.get("artwork", {})
    if (
        node.get("skip_crop")
        or existing.get("origin") == "resource"
        or (existing.get("asset") and not existing.get("crop"))
    ):
        return

    layer = node.get("layer", {})
    crop = layer.get("crop")
    source = "anchor" if layer.get("reviewed_anchor") else "model"
    if (
        not crop
        and node["kind"] == "image"
        and not node.get("candidate_crops")
        and len(node.get("usable", [])) == 1
        and layer.get("role") != "background"
    ):
        crop = boxes[node["usable"][0]]
        source = "direct"
    if crop:
        node["artwork"] = dict(crop=crop, crop_source=source, origin="screenshot")


def _add_spare_crops(plan, boxes, image):
    """Append optional crops after all assigned assets have stable paths."""
    root = plan["root"]
    if not any(region.get("node_id") for region in root["children"]):
        return
    assets = plan["images"]
    for key, rect in artwork.spare_crops(image, boxes, assets, walk(root)):
        path = f"assets/{len(assets)}.png"
        plan.setdefault("spare_crops", {})[path] = dict(anchor=key, crop=rect)
        assets.append(rect)
