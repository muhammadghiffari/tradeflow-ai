"""A small HTTP server on 127.0.0.1 in the place of Ollama, vLLM, customs or anything else that speaks JSON."""

import json
import threading
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace


@contextmanager
def fake_server(reply):
    """reply(path, body) -> (status, JSON body or bytes[, headers]); body is None for a GET. Yields .url and .requests [(path, body)]."""
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

        def do_GET(self):  # noqa: N802
            self.answer(None)

        def answer(self, body):
            requests.append((self.path, body, dict(self.headers)))
            status, answer, *headers = reply(self.path, body)
            content = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            self.send_response(status)
            for name, value in (headers[0] if headers else {}).items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *_):
            pass

        def handle(self):
            with suppress(ConnectionError):  # a client that gave up
                super().handle()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, args=(0.02,))
    thread.start()
    try:
        yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", requests=requests)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def ollama(answer):
    """reply() of an Ollama with one local model; `answer` is the text it gives, or a function of the chat request."""
    def reply(path, body):
        if path == "/api/show":
            return 200, {"details": {"family": "granite"}}
        text = answer(body) if callable(answer) else answer
        return 200, {"model": body["model"], "message": {"role": "assistant", "content": text}, "done": True}

    return reply
