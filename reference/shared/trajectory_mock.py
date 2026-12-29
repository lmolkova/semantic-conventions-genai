"""Local Anthropic Messages endpoint for CLI-driven trajectory scenarios."""

import json
import os
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4

REVIEW_PROMPT = "Ask both reviewers to check the greeting."


def _blocks(request):
    tools = {tool.get("name") for tool in request.get("tools", [])}
    content = request["messages"][-1]["content"]
    if REVIEW_PROMPT not in str(content) or not tools.intersection({"Agent", "task"}):
        yield {"type": "text", "text": ""}, {"type": "text_delta", "text": "OK"}
        return

    for reviewer in ("editor", "translator"):
        arguments = {"description": "Review the greeting", "prompt": "Review the greeting 'Hello'."}
        if "Agent" in tools:
            name = "Agent"
            arguments.update(subagent_type=reviewer)
        else:
            name = "task"
            arguments.update(agent_type=reviewer, name=reviewer, mode="sync")
        block = {"type": "tool_use", "id": f"toolu_{uuid4().hex}", "name": name, "input": {}}
        yield block, {"type": "input_json_delta", "partial_json": json.dumps(arguments)}


class _Messages(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path.partition("?")[0] != "/v1/messages":
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        message = {
            "id": f"msg_{uuid4().hex}",
            "type": "message",
            "role": "assistant",
            "model": request["model"],
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 1},
        }
        self.event("message_start", message=message)
        for index, (block, delta) in enumerate(_blocks(request)):
            self.event("content_block_start", index=index, content_block=block)
            self.event("content_block_delta", index=index, delta=delta)
            self.event("content_block_stop", index=index)
        reason = "tool_use" if block["type"] == "tool_use" else "end_turn"
        self.event("message_delta", delta={"stop_reason": reason, "stop_sequence": None}, usage={"output_tokens": 1})
        self.event("message_stop")

    def event(self, name, **fields):
        data = json.dumps({"type": name, **fields})
        self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())


@contextmanager
def local_model():
    """Run the real harness in an empty workspace with no inherited credentials."""
    with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), _Messages) as server:
        work = Path(tmp) / "work"
        work.mkdir()
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "COMSPEC") if k in os.environ}
        env.update(
            HOME=tmp,
            USERPROFILE=tmp,
            TMPDIR=tmp,
            HTTP_PROXY="http://127.0.0.1:1",
            HTTPS_PROXY="http://127.0.0.1:1",
            NO_PROXY="127.0.0.1,localhost",
        )
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield work, env, f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()
