"""Build the two model inputs from one filtered visual forest."""

from anchorUICoder.common.files import _save_json
from anchorUICoder.common.structures import VisualForest
from anchorUICoder.llm.messages import _image_part, _text_part
from anchorUICoder.pipeline.detection.forest import unified_forest

from . import leaf_prompts


def forest_parts(image, boxes, forest, out):
    index = {n["id"]: n for n in forest["nodes"]}
    lines = []
    ids = []

    def walk(k, depth):
        n = index[k]
        lines.append(
            "  " * depth
            + f"{'b' + k if k in boxes else k} {n['kind']} "
            + " ".join(map(str, n["bbox"]))
        )
        if k in boxes:
            ids.append(k)
        for child in n["children"]:
            walk(child, depth + 1)

    for k in forest["root_children"]:
        walk(k, 0)
    forest_text = (
        "Visual forest: approximate detector relations. Each line is "
        "bN kind x1 y1 x2 y2; indentation means approximate containing parent; "
        "coordinates are original viewport pixels [left,top,right,bottom]; "
        "region and block are detector hints only, not semantic types; "
        "the forest hierarchy is approximate, not the final layout: "
        "regroup, split, merge and omit noise freely, and include visible "
        "content even when no box covers it.\n"
        f"Viewport {image.width}x{image.height}.\n" + "\n".join(lines)
    )
    parts = [
        _image_part(image, 1440, 1600),
        _text_part(forest_text),
    ]
    for stale in out.glob("index-*.png"):
        if stale.stem.removeprefix("index-").isdigit():
            stale.unlink()
    return parts, set(ids)


def build_forest(paths, image, raw) -> VisualForest:
    out = paths.forest
    full, primary = unified_forest(raw, image.size)
    _save_json(paths.forest_data, full)
    _save_json(out / "primary-forest.json", primary)
    boxes = {n["id"]: n["bbox"] for n in full["nodes"]}
    main = {n["id"]: n["bbox"] for n in primary["nodes"]}
    parts, allowed = forest_parts(image, main, primary, out)
    parts.extend(leaf_prompts.crop_sheet_parts(image, main, out, _image_part))
    extra = {k: v for k, v in boxes.items() if k not in allowed}
    review_parts = parts
    _save_json(
        out / "supplement.json",
        dict(
            accepted={n["id"]: n for n in full["nodes"] if n["id"] in extra},
            rejected=full["removed"],
        ),
    )
    if extra:
        folder = out / "supplement"
        folder.mkdir(exist_ok=True)
        review_parts, _ = forest_parts(image, boxes, full, folder)
        review_parts.extend(parts[2:])
        review_parts.append(
            _text_part(
                f"Supplemental crops b{len(main) + 1} to b{len(boxes)} (scores 0.25 to below 0.30). Their positions and containment are included in the unified forest above. All earlier IDs are primary."
            )
        )
        review_parts.extend(
            leaf_prompts.crop_sheet_parts(image, extra, folder, _image_part)
        )
    return VisualForest(
        boxes=boxes, primary_ids=allowed, parts=parts, review_parts=review_parts
    )
