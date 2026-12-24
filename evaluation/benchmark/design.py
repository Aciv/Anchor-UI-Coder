"""Screenshot variant of Design2Code visual_score.py (Si et al.).
Use PaddleOCR lines on both sides, never model metadata or generated DOM IDs.
"""

from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
from statistics import mean
from typing import NamedTuple

import cv2
import numpy as np
from colormath.color_conversions import convert_color
from colormath.color_diff_matrix import delta_e_cie2000
from colormath.color_objects import LabColor, sRGBColor
from scipy.optimize import linear_sum_assignment


class Line(NamedTuple):
    text: str
    box: tuple
    color: tuple

    @property
    def area(self):
        x, y, r, b = self.box
        return (r - x) * (b - y)

    def join(self, other):
        x, y, r, b = self.box
        X, Y, R, B = other.box
        return Line(
            self.text + " " + other.text,
            (min(x, X), min(y, Y), max(r, R), max(b, B)),
            tuple((a + b) // 2 for a, b in zip(self.color, other.color)),
        )


def ink(patch):
    # Estimate ink from the minority side of an Otsu split, using the border
    # for background polarity. Median reduces antialiasing and JPEG noise.
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_OTSU)
    border = np.concatenate([mask[0], mask[-1], mask[:, 0], mask[:, -1]])
    fg = patch[mask == (0 if border.mean() > 127 else 255)]
    pixels = fg if len(fg) else patch.reshape(-1, 3)
    return tuple(map(int, np.median(pixels, axis=0)))


def lines(rgb, rows):
    h, w = rgb.shape[:2]
    blocks = {}
    for quad, (text, _) in rows:
        xx, yy = zip(*quad)
        x, y = max(0, int(min(xx))), max(0, int(min(yy)))
        r, b = min(w, int(max(xx))), min(h, int(max(yy)))
        if r > x and b > y and text.strip():
            blocks.setdefault((x, y, r, b), []).append(text)
    return [
        Line(" ".join(t), box, ink(rgb[box[1] : box[3], box[0] : box[2]]))
        for box, t in blocks.items()
    ]


@lru_cache(maxsize=150000)
def sim(a, b):
    return SequenceMatcher(None, a, b).ratio()


def assign(a, b, context=False):
    cost = np.array([[-sim(x.text, y.text) for y in b] for x in a])
    if context:
        adjusted = cost.copy()
        for i, j in zip(*np.where(cost < -0.5)):
            nearby = (
                cost[max(i - 1, 0) : i + 2, max(j - 1, 0) : j + 2].flatten().tolist()
            )
            nearby.remove(cost[i, j])
            adjusted[i, j] += 0.1 * sum(sorted(nearby)[:2])
        cost = adjusted
    ii, jj = linear_sum_assignment(cost)
    return list(zip(ii.tolist(), jj.tolist())), Counter(cost[ii, jj].tolist())


def gain(before, after):
    lost = list((before - after).elements())
    gained = list((after - before).elements())
    if not gained or (lost and min(lost) <= min(gained)):
        return 0
    return (mean(lost) if lost else 0) - mean(gained)


def match(a, b):
    """Merge nonintersecting adjacent line pairs that improve the assignment."""
    if not a or not b:
        return a, b, []
    groups = [list(a), list(b)]
    while True:
        changed = False
        for side in (0, 1):
            _, before = assign(*groups)
            page = groups[side]
            joins = []
            for i in range(len(page) - 1):
                trial = groups.copy()
                trial[side] = page[:i] + [page[i].join(page[i + 1])] + page[i + 2 :]
                _, after = assign(*trial)
                delta = gain(before, after)
                if delta > 0.05:
                    joins.append((i, delta))
            used = set()
            for i, _ in sorted(joins, key=lambda t: -t[1]):
                if not used.intersection((i, i + 1)):
                    page[i] = page[i].join(page[i + 1])
                    page[i + 1] = None
                    used.update((i, i + 1))
                    changed = True
            groups[side] = [e for e in page if e]
        if not changed:
            break
    a, b = groups
    pairs, _ = assign(a, b, True)
    return a, b, [(i, j) for i, j in pairs if sim(a[i].text, b[j].text) >= 0.5]


@lru_cache(maxsize=4096)
def lab(rgb):
    return np.array(
        convert_color(sRGBColor(*rgb, is_upscaled=True), LabColor).get_value_tuple()
    )


def score(pred, ref, width, height):
    a, b, pairs = match(pred, ref)
    values = []
    for i, j in pairs:
        p, q = a[i], b[j]
        x, y, r, t = np.subtract(p.box, q.box)
        distance = max(abs(x + r) / (2 * width), abs(y + t) / (2 * height))
        delta = delta_e_cie2000(lab(p.color), lab(q.color)[None, :])[0]
        values.append((sim(p.text, q.text), 1 - distance, max(0, 1 - delta / 100)))
    text, pos, color = np.mean(values, axis=0) if values else (0.0, 0.0, 0.0)
    area = sum(a[i].area + b[j].area for i, j in pairs)
    return dict(
        block=area / max(1, sum(v.area for v in a + b)),
        text=float(text),
        position=float(pos),
        color=float(color),
    ), dict(pred=a, ref=b, pairs=pairs)


def encoder():
    import clip
    import torch
    from PIL import Image

    torch.set_num_threads(4)
    model, prep = clip.load("ViT-B/32", device="cpu")

    @torch.inference_mode()
    def encode(rgb, blocks):
        mask = np.zeros(rgb.shape[:2], np.uint8)
        for block in blocks:
            x, y, r, b = block.box
            mask[y:b, x:r] = 255
        image = Image.fromarray(cv2.inpaint(rgb, mask, 3, cv2.INPAINT_TELEA))
        image = image.resize((min(image.size),) * 2, Image.Resampling.LANCZOS)
        features = model.encode_image(prep(image)[None, :])
        return (features / features.norm(dim=-1, keepdim=True))[0].numpy()

    return encode
