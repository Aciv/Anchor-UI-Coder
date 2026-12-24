"""Export UI Detector predictions for standalone screenshots.

Run with a Python environment where ``ui-detector`` (import ``detector``) is
installed. The detector owns image preprocessing, model execution and torch
dependencies; this adapter only sends screenshot paths through its public
Predictor API.
"""

import argparse
import json
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--min-score", default=0.25, type=float)
    parser.add_argument("--device", default="auto")
    args = parser.parse_args(argv)

    from detector import Predictor

    predictor = Predictor.from_checkpoint(args.checkpoint, device=args.device)
    args.output.mkdir(parents=True, exist_ok=True)
    for key, path in json.loads(args.manifest.read_text()).items():
        result = predictor.predict(path, score_threshold=args.min_score)
        height, width = result["input_transform"]["original_hw"]
        names = result["class_names"]
        detections = [
            {
                "id": f"{key}/{index}",
                "kind": names[label],
                "bbox": box,
                "score": score,
            }
            for index, (box, score, label) in enumerate(
                zip(
                    result["boxes_xyxy"].tolist(),
                    result["scores"].tolist(),
                    result["labels"].tolist(),
                    strict=True,
                )
            )
        ]
        payload = {
            "image_id": key,
            "width": width,
            "height": height,
            "detections": detections,
            "checkpoint": str(args.checkpoint.resolve()),
            "device": args.device,
            "min_score": args.min_score,
            "resize": result["input_transform"],
        }
        (args.output / f"{key}.json").write_text(json.dumps(payload, indent=2) + "\n")
        print(key, len(detections), "detections", flush=True)


if __name__ == "__main__":
    main()
