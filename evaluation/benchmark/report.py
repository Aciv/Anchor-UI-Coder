"""Summarize a paired benchmark without dropping failed pages or absent categories."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean

from .layout import score


def write(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("--regions", type=Path)
    args = p.parse_args()
    folder = args.output
    data = json.loads(args.regions.read_text()) if args.regions else None
    rows = []
    details = {}
    methods = None
    for page in sorted((folder / "matches").iterdir()):
        if not page.is_dir():
            continue
        files = sorted(page.glob("*.json"))
        names = [path.stem for path in files]
        if methods is not None and names != methods:
            raise ValueError(f"Unpaired methods for {page}")
        methods = names
        regions = data["pages"][page.name] if data else None
        details[page.name] = {}
        for path in files:
            record = json.loads(path.read_text())
            boxes = (regions["reference"], regions[path.stem]) if regions else None
            values, matches = score(record, boxes, data["width"] if data else 1)
            rows.append(
                dict(page=page.name, method=path.stem, **record["scores"], **values)
            )
            details[page.name][path.stem] = matches
    if not rows:
        raise ValueError("No completed pages")
    if data and set(details) != set(data["pages"]):
        raise ValueError("Annotations and results differ")
    write(folder / "pages.csv", rows)
    (folder / "assignments.json").write_text(json.dumps(details))
    summary = []
    for method in methods:
        subset = [row for row in rows if row["method"] == method]
        result = dict(method=method, pages=len(subset))
        for key in list(rows[0])[2:]:
            vals = [row[key] for row in subset if row[key] is not None]
            if key.endswith(("_gt", "_pred", "_tp")):
                result[key] = sum(vals)
            else:
                result[key] = round(100 * mean(vals), 3) if vals else None
        summary.append(result)
    write(folder / "summary.csv", summary)


if __name__ == "__main__":
    main()
