import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from anchorUICoder.llm.request import _stage
from .document import validate


class DocumentTest(TestCase):
    structure = {"root": {"id": "root", "children": [
        {"id": "logo", "asset": "assets/0.png"}
    ]}}

    def parse(self, body):
        return validate(f"<html><head></head><body>{body}</body></html>", self.structure)

    def test_unknown_crop_keeps_box_and_declared_assets(self):
        result = self.parse(
            '<img src="assets/0.png"><img class="foot" width="84" src="assets/19.png" alt="A &amp; B"/>'
        )
        self.assertIn('src="assets/0.png"', result)
        self.assertNotIn('src="assets/19.png"', result)
        self.assertIn('data-missing-asset="assets/19.png"', result)
        self.assertIn('aria-label="A &amp; B"', result)
        self.assertIn('class="foot" width="84"', result)
        self.assertIn('alt=""', result)

    def test_exact_binding_takes_priority(self):
        result = self.parse('<img data-node-id="logo" src="assets/19.png">')
        self.assertIn('src="assets/0.png"', result)
        self.assertNotIn("data-missing-asset", result)

    def test_other_invalid_inputs_still_fail(self):
        for body in (
            '<img src="https://example.org/x.png">',
            '<img src="assets/../private.png">',
            '<img src="assets/9.png" onerror="alert(1)">',
            '<img src="assets/9.png" srcset="assets/0.png">',
            '<script src="assets/9.png"></script>',
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.parse(body)

    def test_saved_missing_crop_needs_no_request(self):
        with TemporaryDirectory() as tmp:
            gateway = Mock(resume=True)
            folder = Path(tmp)
            text = '<html><head></head><body><img src="assets/19.png"></body></html>'
            (folder / "draft-response-1.json").write_text(json.dumps(
                {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
            ))
            result = _stage(gateway, folder, "draft", "", [],
                            lambda s: validate(s, self.structure), 100, max_requests=1)
            self.assertIn("data-missing-asset", result)
            gateway.call.assert_not_called()
