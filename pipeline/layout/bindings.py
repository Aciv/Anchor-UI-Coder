"""Apply leaf, region, and crop decisions to the semantic tree."""

from anchorUICoder.common.geometry import union
from anchorUICoder.common.tree import walk

from . import leaf_prompts
from .leaf_prompts import is_group_node

COMPONENTS = {"input", "textarea", "select", "button", "checkbox", "link"}
KINDS = {"text", "control", "image", "icon", "container", "unknown"}


def valid_refs(ids, boxes):
    return isinstance(ids, list) and all(
        isinstance(i, str) and i.startswith("b") and i[1:] in boxes for i in ids
    )


def _valid_rect(rect, size):
    return (
        isinstance(rect, list)
        and len(rect) == 4
        and all(type(v) is int for v in rect)
        and 0 <= rect[0] < rect[2] <= size[0]
        and 0 <= rect[1] < rect[3] <= size[1]
    )


def bind(data, patch, boxes, size, *, primary=None):
    primary = boxes if primary is None else primary
    tree = bind_nodes(data, patch, boxes, size, primary)
    return apply_evidence(tree, data, patch, boxes, size, primary)


def bind_nodes(data, patch, boxes, size, primary):
    """Keep the model ID for auditing, and assign the renderer its usual path ID."""
    issues = list(patch.get("review_issues", []))
    reviewable = set()
    owned = set()
    groups = []

    def convert(row, path):
        uid, name, kind, layout, ids, kids = leaf_prompts.fields(row)
        prev = list(dict.fromkeys(ids))
        group = is_group_node(kind, kids, prev)
        refs = [i for i in prev if i[1:] in primary]
        node = dict(
            node_id=uid,
            name=name,
            kind=kind,
            layout=layout,
            children=[convert(c, f"{path}.{i}") for i, c in enumerate(kids, 1)],
            original_ids=prev,
        )
        if isinstance(row, dict) and "kind" not in row:
            if row.get("visual") in ("text", "image", "vector"):
                node["visual"] = row["visual"]
            if kids and layout == "leaf":
                node["layout"] = "flow"
        if kind in COMPONENTS:
            node.update(kind="control", component=kind)
        elif kind == "heading":
            node.update(kind="text", text_role="heading")
        elif kind not in KINDS:
            node.update(kind="unknown")
        if not group:
            reviewable.add(uid)
            if uid in patch["replace"]:
                values = patch["replace"][uid]
                if valid_refs(values, boxes):
                    refs = list(dict.fromkeys(values))
                else:
                    issues.append([uid, "invalid replacement"])
            if uid in patch["predict"]:
                b = patch["predict"][uid]
                if refs:
                    issues.append([uid, "prediction conflicts with binding"])
                elif _valid_rect(b, size):
                    node["prediction"] = b
                else:
                    issues.append([uid, "invalid prediction"])
        node["anchors"] = [i[1:] for i in refs]
        if any(k not in primary for k in node["anchors"]):
            node["supplemental"] = True
        node["unknown"] = [i[1:] for i in prev if i[1:] not in primary]
        node["id"] = path
        if group:
            groups.append(node)
        else:
            # Detached leaf claims must not be promoted to wrapper boundaries.
            owned.update(i[1:] for i in prev)
            owned.update(node["anchors"])
        return node

    regions = [convert(r, f"r{i}") for i, r in enumerate(data["regions"], 1)]
    for uid in sorted((patch["replace"].keys() | patch["predict"].keys()) - reviewable):
        issues.append([uid, "not a reviewable leaf"])

    for group in groups:
        group["anchors"] = [k for k in group["anchors"] if k not in owned]

    return dict(
        typed=True,
        base=str(data.get("base") or "14px Arial"),
        images=[],
        root=dict(
            id="root",
            kind="container",
            layout="flow",
            name="page",
            bbox=[0, 0, *size],
            children=regions,
        ),
        frame_source=None,
        review_issues=issues,
    )


def apply_evidence(tree, data, patch, boxes, size, primary, *, rejected=()):
    """Attach assets and region frames after node ownership has been settled."""
    regions = tree["root"]["children"]
    issues = tree["review_issues"]
    nodes = {n["node_id"]: n for r in regions for n in walk(r)}
    if rejected:
        # Re-evaluate ownership-dependent assets after dropping a frame ID.
        for node in nodes.values():
            for field in ("skip_crop", "candidate_crops", "layer"):
                node.pop(field, None)
        for region in regions:
            region.pop("bbox", None)
            region.pop("frame_source", None)

    viewport = [0, 0, *size]
    frames = {r["node_id"]: r for r in regions}

    def entries(field):
        values = patch.get(field, {})
        if not isinstance(values, dict):
            issues.append(["root", "invalid " + field])
            return ()
        return values.items()

    for uid, spec in entries("regions"):
        rect, source = reviewed_rect(spec, "bbox", boxes, size)
        if uid not in frames or rect is None:
            issues.append([uid, "invalid regions"])
            continue
        if uid not in rejected:
            frames[uid].update(bbox=rect, frame_source=source)

    tree["images"] = _bind_assets(
        nodes, entries("assets"), data.get("art", {}), boxes, primary, size, issues
    )
    for region in regions:
        if "bbox" not in region:
            infer_frame(region, boxes, viewport, single=len(regions) == 1)

    tree["frame_source"] = frame_source(regions)
    return tree


def reviewed_rect(spec, key, boxes, size):
    """Explicit original pixels and a detector reference are alternative choices."""
    if not isinstance(spec, dict) or ("ref" in spec) == (key in spec):
        return None, None
    if "ref" in spec:
        ref = spec["ref"]
        if isinstance(ref, str) and ref.startswith("b") and ref[1:] in boxes:
            return boxes[ref[1:]], "detector"
        return None, None
    b = spec[key]
    if _valid_rect(b, size):
        return b, "model"
    return None, None


def frame_source(regions):
    sources = {r["frame_source"] for r in regions}
    return next(iter(sources)) if len(sources) == 1 else "mixed"


def infer_frame(region, boxes, viewport, *, single):
    """Use measured content only. Free predictions cannot set a region boundary."""
    own = region["anchors"]
    evidence = []
    for node in walk(region):
        evidence.extend(boxes[k] for k in node["anchors"])
        if "layer" in node:
            evidence.append(node["layer"]["crop"])
    if not evidence or (single and not own):
        region.update(bbox=viewport, frame_source="viewport")
        return
    extent = union(evidence)
    direct = len(own) == 1 and extent == list(boxes[own[0]])
    region.update(bbox=extent, frame_source="detector" if direct else "content")


def _bind_assets(nodes, entries, proposals, boxes, primary, size, issues):
    """Explicit review decisions take priority over first-pass proposals."""
    images = []
    decisions = dict(entries)
    if isinstance(proposals, dict):
        for uid, ref in proposals.items():
            if uid in decisions:
                continue
            owner = nodes.get(uid)
            if (
                owner
                and isinstance(ref, str)
                and ref in owner["original_ids"]
                and ref[1:] in owner["anchors"]
                and ref[1:] in primary
            ):
                decisions[uid] = {"ref": ref}
            else:
                issues.append([uid, "stale or invalid art reference"])
    for uid, value in decisions.items():
        # Some responses key a crop by its own detector ID. Only recover
        # unambiguous ownership, never guess a node from its ordinal.
        owner = nodes.get(uid)
        if not owner and uid.startswith("b") and uid[1:] in boxes:
            matches = [n for n in nodes.values() if uid[1:] in n["anchors"]]
            if len(matches) == 1 and matches[0]["node_id"] not in decisions:
                owner = matches[0]
        if owner and value == []:
            owner["skip_crop"] = True
            continue
        specs = value if isinstance(value, list) else [value]
        for spec in specs:
            rect, source = reviewed_rect(spec, "crop", boxes, size)
            if (
                owner is None
                or rect is None
                or (uid.startswith("b") and spec.get("ref", uid) != uid)
            ):
                issues.append([uid, "invalid assets"])
                continue
            if len(specs) > 1:
                # Preserve per-owner identity even when the group has no image leaves.
                crops = owner.setdefault("candidate_crops", [])
                if rect not in crops:
                    crops.append(rect)
                if rect not in images:
                    images.append(rect)
                continue
            layer = dict(crop=rect, reviewed_anchor=source == "detector")
            if spec.get("role") in (
                "background",
                "decoration",
                "content",
                "foreground",
            ):
                layer["role"] = spec["role"]
            covers = spec.get("covers")
            if isinstance(covers, list) and all(isinstance(i, str) for i in covers):
                layer["covers"] = covers
            owner["layer"] = layer

    return images
