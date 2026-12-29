from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class ReaderHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


if __name__ == "__main__":
    handler = partial(ReaderHandler, directory=Path(__file__).resolve().parent)
    try:
        ThreadingHTTPServer(("127.0.0.1", 5589), handler).serve_forever()
    except KeyboardInterrupt:
        pass
