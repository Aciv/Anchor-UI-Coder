import unittest

import numpy as np

from .displacement import estimate, summarize


class ShiftTests(unittest.TestCase):
    def test_image_motion_and_missing(self):
        rng = np.random.default_rng(25)
        a = rng.integers(0, 255, (400, 960), dtype=np.uint8)
        b = np.roll(a, (28, -8), axis=(0, 1))
        points, fields = estimate(a, b)
        s = summarize(points, fields["checked"], 960, 400)
        self.assertGreater(s["coverage"], 0.8)
        self.assertAlmostEqual(s["dx"], -8, delta=1)
        self.assertAlmostEqual(s["dy"], 28, delta=1)
        points, fields = estimate(a, np.full_like(a, 255))
        s = summarize(points, fields["checked"], 960, 400)
        self.assertEqual(s["coverage"], 0)
        self.assertIsNone(s["mean_px"])

    def test_l2_before_mean_and_absolute_axes(self):
        points = [[0, 0, i, 0] for i in range(4)]
        s = summarize(points, [[3, -4], [-3, 4], [0, 0], None], 200, 100)
        self.assertAlmostEqual(s["mean_px"], 10 / 3)
        self.assertAlmostEqual(s["mean_pct"], 5 / 3)
        self.assertAlmostEqual(s["mean_abs_x_pct"], 1)
        self.assertAlmostEqual(s["mean_abs_y_pct"], 4 / 3)
        self.assertAlmostEqual(s["linf_pct"], 4 / 3)
        self.assertEqual(s["coverage"], .75)
        self.assertEqual(s["p90_px"], 5)
        self.assertEqual(s["dx"], 0)
        self.assertIsNone(summarize(points, [None]*4, 200, 100)["mean_abs_y_pct"])

    def test_drift_and_opposing_columns(self):
        points = [[x, row * 100, x, row] for row in range(8) for x in (0, 1)]
        s = summarize(points, [[0, 3 + 0.06 * y] for _, y, *_ in points], 1000, 800)
        self.assertAlmostEqual(s["drift"], 60)
        s = summarize(
            points, [[0, -50 if x == 0 else 50] for x, *_ in points], 1000, 800
        )
        self.assertEqual(s["mean_pct"], 5)
        self.assertEqual(s["dy"], 0)
        self.assertEqual(s["drift"], 0)

    def test_phase_score_fixed_denominator_and_scale(self):
        for scale in [1, 2]:
            points = [[0, y * scale, 0, i] for i, y in enumerate([10, 20, 70])]
            vectors = [[80 * scale, -80 * scale], None, [-160 * scale, 160 * scale]]
            s = summarize(points, vectors, 960 * scale, 100 * scale)
            self.assertAlmostEqual(s["normalized_displacement"], .75)
            self.assertEqual(s["coverage"], 2 / 3)
            curve = s["cumulative"]
            self.assertEqual(len(curve), 101)
            self.assertEqual(curve[0], 0)
            self.assertAlmostEqual(curve[10], .25)
            self.assertAlmostEqual(curve[69], .25)
            self.assertEqual(curve[-1], s["normalized_displacement"])
            self.assertTrue(np.all(np.diff(curve) >= 0))

    def test_missing_phase_score(self):
        for pts, coverage in [([], None), ([[0, 1, 0, 0]], 0)]:
            s = summarize(pts, [None] * len(pts), 960, 400)
            self.assertIsNone(s["normalized_displacement"])
            self.assertEqual(s["cumulative"], [])
            self.assertEqual(s["coverage"], coverage)
