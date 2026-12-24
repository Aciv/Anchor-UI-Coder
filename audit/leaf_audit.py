"""Build a standalone, read-only audit of prepared layout trees, including optional human notes."""

import argparse
import base64
import json
from pathlib import Path

from anchorUICoder.common.paths import PagePaths
from anchorUICoder.common.tree import walk


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect(folder, notes):
    plan = load(folder.plan)
    review = load(folder.reviewed)
    delta = load(folder.review)
    forest = load(folder.forest_data)
    flow = {
        node["id"]: dict(
            slot=slot,
            **{k: v for k, v in node.items() if k not in ("id", "children", "name")},
        )
        for slot, region in load(folder.flow).items()
        for node in walk(region)
    }
    rows = []
    issues = dict(review["review_issues"])
    for n in walk(plan["root"]):
        if not n.get("node_id"):
            continue
        uid = n["node_id"]
        first = n["original_ids"]
        ids = ["b" + k for k in n.get("anchors", [])]
        usable = ["b" + k for k in n.get("usable", [])]
        leaf = not n["children"] and n["kind"] != "container"
        rows.append(
            dict(
                id=uid,
                flow=flow.get(n["id"]),
                path=n["id"],
                depth=n["id"].count(".")
                - int("node_id" not in review["root"]["children"][0]),
                name=n["name"],
                kind=n.get("component") or n.get("text_role") or n["kind"],
                layout=n["layout"],
                leaf=leaf,
                first=first,
                after=ids if leaf else first,
                usable=usable,
                pred=n.get("prediction"),
                attempt=delta["predict"].get(uid),
                issue=issues.get(uid),
                bounds=n.get("bbox") or n.get("evidence"),
                asset=n.get("artwork", {}).get("asset"),
                note=notes.get("nodes", {}).get(uid),
            )
        )
    image = base64.b64encode(folder.reference.read_bytes()).decode()
    boxes = {"b" + n["id"]: n["bbox"] for n in forest["nodes"] if n["id"].isdigit()}
    return dict(
        src="data:image/png;base64," + image,
        rows=rows,
        boxes=boxes,
        forest=forest,
        frames=[s["bbox"] for s in plan["slots"]],
        source=review["frame_source"],
        summary=notes.get("summary", ""),
        issues=review["review_issues"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--notes", type=Path)
    args = parser.parse_args()
    notes = load(args.notes) if args.notes else {}
    pages = {
        key: collect(PagePaths(args.run, key), notes.get(key, {}))
        for key in load(args.run / "status.json")["pages"]
    }
    out = args.run / "audit"
    out.mkdir(exist_ok=True)
    template = Path(__file__).with_name("leaf_audit.html").read_text()
    (out / "leaves.html").write_text(
        template.replace(
            "__PAGES__", json.dumps(pages, ensure_ascii=False).replace("<", r"\u003c")
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
