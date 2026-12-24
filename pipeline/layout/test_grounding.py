"""Offline regression cases for uncommon tree and geometry decisions."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from . import bindings, layout_tree, parent_guard


class GroundingTests(TestCase):
    def test_rejected_frame_refreshes_dependent_assets_without_rebuilding(self):
        boxes = {"9": [0, 0, 100, 40]}
        groups = []
        for i in (1, 3):
            leaves = []
            for k in (i, i + 1):
                boxes[str(k)] = [0, 50 + k * 20, 80, 65 + k * 20]
                leaves.append(
                    dict(id=f"n{k}", name="Label", visual="text", anchors=[f"b{k}"])
                )
            groups.append(dict(id=f"g{i}", name="Row", children=leaves))
        region = dict(id="main", name="Main", anchors=["b9"], children=groups)
        data = dict(regions=[region], art={"main": "b9"})
        review = dict(
            replace={},
            predict={},
            regions={"main": {"ref": "b9"}},
            assets={"n1": [{"ref": "b1"}, {"ref": "b2"}]},
        )
        original = deepcopy((data, review))
        with patch.object(bindings, "bind_nodes", wraps=bindings.bind_nodes) as convert:
            tree, guard = parent_guard.bind_with_guard(data, review, boxes, (100, 180))
        convert.assert_called_once()
        self.assertTrue(guard["triggered"])
        self.assertEqual((data, review), original)
        # A clean binding without the rejected frame is the reference result.
        expected = bindings.bind(
            dict(data, regions=[dict(region, anchors=[])]),
            dict(review, regions={}),
            boxes,
            (100, 180),
        )
        self.assertEqual(tree, expected)
        self.assertNotIn("layer", tree["root"]["children"][0])
        self.assertEqual(tree["images"], [boxes["1"], boxes["2"]])

    def test_control_rows_keep_pitch_gap_and_measured_style(self):
        node = dict(
            children=[
                dict(
                    kind="control",
                    children=[],
                    usable=[str(i)],
                    fill="#fff",
                    ink=["#000", 12],
                    inset_x=[3, 4],
                    evidence=[x, y, x + 40, y + 20],
                )
                for i, (x, y) in enumerate([(0, 0), (48, 0), (0, 30), (48, 30)])
            ]
        )
        layout_tree.reconcile_rows(node)
        self.assertEqual(node["row_hint"], [2, 2])
        self.assertEqual(
            node["repeat_style"],
            dict(height=20, pitch=30, gap=8, fill="#fff", ink="#000/12", insetX="3,4"),
        )
