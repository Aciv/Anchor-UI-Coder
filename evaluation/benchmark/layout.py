"""Typed layout masks, one-to-one content and localized component metrics."""

import unicodedata
from collections import Counter

import numpy as np
from scipy.optimize import linear_sum_assignment

from .design import sim


def mask(boxes, w, h):
    out = np.zeros((h, w), bool)
    for x, y, r, b in boxes:
        out[max(y, 0) : b, max(x, 0) : r] = True
    return out


def iou(a, b):
    x, y, r, s = a
    u, v, t, z = b
    overlap = max(0, min(r, t) - max(x, u)) * max(0, min(s, z) - max(y, v))
    return overlap / max(1, (r - x) * (s - y) + (t - u) * (z - v) - overlap)


def pairs(scores, threshold):
    """Maximum cardinality first, best similarity second, never reuse a candidate."""
    if not scores or not scores[0]:
        return []
    a = np.asarray(scores)
    ok = a >= threshold
    ii, jj = linear_sum_assignment(ok * (1 + min(a.shape) + a), maximize=True)
    return [(i, j) for i, j in zip(ii.tolist(), jj.tolist()) if ok[i, j]]


def normalized(t):
    return "".join(unicodedata.normalize("NFKC", t).casefold().split())


def ratios(prefix, tp, n, m):
    return {
        prefix + "_recall": tp / n if n else None,
        prefix + "_precision": tp / m if m else (0 if n else None),
        prefix + "_f1": 2 * tp / (n + m) if n + m else None,
    }


def score(record, regions=None, base_width=1):
    w, h = record["width"], record["height"]
    gt, pred = record["gt"], record["lines"]
    text = [[sim(normalized(a[0]), normalized(b[0])) for b in pred] for a in gt]
    content = pairs(text, 0.8)
    result = ratios("content", len(content), len(gt), len(pred))
    matches = {"content": content}
    counts = Counter()
    total = weighted = 0
    kinds = ["text"] if regions is None else ["text", "image", "control"]
    for kind in kinds:
        if kind == "text":
            a, b = [[row[1] for row in page] for page in (gt, pred)]
        else:
            a, b = [
                [[round(c * w / base_width) for c in box] for box in page[kind]]
                for page in regions
            ]
            if any(
                not (0 <= x < r <= w and 0 <= y < bottom <= h + round(w / base_width))
                for x, y, r, bottom in a + b
            ):
                raise ValueError(f"Invalid {kind} annotation")
            for box in a + b:
                box[3] = min(box[3], h)
        ma, mb = mask(a, w, h), mask(b, w, h)
        area = int(ma.sum() + mb.sum())
        union = int((ma | mb).sum())
        value = int((ma & mb).sum()) / union if union else None
        result[kind + "_iou"] = value
        if area:
            weighted += value * area
            total += area
        similarity = [
            [
                iou(x, y) if kind != "text" or text[i][j] >= 0.8 else 0.0
                for j, y in enumerate(b)
            ]
            for i, x in enumerate(a)
        ]
        matched = pairs(similarity, 0.5)
        matches[kind] = matched
        result.update(ratios(kind, len(matched), len(a), len(b)))
        counts.update(gt=len(a), pred=len(b), tp=len(matched))
        for key, num in [("gt", len(a)), ("pred", len(b)), ("tp", len(matched))]:
            result[kind + "_" + key] = num
    if regions is not None:
        result["layout_iou"] = weighted / total if total else None
        result.update(ratios("component", counts["tp"], counts["gt"], counts["pred"]))
    return result, matches
