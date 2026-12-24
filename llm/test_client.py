"""Exercise the real OpenAI SDK against a loopback-only test server."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

from .client import Gateway
from .config import load_config
from .request import StageValidationError, _request


class ClientTests(TestCase):
    def setUp(self):
        self.calls = []
        self.status = 200
        self.reply = {
            "id": "chatcmpl-test",
            "model": "local-test",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "completion_tokens": 2,
                "completion_tokens_details": {"reasoning_tokens": 1},
            },
        }
        case = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                case.auth = self.headers.get("Authorization")
                case.calls.append((self.path, body))
                self.send_response(case.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                data = (
                    case.reply if case.status == 200 else {"error": {"message": "busy"}}
                )
                self.wfile.write(json.dumps(data).encode())

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.gateway = Gateway(
            server.server_port, 5, resume=True, config=load_config(environ={})
        )

    def request(self, stage):
        return _request(
            self.gateway,
            self.folder,
            stage,
            "test",
            [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}],
            str,
            28000,
        )

    def test_direct_endpoint_and_model_switch(self):
        path = self.folder / "client.yaml"
        path.write_text(
            f"base_url: {self.gateway.base_url}/custom/\nmodel: direct\napi_key: dummy\n"
        )
        env = {"UI2CODE_LLM_API_KEY": "test-secret"}
        self.gateway = Gateway(config=load_config(path, environ=env), resume=True)
        for stage in ("semantic-tree", "leaf-review", "standalone-html"):
            self.assertEqual(self.request(stage), "ok")
        self.assertEqual(self.auth, "Bearer test-secret")
        self.assertEqual(
            [p for p, _ in self.calls], ["/v1/custom/chat/completions"] * 3
        )
        self.assertEqual([b["model"] for _, b in self.calls], ["direct"] * 3)
        env["UI2CODE_LLM_HTML_MODEL"] = "other"
        self.gateway = Gateway(config=load_config(path, environ=env), resume=True)
        self.request("standalone-html")
        self.assertEqual(self.calls[-1][1]["model"], "other")

    def test_multimodal_replay(self):
        for _ in range(2):
            self.assertEqual(self.request("standalone-html"), "ok")
        self.assertEqual(len(self.calls), 1)
        path, body = self.calls[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["model"], "ui2code-html")
        self.assertEqual(body["max_tokens"], 28000)
        self.assertEqual(body["messages"][0]["content"][1]["type"], "image_url")
        self.assertEqual(
            json.loads(next(self.folder.glob("*.json")).read_text()), self.reply
        )

    def test_only_stage_controls_retries(self):
        for stage, status, expected in [
            ("standalone-html", 429, 1),
            ("leaf-review", 503, 2),
            ("semantic-tree", 500, 2),
        ]:
            with self.subTest(stage=stage):
                self.calls.clear()
                self.status = status
                with self.assertRaisesRegex(StageValidationError, f"HTTP {status}"):
                    self.request(stage)
                self.assertEqual(len(self.calls), expected)
