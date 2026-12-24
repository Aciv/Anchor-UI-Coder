"""Check config precedence and reject invalid overrides before inference."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from .config import load_config


class ConfigTests(TestCase):
    def test_partial_file_and_environment(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "local.yaml"
            path.write_text("port: 9000\ntimeout: 1050\nreview_max_tokens: 16000\n")
            conf = load_config(
                environ={
                    "UI2CODE_LLM_CONFIG": str(path),
                    "UI2CODE_LLM_PORT": "9999",
                    "UI2CODE_LLM_REASONING_EFFORT": "high",
                    "UI2CODE_LLM_API_KEY": "test-secret",
                }
            )
        self.assertEqual(conf.base_url, "http://127.0.0.1:9999/v1")
        self.assertEqual(conf.timeout, 1050)
        self.assertEqual(conf.review_max_tokens, 16000)
        self.assertEqual(conf.reasoning_effort, "high")
        self.assertEqual(conf.tree_max_tokens, load_config(environ={}).tree_max_tokens)
        self.assertNotIn("test-secret", repr(conf))

    def test_bad_config(self):
        for key, value in [
            ("PORT", "65536"),
            ("BASE_URL", "not-a-url"),
            ("API_KEY", ""),
            ("MODEL", ""),
            ("TREE_MAX_TOKENS", "0"),
            ("TIMEOUT", "oops"),
        ]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                load_config(environ={"UI2CODE_LLM_" + key: value})
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.yaml"
            path.write_text("html_tokens: 8000")
            with self.assertRaisesRegex(ValueError, "html_tokens"):
                load_config(path, environ={})
