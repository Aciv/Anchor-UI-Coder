"""Audit a saved batch without running detection, generation or model calls."""

import argparse
import json
from pathlib import Path

from PIL import Image

from ..common.files import _save_json
from ..common.paths import PagePaths, link
from ..evaluation import consistency, content_audit, tree_bindings
from ..evaluation.browser import browser_renderer
from ..evaluation.metrics import evaluate
from ..pipeline.generation import unified
from . import layout_plan, tree_view
from .batch import publish
from .records import tree_record, usage


def inspect_page(paths, state):
    out = paths.audit
    out.mkdir(parents=True, exist_ok=True)
    plan = json.loads(paths.plan.read_text())
    with Image.open(paths.reference) as src:
        image = src.convert("RGB")
    layout_plan.bind(plan["root"])
    page = unified.whole_page(plan["root"], image.size)
    anchors = {}
    unified.project(page, anchors)
    _save_json(out / "anchor-audit.json", anchors)
    tree = tree_record(plan["root"])
    _save_json(out / "tree.json", tree)
    requests = json.loads(paths.context.read_text())
    report = dict(
        state=state, fallback=plan.get("fallback"), tokens=usage(paths.llm, requests)
    )
    if state == "tree_only":
        tree_view.preview(paths, plan)
    elif state == "generated":
        document = paths.html.read_text()
        structure = json.loads(paths.assets.read_text())
        slots = {"s1": page}
        with browser_renderer(paths.final, structure) as snapshot:
            pic, metrics = evaluate(snapshot, document, image)
            pic.save(out / "compiled.png")
            content = content_audit.inspect(snapshot, document, slots)
            rows = tree_bindings.measure(snapshot, document, slots)
            findings = consistency.inspect(snapshot, document, tree)
        _save_json(out / "bindings.json", rows)
        _save_json(out / "content-audit.json", content)
        dom = {r["id"]: r["box"] for r in rows if r["valid"]}
        tree_view.preview(paths, plan, dom)
        tree_view.coverage(paths, plan, content)
        report.update(
            slots={"s1": dict(metrics, id="s1")},
            quality={
                k: metrics[k]
                for k in (
                    "edge_px",
                    "color16",
                    "edge_ratio",
                    "normalized_displacement",
                    "offset_pct",
                    "offset_x_pct",
                    "offset_y_pct",
                    "offset_coverage",
                )
            },
            content=content_audit.summary(content),
            dom_links=dict(
                valid=len(dom),
                invalid=len(rows) - len(dom),
                unmarked_slots=[] if dom else ["s1"],
            ),
            consistency=consistency.write_report(
                out,
                findings,
                webpage=link(paths.html, out),
                reference=link(paths.reference, out),
            ),
        )
    else:
        raise ValueError(f"Unknown generation state {state}")
    _save_json(out / "measurements.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args(argv)
    root = args.run.resolve()
    status = json.loads((root / "status.json").read_text())
    if any("state" not in row for row in status["pages"].values()):
        parser.error("Expected a staged run with generation status")
    reports, errors = {}, dict(status["errors"])
    for key, row in status["pages"].items():
        try:
            reports[key] = inspect_page(PagePaths(root, key), row["state"])
            print(key, "audited")
        except Exception as error:
            errors[key] = str(error)
            print(key, error)
    publish(root, reports, errors)
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
