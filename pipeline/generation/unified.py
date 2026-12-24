"""Render contract projected from resolved evidence. All geometry is slot-local."""

from anchorUICoder.common.geometry import _area, _intersection, union

from .sibling_hints import sequence_hints


def _grade(item, node, extent, complete, audit, top):
    """Grade positional evidence, not detector category or semantic correctness."""
    box = item.get("box")
    if top:
        level = "high" if node.get("frame_source") == "detector" else "medium"
    elif box and extent and _intersection(box, extent) < _area(extent) / 2:
        # Often a small label, icon or group of details was attached to a
        # wrapper. Retain it in the audit but never propagate it as an origin.
        rejected = item.pop("box")
        if audit is not None:
            audit["rejected_box"] = rejected
        item.pop("source", None)
        item["contentBox"] = extent
        if item.get("asset"):
            item.setdefault("crop", box)
        level = "low"
    elif not box:
        # No independent wrapper is normal. A measured set of children
        # still locates the content, without establishing the outer padding.
        if extent:
            kids = item.get("children", [])
            level = (
                "high"
                if complete and all(c.get("confidence") == "high" for c in kids)
                else "medium"
            )
        else:
            level = "low"
    elif node.get("kind") == "image" and item.get("asset") and not item.get("crop"):
        level = (
            "high"
            if node["artwork"].get("crop_source") in ("direct", "anchor")
            else "medium"
        )
    elif len(node.get("usable", [])) != 1 or node.get("supplemental"):
        level = "medium"
    elif node["kind"] == "container" and not extent:
        level = "medium"
    else:
        level = "high"
    if node.get("geometry_conflicts"):
        if not node.get("usable"):
            level = "low"
        elif level == "high":
            level = "medium"
    item["confidence"] = level
    if audit is not None:
        audit["confidence"] = level


def project(slot, audit=None):
    x, y, _, _ = slot["bbox"]

    def local(b):
        return [v - (x, y)[i % 2] for i, v in enumerate(b)] if b else None

    def visit(n, top=False):
        uid = n["id"]
        if audit is not None:
            audit[uid] = {
                k: n[k]
                for k in (
                    "anchors",
                    "usable",
                    "soft_anchors",
                    "ignored",
                    "center",
                    "unknown",
                    "position_check",
                    "geometry_conflicts",
                )
                if n.get(k)
            }
        item = dict(id=uid, name=n["name"])
        if not slot.get("whole_page"):
            item["type"] = n["kind"]
        if n.get("visual"):
            item["visual"] = n["visual"]
        if n.get("painted_by"):
            item["coveredIfUsed"] = n["painted_by"]
        if n.get("candidates_art"):
            item["candidateImages"] = [
                dict(asset=a["asset"], crop=local(a["crop"]))
                for a in n["candidates_art"]
            ]
        if not top and n.get("frame_source") and n.get("bbox"):
            item["regionHint"] = local(n["bbox"])
        if n.get("text") and n["text"] != n["name"]:
            item["text"] = n["text"]
        if n.get("component"):
            item["component"] = n["component"]
        art = n.get("artwork", {})
        crop = local(art.get("crop"))
        box = (
            local(slot["bbox"])
            if top
            else (local(n.get("evidence")) if n.get("usable") else None)
        )
        if box or crop:
            item["box"] = box or crop
            item["source"] = "region" if top else ("anchor" if box else "crop")
        if not box and not crop and n.get("prediction"):
            item["estimate"] = local(n["prediction"])
        if n.get("text_role"):
            item["textRole"] = n["text_role"]
        if art.get("asset"):
            item["asset"] = art["asset"]
            item["assetOrigin"] = art.get("origin") or (
                "screenshot" if crop else "resource"
            )
            if crop and box and crop != box:
                item["crop"] = crop
        layer = {k: n["layer"][k] for k in ("role", "z") if k in n.get("layer", {})}
        if layer:
            item["layer"] = layer
        style = {
            key: n[k]
            for k, key in (
                ("fill", "fill"),
                ("ink", "ink"),
                ("font_px", "fontSize"),
                ("line_height", "lineHeight"),
                ("inset_x", "insetX"),
            )
            if n.get(k) is not None
        }
        if n.get("label_bbox"):
            style["textBox"] = local(n["label_bbox"])
        if style:
            item["style"] = style
        extent = None
        complete = False
        visible = n["children"]
        if visible:
            item["relation"] = n["layout"]
            kids = [visit(c) for c in visible]
            rects = [
                None
                if c.get("layer", {}).get("role") == "decoration"
                else c.get("box") or c.get("contentBox")
                for c in kids
            ]
            known = [r for r in rects if r]
            extent = union(known) if known else None
            if len(known) >= 2:
                complete = len(known) == len(kids)
                if extent != box:
                    item["contentBox"] = extent
                if n["layout"] != "overlay":
                    runs = sequence_hints(visible, rects)
                    if runs:
                        item["runs"] = runs
            for key in ("repeat_style", "row_hint"):
                if n.get(key):
                    item[key] = n[key]
            item["children"] = kids
        if slot.get("grade_geometry"):
            _grade(
                item,
                n,
                extent,
                complete,
                audit[uid] if audit is not None else None,
                top,
            )
        return item

    return visit(slot["branches"][0], True)


def whole_page(root, size):
    return dict(
        bbox=[0, 0, *size],
        branches=[root],
        whole_page=True,
        dom_ids="key",
        grade_geometry=True,
    )
