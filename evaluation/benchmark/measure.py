"""Score saved renders at the original reference viewport."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2

from . import design


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--methods", nargs="+", required=True)
    args = p.parse_args()
    cv2.setNumThreads(2)
    encode = design.encoder()
    for ref in sorted(args.root.glob("*/reference.png")):
        h, w = cv2.imread(str(ref)).shape[:2]
        folder = args.output / "matches" / ref.parent.name
        folder.mkdir(parents=True, exist_ok=True)
        for name in ["reference", *args.methods]:
            src = ref if name == "reference" else ref.parent / name / "render.png"
            bgr = cv2.imread(str(src))[:h, :w].copy()
            raw = json.loads(
                (args.output / "ocr" / ref.parent.name / (name + ".json")).read_text()
            )
            if hashlib.sha256(bgr.tobytes()).hexdigest() != raw["sha256"]:
                raise ValueError(f"Stale OCR: {src}")
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            lines = design.lines(rgb, raw["rows"])
            features = encode(rgb, lines)
            if name == "reference":
                gt, base = lines, features
                continue
            scores, detail = design.score(lines, gt, w, h)
            scores["clip"] = float(features @ base)
            scores["overall"] = sum(scores.values()) / 5
            print(ref.parent.name, name, round(scores["overall"], 4), flush=True)
            (folder / (name + ".json")).write_text(
                json.dumps(
                    dict(
                        scores=scores,
                        detail=detail,
                        lines=lines,
                        gt=gt,
                        width=w,
                        height=h,
                    ),
                    ensure_ascii=False,
                )
            )


if __name__ == "__main__":
    main()
