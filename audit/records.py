"""Persist request usage and resolved layout evidence for offline audits."""

import json
from collections import Counter


def usage(out, requests):
    total = Counter()
    for path in (out / "responses").glob("*response-*.json"):
        if not any(path.name.startswith(r["prefix"] + "-response-") for r in requests):
            continue
        u = json.loads(path.read_text()).get("usage", {})
        details = u.get("completion_tokens_details") or {}
        total.update(
            visible=details.get(
                "text_tokens",
                u.get("completion_tokens", 0) - details.get("reasoning_tokens", 0),
            ),
            requests=1,
            prompt=u.get("prompt_tokens", 0),
            completion=u.get("completion_tokens", 0),
            reasoning=details.get("reasoning_tokens", 0),
            total=u.get("total_tokens", 0),
        )
    return dict(total)


def tree_record(root):
    """One persisted tree: structure, anchors, attributes, layout, measure, DOM."""
    attrs = (
        "fill",
        "ink",
        "ink_bbox",
        "label_bbox",
        "sample_bbox",
        "font_px",
        "line_height",
        "inset_x",
        "sample",
        "row_hint",
        "repeat_style",
        "component",
    )

    def clean(n):
        record = {
            k: n[k]
            for k in (
                "id",
                "kind",
                "name",
                "text",
                "bbox",
                "center",
                "proposed_bbox",
                "anchors",
                "usable",
                "soft_anchors",
                "ignored",
                "unknown",
                "position_check",
                "artwork",
                "painted_by",
                "layer",
            )
            if n.get(k) not in (None, [], {})
        }
        a = {k: n[k] for k in attrs if n.get(k) is not None}
        if a:
            record["attrs"] = a
        if n.get("layout"):
            record["layout"] = n["layout"]
        if n.get("strategy"):
            record["layout"] = n["strategy"]
        if n.get("constraint"):
            c = n["constraint"]
            record["measure"] = {
                k: c[k]
                for k in (
                    "source",
                    "target",
                    "hints",
                    "confidence",
                    "width_from",
                    "height_from",
                    "row_counts",
                    "items",
                    "written",
                    "binding",
                    "skip",
                    "partial",
                    "expanded",
                    "overlaps",
                    "raise",
                    "trimmed_from",
                    "fit",
                    "duplicate_of",
                )
                if c.get(k) not in (None, [], {})
            }
        if n.get("validation"):
            record["dom"] = n["validation"]
        if n.get("children"):
            record["children"] = [clean(c) for c in n["children"]]
        return record

    return clean(root)
