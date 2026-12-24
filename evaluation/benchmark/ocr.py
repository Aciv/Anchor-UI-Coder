"""Identical screenshot-only extraction on reference and submission, offline PaddleOCR 2.x."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2
from paddleocr import PaddleOCR


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--methods", nargs="+", required=True)
    p.add_argument("--models", type=Path, required=True)
    args = p.parse_args()
    engine = PaddleOCR(
        use_gpu=False,
        cpu_threads=4,
        use_angle_cls=True,
        lang="ch",
        show_log=False,
        det_limit_side_len=1920,
        det_model_dir=str(args.models / "ch_PP-OCRv4_det_infer"),
        rec_model_dir=str(args.models / "ch_PP-OCRv4_rec_infer"),
        cls_model_dir=str(args.models / "ch_ppocr_mobile_v2.0_cls_infer"),
    )
    for ref in sorted(args.root.glob("*/reference.png")):
        h, w = cv2.imread(str(ref)).shape[:2]
        out = args.output / ref.parent.name
        out.mkdir(parents=True, exist_ok=True)
        for name in ["reference", *args.methods]:
            src = ref if name == "reference" else ref.parent / name / "render.png"
            im = cv2.imread(str(src))[:h, :w].copy()
            if im.shape[:2] != (h, w):
                raise ValueError(src)
            digest = hashlib.sha256(im.tobytes()).hexdigest()
            dest = out / (name + ".json")
            if dest.exists() and json.loads(dest.read_text())["sha256"] == digest:
                continue
            rows = engine.ocr(im, cls=True)[0] or []
            dest.write_text(
                json.dumps(dict(sha256=digest, rows=rows), ensure_ascii=False)
            )
            print(dest, len(rows), flush=True)


if __name__ == "__main__":
    main()
