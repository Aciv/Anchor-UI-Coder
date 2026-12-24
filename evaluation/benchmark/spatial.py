"""Position-weighted text F1 and its additive error components, on saved OCR lines."""

import argparse
import json
from pathlib import Path
from statistics import mean

import numpy as np
from scipy.optimize import linear_sum_assignment

from .design import sim
from .layout import normalized
from .report import write


def center(line):
    x, y, r, b = line[1]
    return ((x + r) / 2, (y + b) / 2)


def score(gt, pred, width, tolerance=0.10):
    """Maximize eligible pair count, then credit for correct locations."""
    if width <= 0 or tolerance <= 0:
        raise ValueError("Positive width and tolerance required")
    n, m = len(gt), len(pred)
    if not n + m:
        return None, []
    details = []
    if n and m:
        a, b = ([normalized(row[0]) for row in lines] for lines in (gt, pred))
        eligible = np.array([[sim(x, y) >= 0.8 for y in b] for x in a])
        ref = np.array(list(map(center, gt)))
        candidate = np.array(list(map(center, pred)))
        delta = candidate[None, :, :] - ref[:, None, :]
        credit = np.maximum(0.0, 1.0 - np.abs(delta).max(axis=2) / (width * tolerance))
        ii, jj = linear_sum_assignment(
            eligible * (1 + min(n, m) + credit), maximize=True
        )
        for i, j in zip(ii.tolist(), jj.tolist()):
            if eligible[i, j]:
                details.append(
                    dict(
                        ref=i,
                        pred=j,
                        dx=float(delta[i, j, 0]),
                        dy=float(delta[i, j, 1]),
                        credit=float(credit[i, j]),
                    )
                )
    k = len(details)
    mass = sum(d["credit"] for d in details)
    return dict(
        score=2 * mass / (n + m),
        missing=(n - k) / (n + m),
        extra=(m - k) / (n + m),
        offset=2 * (k - mass) / (n + m),
    ), details


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    root = p.parse_args().directory
    rows = []
    audit = {}
    methods = None
    for folder in sorted((root / "matches").iterdir()):
        if not folder.is_dir():
            continue
        files = sorted(folder.glob("*.json"))
        names = [f.stem for f in files]
        if methods is not None and names != methods:
            raise ValueError("Unpaired methods")
        methods = names
        audit[folder.name] = {}
        for path in files:
            data = json.loads(path.read_text())
            args = data["gt"], data["lines"], data["width"]
            values, pairs = score(*args)
            if values is None:
                raise ValueError(
                    f"No text on either side of {path}. Exclude text-free pages before comparison."
                )
            audit[folder.name][path.stem] = pairs
            rows.append(
                dict(
                    page=folder.name,
                    method=path.stem,
                    **values,
                    score_05=score(*args, tolerance=0.05)[0]["score"],
                    score_15=score(*args, tolerance=0.15)[0]["score"],
                )
            )
    if not rows:
        raise ValueError("No scores")
    summary = []
    for method in methods:
        subset = [r for r in rows if r["method"] == method]
        summary.append(
            dict(
                method=method,
                pages=len(subset),
                **{
                    k: round(mean(r[k] for r in subset) * 100, 3)
                    for k in list(rows[0])[2:]
                },
            )
        )
    write(root / "spatial-pages.csv", rows)
    write(root / "spatial-summary.csv", summary)
    (root / "spatial-pairs.json").write_text(json.dumps(audit))


if __name__ == "__main__":
    main()
