"""Regression checks for scored elements and layout, without OCR or model downloads."""

from unittest import TestCase

from . import design, layout, spatial

a = design.Line("alpha", (5, 5, 55, 15), (35, 36, 37))
b = design.Line("beta", (5, 25, 55, 35), (210, 60, 40))
empty = dict(image=[], control=[])
image = dict(image=[[0, 50, 100, 80]], control=[])


def compute(pred, gt=(a, b), regions=(empty, empty)):
    return layout.score(dict(gt=gt, lines=pred, width=100, height=100), regions, 100)[0]


class MetricTests(TestCase):
    def test_self(self):
        scores, _ = design.score([a, b], [a, b], 100, 100)
        for value in scores.values():
            self.assertAlmostEqual(value, 1)
        for k, v in compute([a, b], regions=(image, image)).items():
            if v is not None and not k.endswith(("_gt", "_pred", "_tp")):
                self.assertAlmostEqual(v, 1, msg=k)

    def test_missing_and_duplicate(self):
        self.assertEqual(compute([a])["content_recall"], 0.5)
        self.assertEqual(compute([a, a, b])["content_precision"], 2 / 3)
        self.assertEqual(compute([a, b], regions=(image, empty))["image_recall"], 0)
        self.assertEqual(compute([])["component_recall"], 0)
        self.assertIsNone(compute([])["image_iou"])
        self.assertEqual(design.score([], [a, b], 100, 100)[0]["block"], 0)

    def test_translation_and_swap(self):
        shifted = a._replace(box=(5, 65, 55, 75))
        self.assertAlmostEqual(
            design.score([shifted], [a], 100, 100)[0]["position"], 0.4
        )
        scores = compute([shifted], [a])
        self.assertEqual(scores["content_recall"], 1)
        self.assertEqual(scores["text_iou"], 0)
        scores = compute([a._replace(text="beta"), b._replace(text="alpha")])
        self.assertEqual(scores["layout_iou"], 1)
        self.assertEqual(scores["component_recall"], 0)

    def test_merge_and_one_to_one(self):
        self.assertEqual(design.score([a, b], [a.join(b)], 100, 100)[0]["text"], 1)
        self.assertEqual(len(layout.pairs([[1, 0.51], [0.51, 0.49]], 0.5)), 2)
        self.assertEqual(len(layout.pairs([[1], [1]], 0.5)), 1)

    def test_spatial_credit(self):
        c = a._replace(box=(5, 10, 55, 20))
        for pred, score in [
            ([a, b], 1),
            ([c, b], 0.75),
            ([b], 2 / 3),
            ([a, a, b], 0.8),
            ([], 0),
        ]:
            values, _ = spatial.score([a, b], pred, 100)
            self.assertAlmostEqual(values["score"], score)
            self.assertAlmostEqual(sum(values.values()), 1)
        self.assertIsNone(spatial.score([], [], 100)[0])
        self.assertEqual(spatial.score([a, c], [c, a], 100)[0]["score"], 1)
        self.assertEqual(spatial.score([a], [b], 100)[0]["score"], 0)
