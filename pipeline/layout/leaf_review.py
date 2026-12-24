"""Two independent requests: a coordinate-free tree and a binding, region and artwork review."""

from anchorUICoder.common.files import _save_json
from anchorUICoder.common.structures import VisualForest
from anchorUICoder.llm import CONFIG
from anchorUICoder.llm.request import StageValidationError

from . import leaf_prompts, parent_guard, parent_review, supplement
from .bindings import bind
from .parsing import parse_plan, parse_review


def plan_tree(paths, image, forest: VisualForest, gateway, request):
    boxes = forest.boxes
    folder = paths.responses
    try:
        data = request(
            gateway,
            folder,
            "semantic-tree",
            leaf_prompts.PLAN,
            forest.parts,
            parse_plan,
            CONFIG.tree_max_tokens,
        )
    except StageValidationError as error:
        # No trustworthy identities remain to review. Keep the original image
        # and optional detector crops available without inventing page contents.
        if isinstance(error.__cause__, OSError):
            raise
        data = {
            "regions": [{"id": "n1", "name": "Page"}],
            "fallback": "no reliable tree",
        }
        patch = {"replace": {}, "predict": {}, "skipped": True}
        tree = bind(data, patch, boxes, image.size, primary=forest.primary_ids)
        tree["review_issues"].append(["root", "semantic tree unavailable"])
        tree["fallback"] = "no reliable tree"
        _save_json(paths.semantic, data)
        _save_json(paths.review, patch)
        _save_json(paths.reviewed, tree)
        print(
            "No valid semantic tree. Using screenshot and spare crops only.", flush=True
        )
        return tree
    
    _save_json(paths.semantic, data)
    if any(not isinstance(r, dict) or "kind" in r for r in data["regions"]):
        data = supplement.normalize(data)
        
    guide = supplement.GUIDE if len(boxes) > len(forest.primary_ids) else ""
    initial = bind(
        data, {"replace": {}, "predict": {}}, boxes, image.size, primary=forest.primary_ids
    )
    report = parent_review.inspect(initial, boxes, image.size)
    required = parent_review.required_leaves(initial, report)
    _save_json(paths.layout / "parent-review.json", report)
    recovery = {}

    def parser(text):
        parsed = parse_review(text, recovery=recovery)
        if required:
            return parent_review.apply_decisions(
                parsed, required, initial, boxes, image.size
            )
        return parsed

    prompt = guide + leaf_prompts.review(
        data, image.size, audit=True, required=required
    )
    prompt += parent_review.prompt(report, required)
    try:
        patch = request(
            gateway,
            folder,
            "leaf-review",
            prompt,
            forest.review_parts,
            parser,
            CONFIG.review_max_tokens,
        )
    except StageValidationError:
        # The initial tree remains usable if review exhausts the normal retries.
        patch = {**recovery, "replace": {}, "predict": {}, "skipped": True}
        print("leaf-review unavailable, preserving initial bindings", flush=True)
    _save_json(paths.review, patch)

    tree, guard = parent_guard.bind_with_guard(
        data, patch, boxes, size=image.size, primary=forest.primary_ids
    )
    _save_json(paths.layout / "parent-guard.json", guard)
    supplement.settle_claims(tree, boxes)
    if patch.get("skipped"):
        tree["review_issues"].append(["root", "leaf review unavailable"])
    _save_json(paths.reviewed, tree)
    return tree
