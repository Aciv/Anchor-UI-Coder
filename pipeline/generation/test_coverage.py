"""Regression checks for final-stage evidence and prompt assembly."""

from unittest import TestCase

from .coverage import project


class TextSpaceTests(TestCase):
    def setUp(self):
        self.text = {
            "id": "t",
            "visual": "text",
            "confidence": "medium",
            "box": [5, 11, 150, 41],
            "style": {"ink": ["#000000", 15]},
        }

    def render_child(self, relation="column", **overrides):
        child = {**self.text, **overrides}
        root = {"id": "root", "relation": relation, "children": [child]}
        result = project(root)["children"][0]
        self.assertEqual(child.get("layout"), overrides.get("layout"))
        return result

    def test_preserves_outer_tree_and_uses_local_parent(self):
        for relation in ("column", "flow"):
            self.assertEqual(self.render_child(relation)["layout"], {"minBlockSize": 30})
        root = {"id": "root", "relation": "row", "children": [
            {"id": "col", "relation": "column", "children": [self.text]}
        ]}
        self.assertEqual(project(root)["children"][0]["children"][0]["layout"],
                         {"minBlockSize": 30})
        self.assertNotIn("layout", self.text)
        self.assertEqual(self.render_child(layout={"gap": 4})["layout"], {"gap": 4})

    def test_skip_unreliable_and_non_text_boxes(self):
        for change in (
            {"relation": "row"}, {"relation": "overlay"}, {"relation": "grid"},
            {"confidence": "low"}, {"visual": "image"}, {"style": {}},
            {"box": [5, 11, 150, 40]}, {"box": None, "estimate": [5, 11, 150, 41]},
            {"children": [{"id": "child"}]},
        ):
            with self.subTest(change=change):
                self.assertNotIn("layout", self.render_child(**change))
