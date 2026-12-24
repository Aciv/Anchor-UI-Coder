"""Offline smoke tests for the distributable package, with no legacy or gateway server."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from . import full_auto, staged
from .audit.__main__ import main as audit
from .common.paths import PagePaths
from .evaluation.__main__ import main as evaluate
from .evaluation.metrics import score


class WorkflowTest(TestCase):
    def test_primary_then_full_forest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = full_auto.parse_args([str(root / "pages.json"), "--output", tmp])
            self.assertEqual(args.checkpoint.name, "rescore-detr.pt")
            self.assertEqual(args.checkpoint.parent.parent.name, "uiDetector")
            reference = root / "page.png"
            Image.new("RGB", (300, 180), "white").save(reference)
            (root / "detections").mkdir()
            (root / "detections/page.json").write_text(
                json.dumps(
                    dict(
                        width=300,
                        height=180,
                        detections=[
                            dict(kind="block", score=0.30, bbox=[10, 10, 60, 60]),
                            dict(kind="block", score=0.25, bbox=[70, 10, 120, 60]),
                            dict(kind="block", score=0.29, bbox=[130, 10, 180, 60]),
                            dict(kind="block", score=0.24, bbox=[190, 10, 240, 60]),
                        ],
                    )
                )
            )
            replies = [
                '{"regions":[{"id":"n1","name":"Page","children":[{"id":"n2","name":"Photo","visual":"image"}]}]}',
                '{"replace":{"n2":["b2"]},"predict":{}}',
                '<!doctype html><html><head></head><body><img src="assets/0.png">'
                '<img src="assets/19.png" width="30" height="15" alt="Footer"></body></html>',
            ]
            args.manifest.write_text(json.dumps({"page": str(reference)}))
            paths = PagePaths(root, "page")
            with patch.object(staged.Gateway, "call", side_effect=replies) as calls:
                self.assertFalse(full_auto.run_batch(args, staged.run, detect=False))
            self.assertEqual(calls.call_count, 3)
            self.assertEqual(
                {p.name for p in paths.final.iterdir()}, {"index.html", "assets"}
            )
            self.assertEqual(list(root.rglob("*.html")), [paths.html])
            self.assertFalse(paths.audit.parent.exists())
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with patch.object(staged.Gateway, "call", side_effect=AssertionError):
                self.assertFalse(audit([tmp]))
            self.assertTrue((paths.audit.parent / "index.html").is_file())
            self.assertEqual(before, {p: p.read_bytes() for p in before})
            with patch(
                "anchorUICoder.audit.__main__.browser_renderer",
                side_effect=RuntimeError("offline"),
            ):
                self.assertTrue(audit([tmp]))
            self.assertEqual(before, {p: p.read_bytes() for p in before})
            self.assertIn(
                "page", json.loads((root / "audit/status.json").read_text())["errors"]
            )
            metrics = json.loads((paths.audit / "measurements.json").read_text())
            self.assertEqual(metrics["slots"]["s1"]["images"], 1)
            self.assertEqual(
                metrics["slots"]["s1"]["missing_assets"], ["assets/19.png"]
            )
            for key in (
                "normalized_displacement",
                "offset_pct",
                "offset_x_pct",
                "offset_y_pct",
                "offset_coverage",
            ):
                self.assertEqual(metrics["quality"][key], metrics["slots"]["s1"][key])
            first, review, last = json.loads((paths.llm / "context.json").read_text())
            self.assertEqual(
                [first["stage"], review["stage"], last["stage"]],
                ["semantic-tree", "leaf-review", "standalone-html"],
            )
            self.assertIn("b1 block", first["inputs"][1])
            self.assertNotIn("b2 block", first["inputs"][1])
            self.assertIn("b2 block", review["inputs"][1])
            self.assertIn("b3 block", review["inputs"][1])
            self.assertNotIn("b4 block", review["inputs"][1])
            self.assertIn("assets/0.png", str(last["inputs"]))
            self.assertIn("pixel-accurate visual reconstruction", last["prompt"])
            self.assertIn("layout.minBlockSize", last["prompt"])
            self.assertNotIn("edgeBands", str(last))

    def test_tree_only_and_failure_do_not_publish_pages(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = PagePaths(root, "sample")
            ref = root / "shot.png"
            Image.new("RGB", (300, 180), "white").save(ref)
            paths.detection.parent.mkdir()
            paths.detection.write_text(
                json.dumps(dict(width=300, height=180, detections=[]))
            )
            args = full_auto.parse_args(
                [str(root / "input.json"), "--output", tmp, "--tree-only"]
            )
            args.manifest.write_text(json.dumps({"sample": str(ref)}))
            replies = [
                '{"regions":[{"id":"n1","name":"Page"}]}',
                '{"replace":{},"predict":{}}',
            ]
            with patch.object(staged.Gateway, "call", side_effect=replies):
                self.assertFalse(full_auto.run_batch(args, staged.run, detect=False))
            self.assertFalse(paths.final.exists())
            self.assertFalse(paths.audit.exists())
            self.assertTrue((paths.generation / "input-preview.json").exists())
            self.assertFalse(audit([tmp]))
            self.assertTrue((paths.audit / "tree.html").exists())
            self.assertFalse((paths.audit / "compiled.png").exists())
            args.tree_only = False
            with patch.object(
                staged.Gateway, "call", side_effect=[*replies, "invalid"]
            ):
                self.assertTrue(full_auto.run_batch(args, staged.run, detect=False))
            self.assertFalse(paths.html.exists())
            status = json.loads((root / "status.json").read_text())
            self.assertIn("sample", status["errors"])
            self.assertFalse(status["pages"])
            self.assertFalse(list(root.rglob("compiled.png")))

    def test_offline_html_and_screenshot(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = Image.new("RGB", (128, 80), "#ab1234")
            image.save(root / "ref.png")
            (root / "page.html").write_text(
                '<!doctype html><link rel="stylesheet" href="local.css"><body><script>document.body.style.background="black"</script></body>'
            )
            (root / "local.css").write_text("body{margin:0;background:url(ref.png)}")
            evaluate(
                [
                    str(root / "ref.png"),
                    str(root / "page.html"),
                    "--output",
                    str(root / "out"),
                ]
            )
            metrics = json.loads((root / "out/metrics.json").read_text())
            self.assertIsNone(metrics["offset_pct"])
            self.assertIsNone(metrics["offset_coverage"])
            with Image.open(root / "out/render.png") as result:
                self.assertEqual(result.convert("RGB").tobytes(), image.tobytes())
                self.assertEqual(score(image, result)["color16"], 0)
