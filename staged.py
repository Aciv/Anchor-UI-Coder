"""Generate one page. No reporting, post-render checks or screenshot fallback."""

import json

from PIL import Image

from .common.files import _save_json
from .common.paths import PagePaths
from .llm.client import Gateway
from .llm.request import _request
from .pipeline.generation import coverage, page_input, unified
from .pipeline.generation.document import validate
from .pipeline.layout import layout_tree, leaf_review
from .pipeline.layout.forest_input import build_forest
from .pipeline.sources.export import export_assets
from .pipeline.sources.typography import fit_labels


def prepare(paths, image, gateway):
    image.save(paths.reference)
    raw = json.loads(paths.detection.read_text())
    if (raw["width"], raw["height"]) != image.size:
        raise ValueError("Detector dimensions do not match")
    forest = build_forest(paths, image, raw)
    # stage 2
    tree = leaf_review.plan_tree(paths, image, forest, gateway, _request)

    # stage 3
    plan = layout_tree.resolve(tree, forest.boxes, image)
    if tree.get("fallback"):
        plan["fallback"] = tree["fallback"]
    fit_labels(plan["root"], image, paths.grounding)
    _save_json(paths.plan, plan)
    return plan


def details(paths, image, plan, gateway, *, tree_only):
    output = paths.generation if tree_only else paths.final
    output.mkdir(parents=True, exist_ok=True)
    structure = export_assets(plan, image, output)
    _save_json(paths.assets, structure)
    page = unified.whole_page(plan["root"], image.size)
    page["unified"] = coverage.project(unified.project(page))
    _save_json(paths.flow, {"s1": page["unified"]})
    prompt, parts = page_input.context(
        image, page, structure, plan["base"], output, sheets_dir=paths.generation
    )
    if tree_only:
        _save_json(
            paths.generation / "input-preview.json",
            dict(prompt=prompt, inputs=[p.get("text", "[image]") for p in parts]),
        )
        return
    document = _request(
        gateway,
        paths.responses,
        "standalone-html",
        prompt,
        parts,
        lambda text: validate(text, structure),
        gateway.html_tokens,
    )
    paths.html.write_text(document, encoding="utf-8")


def run(key, path, root, args):
    paths = PagePaths(root, key)
    # prepare folder
    paths.prepare()
    with Image.open(path) as source:
        image = source.convert("RGB")

    gateway = Gateway(args.port, args.timeout, resume=True)
    gateway.html_tokens = args.html_max_tokens
    try:
        plan = prepare(paths, image, gateway)
        # stage 4
        details(paths, image, plan, gateway, tree_only=args.tree_only)
    finally:
        _save_json(paths.context, gateway.requests)
    return dict(
        state="tree_only" if args.tree_only else "generated",
        images=len(plan["images"]),
        fallback=plan.get("fallback"),
    )
