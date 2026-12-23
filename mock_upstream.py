#!/usr/bin/env python3
"""Minimal mock upstream returning OpenAI /v1/models for B7/B8 tests.
Records requests to /mnt/shared/new-api-qa-run/mock_requests.log for C-test verification.
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

LOG = "/mnt/shared/new-api-qa-run/mock_requests.log"

MODELS = [
    "client-alias",
    "up-a",
    "up-b",
    "extra-model",
    "extra2-model",
]


class Handler(BaseHTTPRequestHandler):
    def _log(self, body: bytes):
        with open(LOG, "a") as f:
            f.write(json.dumps({
                "method": self.command,
                "path": self.path,
                "auth": self.headers.get("Authorization", ""),
                "body": body.decode("utf-8", "replace"),
            }) + "\n")

    def _json(self, code: int, obj: dict):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._log(b"")
        if self.path.startswith("/v1/models"):
            self._json(200, {
                "object": "list",
                "data": [{"id": m, "object": "model", "owned_by": "qa"} for m in MODELS],
            })
        else:
            self._json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length else b""
        self._log(body)
        # /v1/chat/completions -> echo the model back
        if self.path.startswith("/v1/chat/completions") or self.path.startswith("/chat/completions"):
            try:
                payload = json.loads(body.decode())
                model = payload.get("model", "")
            except Exception:
                model = ""
            self._json(200, {
                "id": "chatcmpl-qa",
                "object": "chat.completion",
                "created": 0,
                "model": model,
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            })
        else:
            self._json(404, {"error": {"message": "not found"}})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 19876
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
