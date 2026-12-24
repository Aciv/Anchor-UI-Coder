"""Read-only spatial evidence for the existing second leaf request."""

import json
from itertools import combinations

from anchorUICoder.common.geometry import _area, _intersection, union
from anchorUICoder.common.structures import BoxIndex, SiblingGroup
from anchorUICoder.common.tree import walk

from .bindings import valid_refs


def _frame_candidates(refs, hull, boxes, viewport):
    """Candidate detector frames for one sibling group (same logic as inspect)."""
    options = {}
    for k, frame in boxes.items():
        if k in refs or _area(frame) >= 0.95 * viewport:
            continue
        if _intersection(frame, hull) < 0.4 * _area(frame):
            continue
        outside = [
            b for b in refs if _intersection(frame, boxes[b]) < 0.95 * _area(boxes[b])
        ]
        if len(outside) > 0.2 * len(refs):
            continue
        key = bool(outside)
        rank = (len(outside), _area(frame), int(k) if k.isdigit() else 0)
        if key not in options or rank < options[key][0]:
            options[key] = rank, k, outside
    for partial in (False, True):
        if partial not in options:
            continue
        (_, area, _), k, outside = options[partial]
        if partial and False in options and area >= 0.8 * options[False][0][1]:
            continue
        yield dict(
            frame="b" + k,
            bbox=boxes[k],
            covered=len(refs) - len(outside),
            outside={"b" + b: refs[b] for b in outside},
        )


def _node_key(node):
    return node.get("id") or node.get("node_id") or str(id(node))


def _is_leaf(node):
    return not node.get("children") and node.get("kind") != "container"


def _conflict_index(root, boxes, excluded, viewport):
    """Index active leaf claims and enclosing groups in one traversal per pass."""
    owners, claims, groups = {}, [], {}

    def visit(node, ancestors, parent, overlay):
        key = _node_key(node)
        active = [k for k in node.get("anchors", ()) if (key, k) not in excluded]
        for k in active:
            owners.setdefault(k, set()).add(key)

        if _is_leaf(node):
            if not overlay:
                claims.extend(
                    (node, key, ancestors, parent, k) for k in active if k in boxes
                )
            return (
                {} if node.get("layout") == "overlay" else {k: [node] for k in active}
            )

        # Reserve the parent's position before visiting children. Frame ties
        # must follow the original document order even though bounds flow up.
        overlay = overlay or node.get("layout") == "overlay"
        refs = {}
        if not overlay and node.get("node_id"):
            groups[key] = (node, refs)
        for child in node.get("children", ()):
            child_refs = visit(child, ancestors | {key}, node, overlay)
            if not overlay:
                for k, leaves in child_refs.items():
                    refs.setdefault(k, []).extend(leaves)
        return refs

    visit(root, set(), None, False)
    supported = []
    for group, refs in groups.values():
        if len(refs) < 3:
            continue
        hull = union([boxes[k] for k in refs if k in boxes])
        for frame in _frame_candidates(refs, hull, boxes, viewport):
            # The candidate filter already requires >= 80% of at least 3 refs.
            k = frame["frame"][1:]
            supported.append((group, k, boxes[k], frame["covered"], len(refs)))
    unique = {claim[-1]: claim for claim in claims if len(owners[claim[-1]]) == 1}
    return unique, supported


def _sibling_bounds(leaf, parent, boxes, excluded):
    """One hull per sibling. Re-read exclusions added earlier in this pass."""
    bounds = []
    for sibling in parent["children"] if parent else ():
        if sibling is leaf:
            continue
        rects = [
            boxes[k]
            for node in walk(sibling)
            if _is_leaf(node)
            for k in node.get("anchors", ())
            if k in boxes and (_node_key(node), k) not in excluded
        ]
        if rects:
            bounds.append(union(rects))
    return bounds


def detect_conflicts(tree_root, boxes, size, max_passes=12):
    """Find strong post/review conflicts that should be suppressed as geometry.

    Two conservative cases are returned for audit and downgrade:
    - a leaf claiming a detector frame strongly supported by another branch's
      descendant crops, and
    - a leaf claiming a box clearly outside its sibling column/row and inside
      another branch's supported frame.

    Overlays, containment, shared claims, edge-clipped claims and claims without
    sibling/descendant support are preserved. No prediction is used as evidence.
    """
    viewport = size[0] * size[1]
    excluded = set()
    issues = []
    for _ in range(max_passes):
        by_anchor, supported = _conflict_index(tree_root, boxes, excluded, viewport)
        new = 0
        for group, frame_k, frame_bbox, covered, count in supported:
            if frame_k not in by_anchor:
                continue
            leaf, lkey, ancestors, lparent, k = by_anchor[frame_k]
            if _node_key(group) in ancestors or (lkey, k) in excluded:
                continue
            sibling_boxes = _sibling_bounds(leaf, lparent, boxes, excluded)
            if sibling_boxes:
                hull = union(sibling_boxes)
                if _area(hull) > 0 and _intersection(frame_bbox, hull) >= 0.5 * _area(
                    hull
                ):
                    continue
            excluded.add((lkey, k))
            issues.append(
                dict(
                    node_id=leaf.get("node_id") or leaf.get("id"),
                    node_path=lkey,
                    name=leaf.get("name"),
                    box="b" + k,
                    bbox=boxes[k],
                    reason="foreign_parent_frame",
                    group=group.get("node_id") or group.get("id"),
                    group_name=group.get("name"),
                    covered=covered,
                    count=count,
                    frame_bbox=frame_bbox,
                )
            )
            new += 1
        if new:
            continue

        for leaf, lkey, ancestors, lparent, k in by_anchor.values():
            if not lparent or lparent.get("layout") not in ("row", "column"):
                continue
            sibling_boxes = _sibling_bounds(leaf, lparent, boxes, excluded)
            if len(sibling_boxes) < 2:
                continue
            hull = union(sibling_boxes)
            rect = boxes[k]
            axis = 0 if lparent.get("layout") == "column" else 1
            lo, hi = axis, axis + 2
            if rect[lo] > hull[hi]:
                gap, direction = rect[lo] - hull[hi], 1
            elif rect[hi] < hull[lo]:
                gap, direction = hull[lo] - rect[hi], -1
            else:
                continue
            extent = hull[hi] - hull[lo]
            if gap <= max(24, 0.15 * extent, 0.05 * size[axis]):
                continue
            if direction == 1 and rect[hi] >= size[axis] - 1:
                continue
            if direction == -1 and rect[lo] <= 1:
                continue
            hit = None
            for other, other_k, other_bbox, supported_n, count_n in supported:
                other_key = _node_key(other)
                if other_key in ancestors or other_key == lkey:
                    continue
                if _intersection(rect, other_bbox) < 0.5 * _area(rect):
                    continue
                hit = (other, other_k, other_bbox, supported_n, count_n)
                break
            if hit is None:
                continue
            other, other_k, other_bbox, supported_n, count_n = hit
            excluded.add((lkey, k))
            issues.append(
                dict(
                    node_id=leaf.get("node_id") or leaf.get("id"),
                    node_path=lkey,
                    name=leaf.get("name"),
                    box="b" + k,
                    bbox=rect,
                    reason="cross_axis_claim",
                    parent=lparent.get("node_id") or lparent.get("id"),
                    parent_layout=lparent.get("layout"),
                    sibling_hull=hull,
                    other_group=other.get("node_id") or other.get("id"),
                    other_group_name=other.get("name"),
                    other_frame="b" + other_k,
                    covered=supported_n,
                    count=count_n,
                    axis=axis,
                )
            )
            new += 1
        if not new:
            break
    return issues


def inspect(tree, boxes: BoxIndex, size):
    """Build the second-pass review report without changing any bindings."""
    root = tree["root"]
    viewport_area = size[0] * size[1]
    report = {"parents": [], "crossings": []}

    # Local checks compare siblings and suggest frames for their parent.
    _inspect_subtree(root, boxes, viewport_area, report)

    # Cross-branch checks need the whole tree, including other parents' frames.
    conflicts = detect_conflicts(root, boxes, size)
    _append_conflict_details(report, conflicts)
    return report


def _inspect_subtree(node, boxes, viewport_area, report):
    """Return box ID -> leaf IDs. Keep all claimants until the model reviews them."""
    if not node["children"]:
        if node["kind"] == "container":
            return {}
        return {key: [node["node_id"]] for key in node["anchors"]}

    owners = {}
    groups = []
    for child in node["children"]:
        claims = _inspect_subtree(child, boxes, viewport_area, report)
        for key, leaves in claims.items():
            owners.setdefault(key, []).extend(leaves)

        # A single box has no remaining extent if we remove it to test a crossing.
        if (
            child.get("node_id")
            and child["children"]
            and child["layout"] != "overlay"
            and len(claims) >= 2
        ):
            bounds = union([boxes[key] for key in claims])
            groups.append(SiblingGroup(child["node_id"], claims, bounds))

    # Children have already been inspected. Intentional layering must not
    # create sibling crossings here or enlarge an ancestor's measured extent.
    if node["layout"] == "overlay":
        return {}

    for left, right in combinations(groups, 2):
        crossing = _sibling_crossing(left, right, boxes, viewport_area)
        if crossing:
            report["crossings"].append(crossing)

    suggestion = _suggest_parent_frames(node, owners, boxes, viewport_area)
    if suggestion:
        report["parents"].append(suggestion)
    return owners


def _sibling_crossing(left: SiblingGroup, right: SiblingGroup, boxes, viewport_area):
    """Report substantial partial overlap. Tiny intersections and containment are common."""
    overlap = _intersection(left.bounds, right.bounds)
    smaller_area = min(_area(left.bounds), _area(right.bounds))
    fraction = overlap / smaller_area
    if overlap < 0.015 * viewport_area or not 0.2 <= fraction < 0.9:
        return None

    drivers = _crossing_drivers(left, right.bounds, boxes, overlap)
    drivers.extend(_crossing_drivers(right, left.bounds, boxes, overlap))
    return dict(
        siblings=[left.node_id, right.node_id],
        bounds=[left.bounds, right.bounds],
        fraction=round(fraction, 3),
        drivers=drivers,
    )


def _crossing_drivers(group: SiblingGroup, other_bounds, boxes, overlap):
    """Leave out one box at a time. Flag claims that explain at least half the overlap."""
    drivers = []
    for key, leaves in group.owners.items():
        remaining = union([boxes[k] for k in group.owners if k != key])
        reduction = 1 - _intersection(remaining, other_bounds) / overlap
        if reduction >= 0.5:
            drivers.append(
                dict(
                    group=group.node_id,
                    leaves=leaves,
                    box="b" + key,
                    reduction=round(reduction, 3),
                )
            )
    return drivers


def _suggest_parent_frames(node, owners, boxes, viewport_area):
    """Suggest outer frames only for sizable groups with three distinct anchors or more."""
    if not node.get("node_id") or len(owners) < 3:
        return None
    bounds = union([boxes[key] for key in owners])
    if _area(bounds) < 0.03 * viewport_area:
        return None
    frames = list(_frame_candidates(owners, bounds, boxes, viewport_area))
    if not frames:
        return None
    return dict(
        group=node["node_id"],
        name=node["name"][:48],
        count=len(owners),
        candidates=frames,
    )


def _append_conflict_details(report, conflicts):
    """Keep the compact prompt schema and omit empty conflict categories."""
    foreign, cross = [], []
    for issue in conflicts:
        if issue["reason"] == "foreign_parent_frame":
            foreign.append(
                {
                    "group": issue["group"],
                    "group_name": issue.get("group_name"),
                    "frame": issue["box"],
                    "bbox": issue.get("frame_bbox"),
                    "covered": issue["covered"],
                    "count": issue["count"],
                    "leaf": issue["node_id"],
                    "name": issue.get("name"),
                }
            )
        else:
            cross.append(
                {
                    "leaf": issue["node_id"],
                    "name": issue.get("name"),
                    "box": issue["box"],
                    "bbox": issue.get("bbox"),
                    "parent": issue.get("parent"),
                    "layout": issue.get("parent_layout"),
                    "sibling_hull": issue.get("sibling_hull"),
                    "other_frame": issue.get("other_frame"),
                    "other_group": issue.get("other_group"),
                    "supported": str(issue["covered"]) + "/" + str(issue["count"]),
                }
            )
    if foreign:
        report["foreign_frames"] = foreign
    if cross:
        report["cross_claims"] = cross


def prompt(report, required=()):
    if not any(report.values()):
        return ""
    schema = (
        f"Return conflicts for exactly {required} alongside the other maps."
        if required
        else "Keep the same response schema."
    )
    extra = ""
    if report.get("foreign_frames") or report.get("cross_claims"):
        extra = " foreign_frames names leaves claiming another branch's parent frame with strong descendant support; cross_claims names leaves far outside their sibling column or row and inside another branch's supported frame. Check these claims too, and keep valid overlays, containment, shared frames and edge-clipped items."
    return f"""
Spatial audit (read-only, before correction). Group IDs below identify # headings. For each parent, covered/count counts distinct descendant crops inside a candidate detector frame (>=95% of each crop). Outside lists possible mismatches, not proof. Frames are context only; never bind a frame to its children. A crossing fraction is the overlap relative to the smaller sibling extent. A driver is a leaf claim whose removal alone would reduce overlap by the stated fraction.
Check crossing drivers and outside claims FIRST against the numbered crops. Inspect both columns and nearby rows together. A shared crop can belong to a third leaf, not either current claimant. Check that the text itself matches. Reassign wrong claims to the correct leaf, or detach and predict if unsure. Preserve valid overflow and intentional overlays. Preserve group membership. Use verified outer frames or adjusted coordinates in regions for top-level IDs.{extra} {schema}
""" + json.dumps(report, ensure_ascii=False, separators=(",", ":"))


def required_leaves(tree, report):
    """List only flagged claims, including all owners of a shared crop."""
    flags = set()
    for issue in report.get("crossings", []):
        for driver in issue["drivers"]:
            flags.update(driver["leaves"])
    for group in report.get("parents", []):
        for frame in group["candidates"]:
            for ids in frame["outside"].values():
                flags.update(ids)
    for category in ("foreign_frames", "cross_claims"):
        for item in report.get(category, []):
            leaf = item.get("leaf")
            if isinstance(leaf, dict):
                leaf = leaf.get("id") or leaf.get("node_id")
            if leaf:
                flags.add(leaf)
    owners = {}
    for n in walk(tree["root"]):
        if _is_leaf(n):
            for k in n["anchors"]:
                owners.setdefault(k, set()).add(n["node_id"])
    for ids in owners.values():
        if len(ids) > 1:
            flags.update(ids)
    return sorted(flags)


def apply_decisions(patch, required, initial, boxes, size):
    """Apply decisions independently. bind validates geometry, settle_claims handles collisions."""
    entries = patch.get("conflicts")
    if not isinstance(entries, dict):
        entries = {}
    edits = patch.get("replace", {}).copy()
    issues = list(patch.get("review_issues", []))
    for uid in required:
        entry = entries.get(uid)
        if not isinstance(entry, dict):
            if uid not in edits:
                issues.append([uid, "missing conflict decision"])
            continue
        action = entry.get("decision")
        ids = entry.get("ids", [])
        if action == "keep":
            edits.pop(uid, None)
        elif action == "detach":
            edits[uid] = []
        elif action == "replace" and ids and valid_refs(ids, boxes):
            edits[uid] = ids
        else:
            issues.append([uid, "invalid conflict decision"])
            continue
        if edits.get(uid) == [] and uid not in patch.get("predict", {}):
            issues.append([uid, "detached without position"])
    return dict(patch, replace=edits, review_issues=issues)
