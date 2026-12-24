"""Check the detector adapter only exchanges image paths and JSON data."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest import TestCase
from unittest.mock import patch

from . import detect_screenshots


class FakeTensor:
    def __init__(self, values):
        self.values = values

    def tolist(self):
        return self.values


class FakePredictor:
    calls = []

    @classmethod
    def from_checkpoint(cls, checkpoint, *, device="cpu"):
        cls.calls.append(("load", Path(checkpoint), device))
        return cls()

    def predict(
        self,
        image,
        *,
        score_threshold=0.3,
        viewport=None,
        rescore=None,
        patch="auto",
    ):
        self.calls.append(
            ("predict", Path(image), score_threshold, viewport, rescore, patch)
        )
        return {
            "boxes_xyxy": FakeTensor([[10.0, 20.0, 30.0, 40.0]]),
            "scores": FakeTensor([0.9]),
            "labels": FakeTensor([1]),
            "class_names": ("block", "region"),
            "input_transform": {
                "mode": "fixed_width",
                "original_hw": [900, 1440],
                "resized_hw": [450, 720],
            },
        }


class DetectScreenshotsTest(TestCase):
    def test_public_predictor_adapter(self):
        FakePredictor.calls = []
        module = ModuleType("detector")
        module.Predictor = FakePredictor
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"sample": "shots/sample.png"}))
            output = root / "detections"
            with patch.dict(sys.modules, {"detector": module}):
                detect_screenshots.main(
                    [
                        str(root / "weights.pt"),
                        str(manifest),
                        str(output),
                        "--min-score",
                        "0.25",
                    ]
                )
            payload = json.loads((output / "sample.json").read_text())
        self.assertEqual(
            FakePredictor.calls,
            [
                ("load", Path(tmp) / "weights.pt", "auto"),
                ("predict", Path("shots/sample.png"), 0.25, None, None, "auto"),
            ],
        )
        self.assertEqual(payload["width"], 1440)
        self.assertEqual(payload["height"], 900)
        self.assertEqual(payload["min_score"], 0.25)
        self.assertEqual(payload["resize"]["mode"], "fixed_width")
        self.assertEqual(
            payload["detections"],
            [
                {
                    "id": "sample/0",
                    "kind": "region",
                    "bbox": [10.0, 20.0, 30.0, 40.0],
                    "score": 0.9,
                }
            ],
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
