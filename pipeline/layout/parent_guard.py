"""Reject a detector boundary only when multiple independent branches disagree.

Use unique primary leaf anchors. Ignore model estimates, decoration and
background. Keep semantic nodes and re-evaluate dependent frames and crops.
"""

from collections import Counter

from anchorUICoder.common.geometry import _area, _intersection, union
from anchorUICoder.common.tree import walk

from . import bindings

CRITERION = {
    "min_independent_branches": 2,
    "min_reliable_boxes_per_branch": 2,
    "branch_outside_center_fraction_min": 0.75,
    "branch_hull_overlap_fraction_max": 0.25,
    "reliable_source": "production primary detector boxes referenced once by bound leaf nodes",
    "excluded": [
        "non-primary/supplemental anchors",
        "boxes claimed by more than one node",
        "decoration/background layer roles",
        "predictions without detector boxes",
        "container/non-leaf self anchors",
        "single-box or minority-outside branches",
    ],
    "fallback": "production leaf_review.bind content-range fallback after removing conflicting frame refs",
}


def _center(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def _inside(point, box):
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def _detector_ref_id(value):
    if (
        isinstance(value, str)
        and value.startswith("b")
        and len(value) > 1
        and value[1:].isdigit()
    ):
        return value[1:]
    return None


def _branch_evidence(branch, boxes, primary_ids, claim_counts):
    """Only unique primary detections on visible leaves can reject a frame."""
    for node in walk(branch):
        if (
            node.get("children")
            or node.get("kind") == "container"
            or node.get("supplemental")
        ):
            continue
        if ((node.get("layer") or {}).get("role") or "").lower() in (
            "decoration",
            "background",
        ):
            continue
        for ref in node.get("anchors", ()):
            rect = boxes.get(ref)
            if (
                ref in primary_ids
                and claim_counts.get(ref) == 1
                and rect
                and _area(rect) > 0
            ):
                yield ref


def analyze_region(region, boxes, primary_ids, claim_counts, patch_regions=None):
    """Return structured pre-filter evidence and conflict status for one top-level region."""
    frame = list(region["bbox"])
    frame_source = region.get("frame_source")
    uid = region.get("node_id") or region.get("id")
    spec = (patch_regions or {}).get(uid)
    patch_ref = None
    if isinstance(spec, dict):
        patch_ref = _detector_ref_id(spec.get("ref"))
    own_anchors = list(region.get("anchors", []) or [])
    detector_refs = []
    candidates = []
    if patch_ref:
        candidates.append(patch_ref)
    candidates.extend(k for k in own_anchors if k not in candidates)
    if frame_source == "detector":
        for k in candidates:
            if k in boxes and [round(v) for v in boxes[k]] == [round(v) for v in frame]:
                detector_refs.append(k)
    branch_stats = []
    qualifying = []
    for branch in region.get("children", []) or []:
        reliable = list(_branch_evidence(branch, boxes, primary_ids, claim_counts))
        n = len(reliable)
        outside = 0
        hull = None
        overlap_fraction = None
        outside_fraction = None
        if n:
            outside = sum(not _inside(_center(boxes[k]), frame) for k in reliable)
            outside_fraction = outside / n
            hull = union([boxes[k] for k in reliable])
            overlap = _intersection(frame, hull)
            overlap_fraction = overlap / _area(hull) if _area(hull) else None
        qualifies = bool(
            n >= CRITERION["min_reliable_boxes_per_branch"]
            and outside_fraction is not None
            and outside_fraction >= CRITERION["branch_outside_center_fraction_min"]
            and overlap_fraction is not None
            and overlap_fraction <= CRITERION["branch_hull_overlap_fraction_max"]
        )
        row = {
            "branch_id": branch.get("id"),
            "branch_node_id": branch.get("node_id"),
            "branch_name": branch.get("name"),
            "reliable_boxes": n,
            "outside_centers": outside,
            "outside_fraction": round(outside_fraction, 4)
            if outside_fraction is not None
            else None,
            "hull": list(hull) if hull else None,
            "hull_frame_overlap_fraction": round(overlap_fraction, 4)
            if overlap_fraction is not None
            else None,
            "qualifies_outside_branch": qualifies,
            "boxes": ["b" + k for k in reliable],
        }
        branch_stats.append(row)
        if qualifies:
            qualifying.append(row)
    conflict = bool(
        frame_source == "detector"
        and detector_refs
        and len(qualifying) >= CRITERION["min_independent_branches"]
    )
    return {
        "region_node_id": uid,
        "region_id": region.get("id"),
        "region_name": region.get("name"),
        "frame_source": frame_source,
        "frame_bbox": frame,
        "patch_region_spec": spec,
        "patch_ref": "b" + patch_ref if patch_ref else None,
        "own_anchors": own_anchors,
        "detector_frame_refs": ["b" + k for k in detector_refs],
        "detector_frame_ids": detector_refs,
        "branches": branch_stats,
        "qualifying_branch_ids": [b["branch_id"] for b in qualifying],
        "qualifying_branch_count": len(qualifying),
        "conflict": conflict,
    }


def _rejected_frame(region, analysis):
    """Remove only the rejected boundary references on a shallow region copy."""
    rejected = set(analysis["detector_frame_ids"])
    removed = [ref for ref in region["original_ids"] if ref[1:] in rejected]
    corrected = dict(region)
    corrected["original_ids"] = [
        ref for ref in region["original_ids"] if ref[1:] not in rejected
    ]
    for field in ("anchors", "unknown"):
        corrected[field] = [key for key in region[field] if key not in rejected]
    patch_ref = analysis["patch_ref"]
    decision = dict(
        region_node_id=region["node_id"],
        region_name=region["name"],
        original_frame_source=region["frame_source"],
        original_bbox=region["bbox"],
        detector_frame_refs=analysis["detector_frame_refs"],
        patch_region_spec=analysis["patch_region_spec"],
        patch_ref=patch_ref,
        removed_patch_region_ref=patch_ref
        if patch_ref in analysis["detector_frame_refs"]
        else None,
        removed_own_ids=removed,
        qualifying_branches=[
            b for b in analysis["branches"] if b["qualifies_outside_branch"]
        ],
        all_branches=analysis["branches"],
    )
    return corrected, decision


def bind_with_guard(data, patch, boxes, size, *, primary=None):
    """Bind once. A rejected boundary never requires rebuilding the semantic tree."""
    primary = boxes if primary is None else primary
    tree = bindings.bind_nodes(data, patch, boxes, size, primary)
    node_issues = len(tree["review_issues"])
    bindings.apply_evidence(tree, data, patch, boxes, size, primary)
    root = tree["root"]
    regions = root["children"]
    counts = Counter(k for n in walk(root) for k in n.get("anchors", ()))
    specs = patch.get("regions")
    analyses = [
        analyze_region(
            r, boxes, primary, counts, specs if isinstance(specs, dict) else {}
        )
        for r in regions
    ]
    decisions = []
    guard = dict(
        criterion=CRITERION,
        triggered=any(a["conflict"] for a in analyses),
        decisions=decisions,
        regions_checked=analyses,
        leaf_changes=None,
        adjacent_regions_unchanged=None,
    )
    if not guard["triggered"]:
        return tree, guard

    before = _snapshot(tree)
    rejected = set()
    for i, analysis in enumerate(analyses):
        if analysis["conflict"]:
            regions[i], decision = _rejected_frame(regions[i], analysis)
            decisions.append(decision)
            rejected.add(decision["region_node_id"])

    # Only regenerate the dependent metadata. Never reparse the model's tree.
    del tree["review_issues"][node_issues:]
    bindings.apply_evidence(tree, data, patch, boxes, size, primary, rejected=rejected)
    frames = {r["node_id"]: r for r in regions}
    for d in decisions:
        region = frames[d["region_node_id"]]
        d.update(
            fallback_bbox=region["bbox"],
            fallback_frame_source=region["frame_source"],
            fallback_anchors=list(region["anchors"]),
            bad_frame_anchor_removed_from_region=all(
                k[1:] not in region["anchors"] for k in d["detector_frame_refs"]
            ),
            fallback_uses_not_detector=region["frame_source"] != "detector",
        )
    leaves, adjacent = before
    after, current = _snapshot(tree)
    changed = sorted(
        str(k) for k in leaves.keys() | after.keys() if leaves.get(k) != after.get(k)
    )
    guard["leaf_changes"] = dict(unchanged=not changed, changed_keys=changed[:20])
    guard["adjacent_regions_unchanged"] = {
        uid: {
            field + "_unchanged": value == current[uid][field]
            for field, value in fields.items()
        }
        for uid, fields in adjacent.items()
        if uid not in rejected
    }
    return tree, guard


def _snapshot(tree):
    """Keep only values checked for unintended changes on the rare fallback path."""
    leaves, frames = {}, {}
    for region in tree["root"]["children"]:
        uid = region["node_id"]
        frames[uid] = {
            k: tuple(region[k]) if isinstance(region[k], list) else region[k]
            for k in ("bbox", "frame_source", "anchors")
        }
        for node in walk(region):
            if not node["children"] and node["kind"] != "container":
                leaves[uid, node["node_id"]] = (
                    tuple(node["anchors"]),
                    tuple(node.get("prediction", ())),
                    node["kind"],
                    node["name"],
                )
    return leaves, frames
