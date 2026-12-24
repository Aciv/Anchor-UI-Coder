"""Export local artwork and assemble the whole-page generation request."""

from collections import Counter

from anchorUICoder.common.geometry import _area, _intersection
from anchorUICoder.common.tree import walk
from anchorUICoder.llm.messages import _image_parts, _json_text, _text_part
from anchorUICoder.pipeline.sources import asset_sheets

from . import coverage


def palette(image):
    return [
        "#%02x%02x%02x" % rgb
        for rgb, n in Counter(
            image.get_flattened_data()
            if hasattr(image, "get_flattened_data")
            else image.getdata()
        ).most_common(14)
        if n >= 12
    ]


def relative(b, slot):
    return [v - slot[i % 2] for i, v in enumerate(b)]


def crop_contents(branches, assets, slot):
    """Report full containment in slot pixels without changing the semantic tree."""
    inside = {}
    for branch in branches:
        for node in walk(branch):
            if node.get("painted_by"):
                continue
            box = node.get("label_bbox") or node.get("evidence") or node.get("bbox")
            if not box or _area(box) <= 0:
                continue
            local = relative(box, slot)
            for path, crop in assets.items():
                if path == node.get("artwork", {}).get("asset"):
                    continue
                if _intersection(local, crop) == _area(local):
                    inside.setdefault(path, []).append(node["id"])
    return inside


def context(image, slot, structure, base, out, *, sheets_dir=None):
    parts = _image_parts(image)
    parts.extend(asset_sheets.sheets(out, structure, sheets_dir=sheets_dir))
    view = slot["unified"]
    files = structure["root"]["children"]
    assets = {a["asset"]: a["bbox"] for a in files if _area(a["bbox"]) > 0}
    linked = {n.get("asset") for n in walk(view)}
    linked.update(a["asset"] for n in walk(view) for a in n.get("candidateImages", []))
    extra = {k: v for k, v in assets.items() if k not in linked}
    hint = f"Page {image.width}x{image.height} colors " + " ".join(palette(image)[:7])
    if extra:
        hint += " unassigned screenshot crops " + _json_text(extra)
    hint += "\n" + _json_text(view)
    crops = {
        a["asset"]: a["bbox"]
        for a in files
        if a.get("origin") != "resource" and not a.get("spare")
    }
    inside = crop_contents(slot["branches"], crops, slot["bbox"])
    if inside:
        hint += (
            "\nFully enclosed evidence (verify visually, paint once): "
            + _json_text(inside)
        )
    parts.append(_text_part(hint))
    prompt = coverage.PAGE_PROMPT.format(markers=coverage.MARKERS[slot["dom_ids"]])
    prompt += "\nSuggested base font: " + base
    if any(n.get("estimate") for n in walk(view)):
        prompt += "\nAn estimate is an uncertain slot-local xyxy hint for an unbound leaf. Check it against the screenshot and sibling order. Never use it as a fixed position, size or image crop."
    return prompt + coverage.hints({"s1": slot}), parts
